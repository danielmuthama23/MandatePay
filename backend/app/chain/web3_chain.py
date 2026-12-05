"""Web3Chain: talks to the deployed contracts over JSON-RPC (anvil, or the Aevum testnet).

The agent key signs only MandateVault.proposePayment / proposeEscrow / flag / flagWalletChange.
The owner key (demo only, see README) signs cosign / revoke / registry approvals. In production the
owner signs from their own wallet and the backend never holds that key.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Optional

from eth_account import Account
from eth_utils import keccak
from web3 import Web3
from web3.logs import DISCARD

from ..config import DATA_DIR, Settings, UNIT, from_units
from ..rules import Snapshot
from ..security import vendor_id32
from .base import TxResult, VendorState

ABI_DIR = Path(__file__).parent / "abis"
ZERO = "0x0000000000000000000000000000000000000000"
REPO_ROOT = Path(__file__).resolve().parents[3]


def _abi(name: str) -> list[dict[str, Any]]:
    return json.loads((ABI_DIR / f"{name}.json").read_text())


def _b32(h: str) -> bytes:
    return bytes.fromhex(h[2:]) if h.startswith("0x") else h.encode().ljust(32, b"\0")


class Web3Chain:
    mode = "chain"

    def __init__(self, s: Settings) -> None:
        self.s = s
        self.w3 = Web3(Web3.HTTPProvider(s.rpc_url, request_kwargs={"timeout": 30}))
        if not self.w3.is_connected():
            raise RuntimeError(f"Cannot reach the RPC at {s.rpc_url}. Start anvil or set RPC_URL.")
        self.chain_id = self.w3.eth.chain_id
        self.explorer_base = s.explorer_base
        dep_path = Path(s.deployments_file) if s.deployments_file else REPO_ROOT / "contracts" / "deployments" / f"{self.chain_id}.json"
        dep = json.loads(dep_path.read_text())
        self.addresses = {k: v for k, v in dep.items() if isinstance(v, str) and v.startswith("0x") and k not in ("Owner", "Agent")}
        c = lambda n, a: self.w3.eth.contract(address=Web3.to_checksum_address(a), abi=_abi(n))  # noqa: E731
        self.vault = c("MandateVault", dep["MandateVault"])
        self.registry = c("VendorRegistry", dep["VendorRegistry"])
        self.intents = c("IntentRegistry", dep["IntentRegistry"])
        self.escrow = c("DisputeEscrow", dep["DisputeEscrow"])
        self.token = c("MockTUSD8", dep["tUSD8"])  # ERC-20 view: only balanceOf is used
        self.agent = Account.from_key(s.agent_private_key)
        self.owner = Account.from_key(s.owner_private_key) if s.owner_private_key else None
        self._vendor_defs = json.loads((DATA_DIR / "vendors.json").read_text())
        self._errors: dict[str, str] = {}
        for n in ("MandateVault", "VendorRegistry", "IntentRegistry", "DisputeEscrow"):
            for e in _abi(n):
                if e["type"] == "error":
                    sig = f"{e['name']}({','.join(i['type'] for i in e['inputs'])})"
                    self._errors["0x" + keccak(text=sig)[:4].hex()] = e["name"]

    # ------------------------------------------------------------------ helpers
    def explorer_url(self, tx_hash: Optional[str]) -> Optional[str]:
        return f"{self.explorer_base}/tx/{tx_hash}" if (tx_hash and self.explorer_base) else None

    def reset(self) -> None:
        raise RuntimeError("Reset is a simulation feature. Redeploy the contracts to start over.")

    def _revert_name(self, exc: Exception) -> str:
        blobs = [str(exc), repr(getattr(exc, "args", "")), str(getattr(exc, "data", ""))]
        for blob in blobs:
            for m in sorted(re.findall(r"0x[0-9a-fA-F]{8,}", blob), key=len, reverse=True):
                sel = m[:10].lower()
                if sel in self._errors:
                    return self._errors[sel]
        for blob in blobs:
            m = re.search(r"revert(?:ed)?:?\s*([A-Za-z0-9_ ]+)", blob)
            if m:
                return m.group(1).strip()[:60]
        return "Reverted"

    def _send(self, fn, acct) -> tuple[Optional[str], Optional[str], Any]:
        """Returns (tx_hash, error_name, receipt). A static call first decodes the revert reason; if it
        would revert we still broadcast the tx with a fixed gas limit so the failed attempt is on-chain."""
        err: Optional[str] = None
        try:
            fn.call({"from": acct.address})
        except Exception as e:  # noqa: BLE001
            err = self._revert_name(e)
        base = {"from": acct.address, "nonce": self.w3.eth.get_transaction_count(acct.address, "pending"),
                "chainId": self.chain_id, "gasPrice": self.w3.eth.gas_price}
        if err:
            if not self.s.send_reverted_txs:
                return None, err, None
            tx = fn.build_transaction({**base, "gas": 600_000})
        else:
            gas = int(fn.estimate_gas({"from": acct.address}) * 1.3) + 20_000
            tx = fn.build_transaction({**base, "gas": gas})
        signed = acct.sign_transaction(tx)
        h = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        rcpt = self.w3.eth.wait_for_transaction_receipt(h, timeout=90)
        txh = "0x" + h.hex().removeprefix("0x")
        if rcpt.status == 0 and not err:
            err = "Reverted"
        return txh, err, rcpt

    def _need_owner(self):
        if not self.owner:
            raise RuntimeError("OWNER_PRIVATE_KEY is not set. Owner actions are unavailable in this deployment.")
        return self.owner

    def _event(self, contract, name: str, rcpt) -> list[Any]:
        return list(getattr(contract.events, name)().process_receipt(rcpt, errors=DISCARD))

    # ------------------------------------------------------------------ reads
    def vendor_wallet(self, vendor_id: str) -> Optional[str]:
        w = self.registry.functions.walletOf(vendor_id32(vendor_id)).call()
        return None if w == ZERO else w

    def snapshot(self, vendor_id: str, invoice_ref: str) -> Snapshot:
        v32 = vendor_id32(vendor_id)
        m = self.vault.functions.mandate().call()  # agent, auto, hard, daily, expiresAt, revoked
        pw, _ = self.registry.functions.pendingChange(v32).call()
        w = self.registry.functions.walletOf(v32).call()
        return Snapshot(
            revoked=m[5], expired=self.w3.eth.get_block("latest")["timestamp"] >= m[4],
            auto_limit=m[1], hard_cap=m[2], daily_cap=m[3],
            spent_today=self.vault.functions.spentToday().call(),
            vendor_spent=self.vault.functions.vendorSpent(v32).call(),
            vendor_cap=self.vault.functions.vendorCap(v32).call(),
            vendor_active=self.registry.functions.isActive(v32).call(),
            vendor_wallet=w, vendor_pending_change=None if pw == ZERO else pw,
            invoice_used=self.vault.functions.invoiceUsed(_b32(invoice_ref)).call(),
            balance=self.vault.functions.balance().call())

    def mandate_state(self) -> dict[str, Any]:
        m = self.vault.functions.mandate().call()
        return {"auto_limit": from_units(m[1]), "hard_cap": from_units(m[2]), "daily_cap": from_units(m[3]),
                "spent_today": from_units(self.vault.functions.spentToday().call()),
                "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(m[4])), "revoked": m[5]}

    def vendors(self) -> list[VendorState]:
        out = []
        for v in self._vendor_defs:
            v32 = vendor_id32(v["id"])
            pw, ready = self.registry.functions.pendingChange(v32).call()
            w = self.registry.functions.walletOf(v32).call()
            out.append(VendorState(v["id"], v["name"], w, from_units(self.vault.functions.vendorCap(v32).call()),
                                   from_units(self.vault.functions.vendorSpent(v32).call()),
                                   None if pw == ZERO else pw,
                                   time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ready)) if pw != ZERO else None))
        return out

    # ------------------------------------------------------------------ agent writes
    def propose_payment(self, vendor_id, pay_to, amount_units, invoice_ref, evidence) -> TxResult:
        fn = self.vault.functions.proposePayment(vendor_id32(vendor_id), Web3.to_checksum_address(pay_to),
                                                 amount_units, _b32(invoice_ref), _b32(evidence))
        tx, err, rc = self._send(fn, self.agent)
        if err:
            return TxResult("reverted", err, tx, None, f"Contract reverted with {err}.")
        paid = self._event(self.vault, "PaymentExecuted", rc)
        pend = self._event(self.vault, "PaymentPendingCosign", rc)
        if paid:
            return TxResult("paid", None, tx, paid[0]["args"]["intentId"], "Funds sent to the registered wallet.")
        return TxResult("pending", None, tx, pend[0]["args"]["intentId"], "Above the auto-pay limit: waiting for the owner to co-sign.")

    def propose_escrow(self, vendor_id, pay_to, amount_units, invoice_ref, evidence) -> TxResult:
        deadline = int(time.time()) + 14 * 86400
        fn = self.vault.functions.proposeEscrow(vendor_id32(vendor_id), Web3.to_checksum_address(pay_to), amount_units,
                                                _b32(invoice_ref), _b32(evidence), deadline)
        tx, err, rc = self._send(fn, self.agent)
        if err:
            return TxResult("reverted", err, tx, None, f"Contract reverted with {err}.")
        ev = self._event(self.vault, "EscrowFunded", rc)[0]["args"]
        return TxResult("held", None, tx, ev["intentId"], "Funds are locked in DisputeEscrow until delivery is attested.")

    def flag(self, vendor_id, reason, invoice_ref, evidence) -> TxResult:
        fn = self.vault.functions.flag(vendor_id32(vendor_id), reason.encode()[:32].ljust(32, b"\0"), _b32(invoice_ref), _b32(evidence))
        tx, err, rc = self._send(fn, self.agent)
        if err:
            return TxResult("reverted", err, tx, None, f"Contract reverted with {err}.")
        iid = self._event(self.vault, "Flagged", rc)[0]["args"]["intentId"]
        return TxResult("flagged", None, tx, iid, f"Flag recorded ({reason}). No funds moved.")

    def flag_wallet_change(self, vendor_id, new_wallet, invoice_ref, evidence) -> TxResult:
        fn = self.vault.functions.flagWalletChange(vendor_id32(vendor_id), Web3.to_checksum_address(new_wallet), _b32(invoice_ref), _b32(evidence))
        tx, err, rc = self._send(fn, self.agent)
        if err:
            return TxResult("reverted", err, tx, None, f"Contract reverted with {err}.")
        iid = self._event(self.vault, "Flagged", rc)[0]["args"]["intentId"]
        return TxResult("held", None, tx, iid, "Wallet change requested. Vendor frozen for the 48 hour cooldown.")

    # ------------------------------------------------------------------ owner writes
    def cosign(self, intent_id: int, approve: bool) -> TxResult:
        o = self._need_owner()
        kind, status, vendor32 = self.intents.functions.get(intent_id).call()[:3]
        if kind == 0:  # payment
            tx, err, _ = self._send(self.vault.functions.cosign(intent_id, approve), o)
            if err:
                return TxResult("reverted", err, tx, intent_id, f"Even with your co-signature the contract refused: {err}.")
            return TxResult("paid" if approve else "cancelled", None, tx, intent_id,
                            "Co-signed. Funds sent to the registered wallet." if approve else "Payment cancelled. No funds moved.")
        if kind == 3:  # escrow
            logs = self.vault.events.EscrowFunded().get_logs(from_block=0, argument_filters={"intentId": intent_id})
            eid = logs[0]["args"]["escrowId"]
            fn = self.escrow.functions.attestDelivery(eid) if approve else self.escrow.functions.refund(eid)
            tx, err, _ = self._send(fn, o)
            if err:
                return TxResult("reverted", err, tx, intent_id, f"Escrow call reverted: {err}.")
            return TxResult("paid" if approve else "cancelled", None, tx, intent_id,
                            "Delivery attested. Escrow released to the vendor." if approve else "Escrow refunded to the vault.")
        if kind == 2:  # wallet change
            fn = self.registry.functions.approveWalletChange(vendor32) if approve else self.registry.functions.rejectWalletChange(vendor32)
            tx, err, _ = self._send(fn, o)
            if err == "CooldownActive":
                return TxResult("held", err, tx, intent_id, "The registry enforces a 48 hour cooldown, so approval is not possible yet. The vendor stays frozen.")
            if err:
                return TxResult("reverted", err, tx, intent_id, f"Registry call reverted: {err}.")
            return TxResult("paid" if approve else "cancelled", None, tx, intent_id,
                            "Wallet change approved." if approve else "Wallet change rejected. The old wallet stays registered.")
        return TxResult("reverted", "NotPending", None, intent_id, "Nothing to decide on this intent.")

    def revoke(self) -> TxResult:
        tx, err, _ = self._send(self.vault.functions.revokeAgent(), self._need_owner())
        return TxResult("reverted" if err else "paid", err, tx, None, "Agent session key revoked on-chain.")
