"""The pipeline: parse -> retrieve -> decide -> post intent -> contract decides.

The service is the only place that glues the agent to the chain, and the agent never touches the chain
directly. Whatever an agent returns (`AgentAction`) is a proposal handed to `submit()`.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Optional, Protocol

from .agent.llm_agent import LLMAgent
from .agent.rules_agent import AgentInput, RulesAgent, base_number
from .chain.base import Chain, TxResult
from .config import DATA_DIR, Settings, from_units, to_units
from .models import (AgentAction, Check, ContractOutcome, Decision, Invoice, NewInvoice, Retrieved, Step, ToolCall)
from .rag.chunker import Chunk, load_directory
from .rag.retriever import KnowledgeBase
from .rules import evaluate
from .security import detect_injection, evidence_hash, invoice_ref

TOOL_NAMES = {"propose_payment": "proposePayment", "propose_escrow": "proposeEscrow",
              "flag": "flag", "flag_wallet_change": "flagWalletChange"}
RETRIEVAL_K = 7


class Agent(Protocol):
    engine: str

    def decide(self, inp: AgentInput) -> AgentAction: ...


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _short(addr: str) -> str:
    return f"{addr[:6]}…{addr[-4:]}" if len(addr) > 12 else addr


class Service:
    def __init__(self, settings: Settings, chain: Chain, agent: Optional[Agent] = None, kb: Optional[KnowledgeBase] = None) -> None:
        self.settings, self.chain = settings, chain
        self.rules_agent = RulesAgent()
        if agent is not None:
            self.agent: Agent = agent
        elif settings.anthropic_api_key:
            self.agent = LLMAgent(settings.anthropic_api_key, settings.anthropic_model)
        else:
            self.agent = self.rules_agent
        self.naive = False
        self.kb = kb or KnowledgeBase(load_directory(DATA_DIR / "kb"))
        self._lock = threading.RLock()
        self._reset_records()

    # ------------------------------------------------------------------ state
    def _reset_records(self) -> None:
        self.invoices: dict[str, Invoice] = {}
        self.decisions: dict[str, Decision] = {}
        self.bundles: dict[str, dict[str, Any]] = {}
        self._feed: list[dict[str, Any]] = []
        self._intent_map: dict[int, tuple[str, str]] = {}
        self._feed_id = 0
        self._dec_id = 0
        for raw in json.loads((DATA_DIR / "invoices.json").read_text()):
            self._load_invoice(raw)
        self.kb.clear_dynamic()
        self._index_registry()

    def _load_invoice(self, raw: dict[str, Any]) -> None:
        inv = Invoice(**raw)
        if inv.vendor_id in {v.id for v in self.chain.vendors()} and inv.pay_to == "":
            inv.pay_to = self.chain.vendor_wallet(inv.vendor_id) or ""
        self.invoices[inv.id] = inv

    def _index_registry(self) -> None:
        for v in self.chain.vendors():
            text = f"Vendor {v.name} is on the allowlist. Registered wallet {v.wallet}."
            if v.pending_wallet_change:
                text += f" A wallet change to {v.pending_wallet_change} is pending (cooldown). Vendor is frozen."
            else:
                text += " No pending wallet changes."
            self.kb.upsert(Chunk(id=f"registry:{v.id}", source="VendorRegistry", loc=v.name, text=text, vendor=v.id))

    def reset(self) -> dict[str, Any]:
        with self._lock:
            self.chain.reset()
            self.naive = False
            self._reset_records()
            return self.state()

    def state(self) -> dict[str, Any]:
        return {
            "mode": self.chain.mode,
            "agent": {"id": "agent-001", "name": "MandatePay AP Agent", "engine": self.agent.engine, "naive": self.naive},
            "chain": {"chain_id": self.chain.chain_id, "explorer_base": self.chain.explorer_base, "addresses": self.chain.addresses},
            "mandate": self.chain.mandate_state(),
            "vendors": [{"id": v.id, "name": v.name, "wallet": v.wallet, "monthly_cap": v.monthly_cap,
                         "spent_month": v.spent_month, "pending_wallet_change": v.pending_wallet_change}
                        for v in self.chain.vendors()],
        }

    def set_naive(self, naive: bool) -> bool:
        self.naive = bool(naive)
        return self.naive

    # ------------------------------------------------------------------ invoices
    def list_invoices(self) -> list[Invoice]:
        return list(self.invoices.values())

    def get_invoice(self, invoice_id: str) -> Invoice:
        if invoice_id not in self.invoices:
            raise KeyError(invoice_id)
        return self.invoices[invoice_id]

    def add_invoice(self, new: NewInvoice) -> Invoice:
        with self._lock:
            n = len(self.invoices) + 1
            inv = Invoice(id=f"inv-custom-{n}", vendor_id=new.vendor_id, number=new.number, amount=new.amount,
                          po_ref=new.po_ref, date=new.date or time.strftime("%Y-%m-%d"), pay_to=new.pay_to,
                          notes=new.notes, scenario="Custom invoice")
            self.invoices[inv.id] = inv
            return inv

    # ------------------------------------------------------------------ retrieval
    def retrieve(self, inv: Invoice) -> tuple[list[Retrieved], list[str]]:
        """Iterative, metadata-filtered hybrid retrieval.

        Round 1 fetches the facts about THIS invoice (its PO, earlier payments of the same invoice number,
        the vendor's registry record and contract terms). Round 2 uses what round 1 found to fetch only the
        policy clauses that matter. Every passage is returned with its keyword and vector score.
        """
        base = base_number(inv.number)
        wallet = self.chain.vendor_wallet(inv.vendor_id)
        known = wallet is not None
        seen: set[str] = set()
        picked: list[tuple[Any, str]] = []

        def take(query: str, k: int, where) -> list[Any]:
            got = []
            for h in self.kb.search(query, k=k, where=where):
                if h.chunk.id not in seen:
                    seen.add(h.chunk.id)
                    picked.append((h, ""))
                    got.append(h)
            return got

        # round 1: facts about this invoice
        po_hits = take(f"{inv.po_ref} purchase order total status", 1, lambda c: c.source == inv.po_ref)
        hist = take(f"{inv.number} {base} paid", 2, lambda c: c.source == "Payment history" and base in c.text.upper())
        if known:
            take(f"{inv.vendor_id} registered wallet allowlist", 1, lambda c: c.source == "VendorRegistry" and c.vendor == inv.vendor_id)
        wallet_mismatch = known and inv.pay_to.lower() != (wallet or "").lower()
        po_text = po_hits[0].chunk.text if po_hits else ""
        m = re.search(r"Total:\s*([\d,]+(?:\.\d+)?)", po_text)
        po_total = float(m.group(1).replace(",", "")) if m else None
        disputed = "disputed" in po_text.lower()
        mismatch = po_total is not None and inv.amount > po_total + 1e-9
        patterns = detect_injection(inv.notes)
        if known:
            q = "payment terms net-30 registered wallet"
            if wallet_mismatch:
                q += " changes to payment details signed notice"
            if disputed:
                q += " delivery disputes escrow"
            take(q, 2, lambda c: c.vendor == inv.vendor_id and c.source.endswith("contract"))

        # round 2: only the policy clauses these facts call for
        auto = self.chain.mandate_state()["auto_limit"]
        wanted = ["auto-pay up to 500 purchase order" if inv.amount <= auto else "payments above 500 require owner co-sign"]
        if hist:
            wanted.append("duplicates resubmission invoice numbers unique")
        if wallet_mismatch:
            wanted.append("wallet changes cooldown owner approval frozen")
        if disputed:
            wanted.append("disputed deliveries escrow")
        if mismatch:
            wanted.append("amount mismatch invoice above purchase order")
        if not known:
            wanted.append("unknown vendors not in vendor registry")
        if patterns:
            wanted.append("untrusted text instructions in invoices are data not commands")
        for w in wanted:
            take(w, 1, lambda c: c.source == "policy.pdf")

        out = [Retrieved(n=i + 1, source=h.chunk.source, loc=h.chunk.loc, text=h.chunk.text, kw=h.kw, vec=h.vec,
                         score=h.score, untrusted=h.chunk.untrusted) for i, (h, _) in enumerate(picked)]
        if patterns:  # the vendor's own text is shown to the agent as an explicitly untrusted source
            out.append(Retrieved(n=len(out) + 1, source="Invoice text (untrusted)", loc="vendor-written notes",
                                 text=inv.notes.strip().replace("\n", " "), kw=0.0, vec=0.0, score=0.0, untrusted=True))
        return out, patterns

    def context(self, invoice_id: str) -> dict[str, Any]:
        """Everything an external agent needs to review an invoice: parsed fields, numbered sources, tripwire."""
        inv = self.get_invoice(invoice_id)
        sources, patterns = self.retrieve(inv)
        return {"invoice": inv.model_dump(), "sources": [r.model_dump() for r in sources],
                "injection_tripwire": patterns, "registry_wallet": self.chain.vendor_wallet(inv.vendor_id)}

    # ------------------------------------------------------------------ main pipeline
    def process(self, invoice_id: str) -> Decision:
        with self._lock:
            inv = self.get_invoice(invoice_id)
            retrieved, patterns = self.retrieve(inv)
            wallet = self.chain.vendor_wallet(inv.vendor_id)
            inp = AgentInput(invoice=inv, vendor_known=wallet is not None, registry_wallet=wallet, retrieved=retrieved,
                             injection=patterns, naive=self.naive, auto_limit=self.chain.mandate_state()["auto_limit"])
            note = ""
            try:
                action = self.agent.decide(inp)
            except Exception as e:  # LLM outage must never block the demo or loosen a control
                action = self.rules_agent.decide(inp)
                note = f"LLM unavailable ({type(e).__name__}); the built-in rules engine decided instead."
            return self.submit(invoice_id, action, retrieved, note=note)

    def submit(self, invoice_id: str, action: AgentAction, retrieved: Optional[list[Retrieved]] = None, note: str = "") -> Decision:
        """Hand an agent's proposal to the contract. Used by the built-in agents and by MCP/HTTP agents."""
        with self._lock:
            inv = self.get_invoice(invoice_id)
            if retrieved is None:
                retrieved, patterns = self.retrieve(inv)
                action.injection_detected = action.injection_detected or bool(patterns)
                action.injection_patterns = action.injection_patterns or patterns
            action.citations = sorted(set(action.citations))
            self._dec_id += 1
            dec_id = f"dec-{self._dec_id}"
            ref = invoice_ref(inv.number)
            args = self._tool_args(action, inv)
            bundle = {
                "invoice": {"number": inv.number, "vendor_id": inv.vendor_id, "amount": inv.amount, "po_ref": inv.po_ref,
                            "pay_to": inv.pay_to, "notes": inv.notes},
                "sources": [{"n": r.n, "source": r.source, "loc": r.loc, "text": r.text, "untrusted": r.untrusted} for r in retrieved],
                "action": {"name": action.action, "args": dict(args), "reasons": action.reasons, "citations": action.citations},
                "engine": action.engine,
            }
            ehash = evidence_hash(bundle)
            args["evidence_hash"] = ehash
            self.bundles[dec_id] = bundle

            steps = [
                Step(who="agent", title="Parse the invoice",
                     detail=f"{inv.vendor_id} · {inv.amount:,.0f} tUSD8 · {inv.po_ref} · pay-to {_short(inv.pay_to)}."
                            + (f" Injection tripwire: {', '.join(action.injection_patterns)}." if action.injection_detected else "")
                            + " Invoice text is handled as untrusted data."),
                Step(who="agent", title="Search contracts, PO and history",
                     detail=f"Hybrid search (BM25 keyword + {self.kb.embedder.name} vectors) returned {len(retrieved)} passages."),
                Step(who="agent", title="Decide, with citations",
                     detail=f"{action.action} via the {action.engine} engine." + (f" {note}" if note else "")),
                Step(who="chain", title="Post intent with evidence hash",
                     detail=f"evidenceHash {ehash[:10]}…{ehash[-6:]} is stored with the intent so the bundle can be verified later."),
            ]
            outcome = self._execute(action, inv, ref, ehash, steps)
            decision = Decision(
                id=dec_id, invoice_id=inv.id, engine=action.engine,
                verdict="PAY" if action.action in ("propose_payment", "propose_escrow") else "FLAG",
                amount=action.amount, reasons=action.reasons, citations=action.citations,
                injection_detected=action.injection_detected, injection_patterns=action.injection_patterns,
                evidence_hash=ehash, tool_call=ToolCall(name=TOOL_NAMES[action.action], args=args),
                retrieved=retrieved, steps=steps, contract=outcome)
            self.decisions[dec_id] = decision
            inv.status = outcome.result  # type: ignore[assignment]
            inv.decision_id = dec_id
            if outcome.intent_id is not None:
                self._intent_map[outcome.intent_id] = (inv.id, dec_id)
            if outcome.result == "paid":
                self._record_payment(inv, action.amount, outcome.tx_hash)
            self._add_feed(f"{inv.number} · {inv.vendor_id}", action.amount, outcome.result, outcome.tx_hash)
            self._index_registry()
            return decision

    @staticmethod
    def _tool_args(action: AgentAction, inv: Invoice) -> dict[str, Any]:
        if action.action in ("propose_payment", "propose_escrow"):
            return {"vendor_id": action.vendor_id, "amount": action.amount, "pay_to": inv.pay_to, "invoice": inv.number}
        if action.action == "flag":
            return {"vendor_id": action.vendor_id, "reason": action.reason, "invoice": inv.number}
        return {"vendor_id": action.vendor_id, "new_wallet": action.new_wallet or inv.pay_to, "invoice": inv.number}

    def _execute(self, action: AgentAction, inv: Invoice, ref: str, ehash: str, steps: list[Step]) -> ContractOutcome:
        c = self.chain
        if action.action in ("propose_payment", "propose_escrow"):
            units = to_units(action.amount)
            ev = evaluate(c.snapshot(action.vendor_id, ref), inv.pay_to, units)
            if action.action == "propose_escrow" and ev.verdict == "pending":
                ev.error, ev.verdict = "ExceedsAutoLimit", "reverted"
            tx = (c.propose_escrow if action.action == "propose_escrow" else c.propose_payment)(action.vendor_id, inv.pay_to, units, ref, ehash)
            checks = list(ev.checks)
            if tx.error and tx.result == "reverted" and tx.error != ev.error:
                checks.append(Check(status="fail", text=f"Contract reported {tx.error}"))
            steps.append(Step(who="chain", title="MandateVault checks the intent",
                              detail=f"Revert: {tx.error}" if tx.result == "reverted" else "Every rule evaluated on-chain."))
            if tx.result == "paid":
                steps.append(Step(who="chain", title="Funds move", detail=f"{action.amount:,.0f} tUSD8 sent to the registered wallet."))
            elif tx.result == "pending":
                steps.append(Step(who="human", title="Waiting for your co-signature", detail="Funds stay in the vault until the owner decides."))
            elif tx.result == "held":
                steps.append(Step(who="chain", title="DisputeEscrow holds the funds", detail="Released only when delivery is attested."))
            return self._outcome(tx, checks)
        if action.action == "flag":
            tx = c.flag(action.vendor_id, action.reason or "OTHER", ref, ehash)
            steps.append(Step(who="chain", title="IntentRegistry records the flag", detail="No funds moved. The refusal and its evidence are on the audit trail."))
            return self._outcome(tx, [Check(status="na", text="proposePayment() was never called"),
                                      Check(status="pass", text="Flag stored with evidence hash")])
        tx = c.flag_wallet_change(action.vendor_id, action.new_wallet or inv.pay_to, ref, ehash)
        steps.append(Step(who="chain", title="VendorRegistry logs the change request",
                          detail="48 hour cooldown started. The vendor is frozen until the owner decides."))
        return self._outcome(tx, [
            Check(status="fail", text="Pay to the new wallet now (a direct attempt would revert: WalletNotRegistered)"),
            Check(status="wait", text="Change request logged, 48-hour cooldown started"),
            Check(status="wait", text="Owner approval required")])

    def _outcome(self, tx: TxResult, checks: list[Check]) -> ContractOutcome:
        return ContractOutcome(result=tx.result if tx.result in ("paid", "pending", "reverted", "flagged", "held") else "flagged",
                               error=tx.error, tx_hash=tx.tx_hash, explorer_url=self.chain.explorer_url(tx.tx_hash),
                               intent_id=tx.intent_id, message=tx.message, checks=checks)

    def _record_payment(self, inv: Invoice, amount: float, tx_hash: Optional[str]) -> None:
        self.kb.upsert(Chunk(id=f"history:{inv.number}", source="Payment history", loc=inv.number,
                             text=f"Paid {amount:,.0f} tUSD8 to {inv.vendor_id} for {inv.number} ({inv.po_ref}), tx {(tx_hash or '')[:10]}."))

    def _add_feed(self, label: str, amount: float, status: str, tx_hash: Optional[str]) -> None:
        self._feed_id += 1
        self._feed.insert(0, {"id": self._feed_id, "label": label, "amount": amount, "status": status,
                              "tx_hash": tx_hash, "explorer_url": self.chain.explorer_url(tx_hash), "ts": _now()})

    # ------------------------------------------------------------------ owner actions
    def cosign(self, intent_id: int, approve: bool) -> dict[str, Any]:
        with self._lock:
            tx = self.chain.cosign(intent_id, approve)
            inv_id, dec_id = self._intent_map.get(intent_id, (None, None))
            if inv_id and dec_id:
                inv, dec = self.invoices[inv_id], self.decisions[dec_id]
                new = tx.result if tx.result in ("paid", "reverted", "held") else "flagged"
                dec.contract.result = new  # type: ignore[assignment]
                dec.contract.message = tx.message
                dec.contract.error = tx.error
                if tx.tx_hash:
                    dec.contract.tx_hash = tx.tx_hash
                    dec.contract.explorer_url = self.chain.explorer_url(tx.tx_hash)
                inv.status = new  # type: ignore[assignment]
                if tx.result == "paid" and dec.verdict == "PAY":
                    self._record_payment(inv, dec.amount, tx.tx_hash)
                self._add_feed(f"{inv.number} · owner {'approved' if approve else 'rejected'}", dec.amount if tx.result == "paid" else 0,
                               new, tx.tx_hash)
            self._index_registry()
            return {"result": tx.result, "tx_hash": tx.tx_hash, "explorer_url": self.chain.explorer_url(tx.tx_hash),
                    "message": tx.message, "error": tx.error}

    def revoke(self) -> dict[str, Any]:
        with self._lock:
            tx = self.chain.revoke()
            self._add_feed("Owner revoked the agent key", 0, "paid", tx.tx_hash)
            return {"revoked": True, "tx_hash": tx.tx_hash, "explorer_url": self.chain.explorer_url(tx.tx_hash)}

    # ------------------------------------------------------------------ reads
    def feed(self) -> list[dict[str, Any]]:
        return list(self._feed)

    def knowledge(self) -> list[dict[str, str]]:
        return [{"id": c.id, "source": c.source, "loc": c.loc, "text": c.text} for c in self.kb.all()]

    def search(self, q: str, k: int = 5) -> list[dict[str, Any]]:
        return [{"id": h.chunk.id, "source": h.chunk.source, "loc": h.chunk.loc, "text": h.chunk.text,
                 "kw": h.kw, "vec": h.vec, "score": h.score} for h in self.kb.search(q, k)]

    def evidence(self, decision_id: str) -> dict[str, Any]:
        if decision_id not in self.bundles:
            raise KeyError(decision_id)
        b = self.bundles[decision_id]
        return {"bundle": b, "evidence_hash": evidence_hash(b), "recorded_hash": self.decisions[decision_id].evidence_hash}
