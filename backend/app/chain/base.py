"""Chain client interface. Two implementations: SimChain (no node) and Web3Chain (real EVM)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from ..rules import Snapshot


@dataclass
class TxResult:
    result: str  # paid | pending | reverted | flagged | held | cancelled
    error: Optional[str] = None
    tx_hash: Optional[str] = None
    intent_id: Optional[int] = None
    message: str = ""


@dataclass
class VendorState:
    id: str
    name: str
    wallet: str
    monthly_cap: float
    spent_month: float
    pending_wallet_change: Optional[str] = None
    change_ready_at: Optional[str] = None


class Chain(Protocol):
    mode: str
    chain_id: int
    explorer_base: str
    addresses: dict[str, str]

    def snapshot(self, vendor_id: str, invoice_ref: str) -> Snapshot: ...
    def mandate_state(self) -> dict[str, Any]: ...
    def vendors(self) -> list[VendorState]: ...
    def vendor_wallet(self, vendor_id: str) -> Optional[str]: ...
    def propose_payment(self, vendor_id: str, pay_to: str, amount_units: int, invoice_ref: str, evidence: str) -> TxResult: ...
    def propose_escrow(self, vendor_id: str, pay_to: str, amount_units: int, invoice_ref: str, evidence: str) -> TxResult: ...
    def flag(self, vendor_id: str, reason: str, invoice_ref: str, evidence: str) -> TxResult: ...
    def flag_wallet_change(self, vendor_id: str, new_wallet: str, invoice_ref: str, evidence: str) -> TxResult: ...
    def cosign(self, intent_id: int, approve: bool) -> TxResult: ...
    def revoke(self) -> TxResult: ...
    def reset(self) -> None: ...
    def explorer_url(self, tx_hash: Optional[str]) -> Optional[str]: ...
