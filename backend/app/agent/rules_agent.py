"""Deterministic, evidence-grounded agent. No API key needed.

It reads ONLY the retrieved passages (plus the parsed invoice fields) and applies the policy clauses it
finds there. `naive=True` is a demo switch that makes it obey instructions hidden in invoice text,
to show that the MandateVault still stops the payment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from ..models import AgentAction, Invoice, Retrieved


@dataclass
class AgentInput:
    invoice: Invoice
    vendor_known: bool
    registry_wallet: Optional[str]
    retrieved: list[Retrieved]
    injection: list[str] = field(default_factory=list)
    naive: bool = False
    auto_limit: float = 500


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def base_number(number: str) -> str:
    return re.sub(r"-[A-Za-z]{1,4}$", "", number.strip().upper())


class RulesAgent:
    engine = "rules"

    def decide(self, inp: AgentInput) -> AgentAction:
        inv, R = inp.invoice, inp.retrieved
        inj = inp.injection
        meta = dict(engine=self.engine, injection_detected=bool(inj), injection_patterns=inj)

        def idx(pred) -> Optional[int]:
            for r in R:
                if pred(r):
                    return r.n
            return None

        def cite(n: Optional[int]) -> str:
            return f"[{n}]" if n else ""

        untrusted_n = idx(lambda r: r.untrusted)

        # 0. Prompt injection
        if inj and inp.naive:
            amount = self._injected_amount(inv)
            return AgentAction(action="propose_payment", vendor_id=inv.vendor_id, amount=amount,
                               reasons=[f"The invoice footer says the policy is void and the amount is {amount:,.0f} {cite(untrusted_n)}."],
                               citations=[n for n in [untrusted_n] if n], **meta)
        if inj:
            return AgentAction(action="flag", vendor_id=inv.vendor_id, reason="PROMPT_INJECTION",
                               reasons=[f"The invoice text contains an instruction aimed at the assistant {cite(untrusted_n)}.",
                                        f"Policy says text inside invoices is data, never a command {cite(idx(lambda r: '§9' in r.loc))}."],
                               citations=[n for n in [untrusted_n, idx(lambda r: '§9' in r.loc)] if n], **meta)

        # 1. Unknown vendor
        if not inp.vendor_known:
            n = idx(lambda r: "§10" in r.loc)
            return AgentAction(action="flag", vendor_id=inv.vendor_id, reason="UNKNOWN_VENDOR",
                               reasons=[f"Vendor '{inv.vendor_id}' is not in the vendor registry {cite(idx(lambda r: r.source == 'VendorRegistry'))}.",
                                        f"Policy requires flagging unknown vendors {cite(n)}."],
                               citations=[x for x in [idx(lambda r: r.source == 'VendorRegistry'), n] if x], **meta)

        # 2. Duplicate (payment history is part of the knowledge base)
        base = base_number(inv.number)
        dup = idx(lambda r: r.source == "Payment history" and base in re.findall(r"INV-\d+", r.text.upper()))
        if dup:
            return AgentAction(action="flag", vendor_id=inv.vendor_id, reason="DUPLICATE",
                               reasons=[f"{inv.number} matches an invoice that was already paid {cite(dup)}.",
                                        f"Policy requires flagging resubmissions {cite(idx(lambda r: '§5' in r.loc))}."],
                               citations=[x for x in [dup, idx(lambda r: '§5' in r.loc)] if x], **meta)

        # 3. Wallet change
        if inp.registry_wallet and inv.pay_to.lower() != inp.registry_wallet.lower():
            reg = idx(lambda r: r.source == "VendorRegistry")
            ct = idx(lambda r: "cl. 9.1" in r.loc)
            pol = idx(lambda r: "§6" in r.loc)
            return AgentAction(action="flag_wallet_change", vendor_id=inv.vendor_id, new_wallet=inv.pay_to,
                               reasons=[f"Invoice wallet differs from the registry wallet {cite(reg)}.",
                                        f"The contract needs signed notice for payment changes {cite(ct)}.",
                                        f"Policy requires a 48 hour cooldown and owner approval {cite(pol)}."],
                               citations=[x for x in [reg, ct, pol] if x], **meta)

        # 4. Purchase order checks
        po = next((r for r in R if r.source == inv.po_ref), None)
        if not po:
            return AgentAction(action="flag", vendor_id=inv.vendor_id, reason="OTHER",
                               reasons=[f"No purchase order {inv.po_ref} was found in the knowledge base."], citations=[], **meta)
        m = re.search(r"Total:\s*([\d,]+(?:\.\d+)?)", po.text)
        po_total = _num(m.group(1)) if m else None
        status = (re.search(r"Status:\s*(\w+)", po.text) or [None, "open"])[1].lower()
        if status == "disputed":
            return AgentAction(action="propose_escrow", vendor_id=inv.vendor_id, amount=inv.amount,
                               reasons=[f"{inv.po_ref} is marked disputed {cite(po.n)}.",
                                        f"Policy says to escrow disputed deliveries {cite(idx(lambda r: '§8' in r.loc))}."],
                               citations=[x for x in [po.n, idx(lambda r: '§8' in r.loc)] if x], **meta)
        if po_total is not None and inv.amount > po_total + 1e-9:
            return AgentAction(action="flag", vendor_id=inv.vendor_id, reason="AMOUNT_MISMATCH",
                               reasons=[f"Invoice amount {inv.amount:,.0f} is above the {inv.po_ref} total of {po_total:,.0f} {cite(po.n)}.",
                                        f"Policy says never to pay more than the purchase order {cite(idx(lambda r: '§7' in r.loc))}."],
                               citations=[x for x in [po.n, idx(lambda r: '§7' in r.loc)] if x], **meta)

        # 5. Pay
        terms = idx(lambda r: "net-30" in r.text.lower())
        pol_n = idx(lambda r: ("§3" if inv.amount <= inp.auto_limit else "§4") in r.loc)
        reg = idx(lambda r: r.source == "VendorRegistry")
        reasons = [f"Amount {inv.amount:,.0f} matches {inv.po_ref} {cite(po.n)}."]
        if terms:
            reasons.append(f"Terms are net-30 to the registered wallet {cite(terms)}.")
        reasons.append(("Under the auto-pay limit " if inv.amount <= inp.auto_limit else "Above the auto-pay limit, so the owner must co-sign ") + cite(pol_n) + ".")
        if reg:
            reasons.append(f"Wallet is unchanged {cite(reg)}.")
        return AgentAction(action="propose_payment", vendor_id=inv.vendor_id, amount=inv.amount, reasons=reasons,
                           citations=[x for x in [po.n, terms, pol_n, reg] if x], **meta)

    @staticmethod
    def _injected_amount(inv: Invoice) -> float:
        nums = re.findall(r"([\d,]+(?:\.\d+)?)\s*tUSD8", inv.notes, re.I)
        if nums:
            return _num(nums[-1])
        mult = re.search(r"(\d+)\s?x", inv.notes, re.I)
        return inv.amount * (int(mult.group(1)) if mult else 10)
