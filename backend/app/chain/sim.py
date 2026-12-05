"""SimChain: an in-memory model of the on-chain contracts for running the demo with no node.

It mirrors MandateVault / VendorRegistry / IntentRegistry / DisputeEscrow rule for rule (see rules.py)
and is covered by tests. Transaction hashes are deterministic placeholders and are labelled as such by
the API (explorer_url is None). For verifiable activity, run chain mode against anvil or the Aevum testnet.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Optional

from ..config import DATA_DIR, UNIT, from_units
from ..rules import Snapshot, evaluate
from ..security import keccak_hex
from .base import TxResult, VendorState

COOLDOWN_S = 48 * 3600
DAY_S = 86400
WINDOW_S = 30 * DAY_S
EXPIRY_S = 7 * DAY_S


@dataclass
class _Vendor:
    id: str
    name: str
    wallet: str
    cap: int
    active: bool = True
    pending: Optional[str] = None
    requested_at: float = 0.0


class SimChain:
    mode = "simulation"
    chain_id = 0
    explorer_base = ""
    addresses: dict[str, str] = {}

    def __init__(self) -> None:
        self.addresses = {k: "0x" + keccak_hex(f"sim-{k}")[2:42] for k in
                          ["MandateVault", "VendorRegistry", "IntentRegistry", "DisputeEscrow", "AgentIdentity", "tUSD8"]}
        self.reset()

    # ------------------------------------------------------------------ lifecycle
    def reset(self) -> None:
        self._offset = 0.0
        self._seq = 0
        self._revoked = False
        self._auto, self._hard, self._daily = 500 * UNIT, 2000 * UNIT, 3000 * UNIT
        self._expires = self._now() + EXPIRY_S
        self._spent: list[tuple[float, int]] = []  # (ts, amount) for daily window
        self._vendor_spent: dict[str, list[tuple[float, int]]] = {}
        self._used: set[str] = set()
        self._intents: dict[int, dict[str, Any]] = {}
        self._escrows: dict[int, dict[str, Any]] = {}
        self._balance = 10_000 * UNIT
        self._vendors: dict[str, _Vendor] = {}
        for v in json.loads((DATA_DIR / "vendors.json").read_text()):
            self._vendors[v["id"]] = _Vendor(v["id"], v["name"], v["wallet"], int(v["monthly_cap"] * UNIT))

    def advance_time(self, hours: float) -> None:
        """Demo helper (simulation only): fast-forward the clock, e.g. to pass the 48h wallet cooldown."""
        self._offset += hours * 3600

    def _now(self) -> float:
        return time.time() + getattr(self, "_offset", 0.0)

    def _tx(self, label: str) -> str:
        self._seq += 1
        return keccak_hex(f"sim-tx-{self._seq}-{label}")

    # ------------------------------------------------------------------ reads
    def _spent_today(self) -> int:
        day = int(self._now() // DAY_S)
        return sum(a for ts, a in self._spent if int(ts // DAY_S) == day)

    def _vendor_month(self, vid: str) -> int:
        w = int(self._now() // WINDOW_S)
        return sum(a for ts, a in self._vendor_spent.get(vid, []) if int(ts // WINDOW_S) == w)

    def vendor_wallet(self, vendor_id: str) -> Optional[str]:
        v = self._vendors.get(vendor_id)
        return v.wallet if v else None

    def snapshot(self, vendor_id: str, invoice_ref: str) -> Snapshot:
        v = self._vendors.get(vendor_id)
        return Snapshot(
            revoked=self._revoked,
            expired=self._now() >= self._expires,
            auto_limit=self._auto, hard_cap=self._hard, daily_cap=self._daily,
            spent_today=self._spent_today(),
            vendor_spent=self._vendor_month(vendor_id),
            vendor_cap=v.cap if v else 0,
            vendor_active=bool(v and v.active),
            vendor_wallet=v.wallet if v else "0x0000000000000000000000000000000000000000",
            vendor_pending_change=v.pending if v else None,
            invoice_used=invoice_ref in self._used,
            balance=self._balance,
        )

    def mandate_state(self) -> dict[str, Any]:
        return {
            "auto_limit": from_units(self._auto), "hard_cap": from_units(self._hard), "daily_cap": from_units(self._daily),
            "spent_today": from_units(self._spent_today()),
            "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self._expires)),
            "revoked": self._revoked,
        }

    def vendors(self) -> list[VendorState]:
        out = []
        for v in self._vendors.values():
            ready = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(v.requested_at + COOLDOWN_S)) if v.pending else None
            out.append(VendorState(v.id, v.name, v.wallet, from_units(v.cap), from_units(self._vendor_month(v.id)), v.pending, ready))
        return out

    def explorer_url(self, tx_hash: Optional[str]) -> Optional[str]:
        return None  # simulated hashes have no explorer page

    # ------------------------------------------------------------------ writes
    def _record(self, kind: str, status: str, vendor_id: str, amount: int, ref: str, evidence: str) -> int:
        iid = len(self._intents)
        self._intents[iid] = dict(kind=kind, status=status, vendor_id=vendor_id, amount=amount, ref=ref, evidence=evidence)
        return iid

    def _spend(self, vendor_id: str, amount: int) -> None:
        now = self._now()
        self._spent.append((now, amount))
        self._vendor_spent.setdefault(vendor_id, []).append((now, amount))
        self._balance -= amount

    def propose_payment(self, vendor_id, pay_to, amount_units, invoice_ref, evidence) -> TxResult:
        ev = evaluate(self.snapshot(vendor_id, invoice_ref), pay_to, amount_units)
        tx = self._tx(f"pay-{invoice_ref}")
        if ev.verdict == "reverted":
            return TxResult("reverted", ev.error, tx, None, f"Contract reverted with {ev.error}.")
        self._used.add(invoice_ref)
        if ev.verdict == "paid":
            self._spend(vendor_id, amount_units)
            iid = self._record("payment", "paid", vendor_id, amount_units, invoice_ref, evidence)
            return TxResult("paid", None, tx, iid, "Funds sent to the registered wallet.")
        iid = self._record("payment", "pending", vendor_id, amount_units, invoice_ref, evidence)
        self._intents[iid]["pay_to"] = pay_to
        return TxResult("pending", None, tx, iid, "Above the auto-pay limit: waiting for the owner to co-sign.")

    def propose_escrow(self, vendor_id, pay_to, amount_units, invoice_ref, evidence) -> TxResult:
        ev = evaluate(self.snapshot(vendor_id, invoice_ref), pay_to, amount_units)
        tx = self._tx(f"escrow-{invoice_ref}")
        if ev.verdict == "reverted":
            return TxResult("reverted", ev.error, tx, None, f"Contract reverted with {ev.error}.")
        if ev.verdict == "pending":
            return TxResult("reverted", "ExceedsAutoLimit", tx, None, "Escrow is limited to the auto-pay limit.")
        self._used.add(invoice_ref)
        self._spend(vendor_id, amount_units)
        iid = self._record("escrow", "escrowed", vendor_id, amount_units, invoice_ref, evidence)
        self._escrows[iid] = dict(vendor_id=vendor_id, amount=amount_units, pay_to=pay_to, state="open")
        return TxResult("held", None, tx, iid, "Funds are locked in DisputeEscrow until delivery is attested.")

    def flag(self, vendor_id, reason, invoice_ref, evidence) -> TxResult:
        iid = self._record("flag", "flagged", vendor_id, 0, invoice_ref, evidence)
        return TxResult("flagged", None, self._tx(f"flag-{invoice_ref}"), iid, f"Flag recorded ({reason}). No funds moved.")

    def flag_wallet_change(self, vendor_id, new_wallet, invoice_ref, evidence) -> TxResult:
        v = self._vendors.get(vendor_id)
        tx = self._tx(f"wallet-{invoice_ref}")
        if not v:
            return TxResult("reverted", "UnknownVendor", tx, None, "Unknown vendor.")
        if v.pending:
            return TxResult("reverted", "ChangeAlreadyPending", tx, None, "A wallet change is already pending.")
        v.pending, v.requested_at = new_wallet, self._now()
        iid = self._record("wallet_change", "wallet_change_requested", vendor_id, 0, invoice_ref, evidence)
        self._intents[iid]["new_wallet"] = new_wallet
        return TxResult("held", None, tx, iid, "Wallet change requested. Vendor frozen for the 48 hour cooldown.")

    def cosign(self, intent_id: int, approve: bool) -> TxResult:
        it = self._intents.get(intent_id)
        tx = self._tx(f"cosign-{intent_id}")
        if not it:
            return TxResult("reverted", "UnknownIntent", tx, intent_id, "Unknown intent.")
        kind, status = it["kind"], it["status"]
        if kind == "payment" and status == "pending":
            if not approve:
                it["status"] = "cancelled"
                return TxResult("cancelled", None, tx, intent_id, "Payment cancelled. No funds moved.")
            ev = evaluate(self.snapshot(it["vendor_id"], "__cosign__"), it["pay_to"], it["amount"])
            # like the contract: cosign re-checks vendor, wallet and caps, not revocation, expiry or duplicates
            if ev.error and ev.error not in ("DuplicateInvoice", "SessionKeyRevoked", "MandateExpired"):
                return TxResult("reverted", ev.error, tx, intent_id, f"Even with your co-signature the contract refused: {ev.error}.")
            it["status"] = "paid"
            self._spend(it["vendor_id"], it["amount"])
            return TxResult("paid", None, tx, intent_id, "Co-signed. Funds sent to the registered wallet.")
        if kind == "escrow" and status == "escrowed":
            e = self._escrows[intent_id]
            it["status"] = "released" if approve else "refunded"
            e["state"] = "released" if approve else "refunded"
            if not approve:
                self._balance += e["amount"]
                return TxResult("cancelled", None, tx, intent_id, "Escrow refunded to the vault.")
            return TxResult("paid", None, tx, intent_id, "Delivery attested. Escrow released to the vendor.")
        if kind == "wallet_change" and status == "wallet_change_requested":
            v = self._vendors[it["vendor_id"]]
            if not approve:
                v.pending = None
                it["status"] = "cancelled"
                return TxResult("cancelled", None, tx, intent_id, "Wallet change rejected. The old wallet stays registered.")
            ready = v.requested_at + COOLDOWN_S
            if self._now() < ready:
                hrs = (ready - self._now()) / 3600
                return TxResult("held", "CooldownActive", tx, intent_id,
                                f"Approval recorded but the registry enforces a cooldown: {hrs:.0f} hours remain. The vendor stays frozen.")
            v.wallet, v.pending = it["new_wallet"], None
            it["status"] = "approved"
            return TxResult("paid", None, tx, intent_id, "Wallet change approved. The vendor is unfrozen with the new wallet.")
        return TxResult("reverted", "NotPending", tx, intent_id, "Nothing to decide on this intent.")

    def revoke(self) -> TxResult:
        self._revoked = True
        return TxResult("paid", None, self._tx("revoke"), None, "Agent session key revoked.")
