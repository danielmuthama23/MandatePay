"""Pure re-statement of the on-chain rules in MandateVault.proposePayment.

Used for two things:
  1. the simulated chain (so the demo runs with no node), and
  2. showing the human a per-rule checklist before/after the real contract decides.
In chain mode the contract is always the source of truth; this module only explains.
The order of checks and the error names mirror contracts/src/MandateVault.sol.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import from_units
from .models import Check


@dataclass
class Snapshot:
    revoked: bool
    expired: bool
    auto_limit: int
    hard_cap: int
    daily_cap: int
    spent_today: int
    vendor_spent: int
    vendor_cap: int
    vendor_active: bool
    vendor_wallet: str
    vendor_pending_change: Optional[str]
    invoice_used: bool
    balance: int = 10**18


@dataclass
class Evaluation:
    verdict: str  # paid | pending | reverted
    error: Optional[str]
    checks: list[Check]


def _fmt(units: int) -> str:
    return f"{from_units(units):,}"


def evaluate(s: Snapshot, pay_to: str, amount: int) -> Evaluation:
    err: Optional[str] = None

    def first(name: str, bad: bool) -> bool:
        nonlocal err
        if bad and err is None:
            err = name
        return bad

    checks: list[Check] = []
    checks.append(Check(status="fail" if first("SessionKeyRevoked", s.revoked) else "pass",
                        text="Session key is active" + (" (owner revoked it)" if s.revoked else "")))
    checks.append(Check(status="fail" if first("MandateExpired", s.expired) else "pass", text="Mandate has not expired"))
    first("ZeroAmount", amount == 0)
    checks.append(Check(status="fail" if first("VendorNotActive", not s.vendor_active) else "pass",
                        text="Vendor is on the allowlist"))
    frozen = s.vendor_pending_change is not None
    checks.append(Check(status="fail" if first("VendorFrozen", frozen) else "pass",
                        text="Vendor has no pending wallet change" if not frozen else "Vendor is frozen: a wallet change is pending"))
    wallet_bad = pay_to.lower() != s.vendor_wallet.lower()
    checks.append(Check(status="fail" if first("WalletNotRegistered", wallet_bad) else "pass",
                        text="Pay-to wallet matches VendorRegistry" if not wallet_bad
                        else "Pay-to wallet does not match VendorRegistry"))
    checks.append(Check(status="fail" if first("DuplicateInvoice", s.invoice_used) else "pass",
                        text="Invoice reference has not been used before" if not s.invoice_used else "Invoice reference was already used"))
    checks.append(Check(status="fail" if first("ExceedsHardCap", amount > s.hard_cap) else "pass",
                        text=f"Amount {_fmt(amount)} is within the hard cap of {_fmt(s.hard_cap)}"))
    day = s.spent_today + amount
    checks.append(Check(status="fail" if first("ExceedsDailyCap", day > s.daily_cap) else "pass",
                        text=f"Daily total {_fmt(day)} is within {_fmt(s.daily_cap)}"))
    vs = s.vendor_spent + amount
    cap_bad = s.vendor_cap == 0 or vs > s.vendor_cap
    checks.append(Check(status="fail" if first("ExceedsVendorCap", cap_bad) else "pass",
                        text=f"Vendor total {_fmt(vs)} is within {_fmt(s.vendor_cap)}"))
    if amount <= s.auto_limit:
        checks.append(Check(status="pass", text=f"Under the auto-pay limit of {_fmt(s.auto_limit)}"))
    else:
        checks.append(Check(status="wait", text=f"Above the auto-pay limit of {_fmt(s.auto_limit)}, needs your co-signature"))

    if err:
        return Evaluation("reverted", err, checks)
    return Evaluation("paid" if amount <= s.auto_limit else "pending", None, checks)
