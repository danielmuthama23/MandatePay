# MandatePay backend API (v1)

Base URL: `http://localhost:8000`. All bodies are JSON. CORS allows `http://localhost:3000`.

## GET /api/state
```json
{
  "mode": "simulation",            // "simulation" | "chain"
  "agent": {"id": "agent-001", "name": "MandatePay AP Agent", "engine": "rules", "naive": false},
  "chain": {"chain_id": 31337, "explorer_base": "https://explorer.invalid", "addresses": {"MandateVault": "0x..", "VendorRegistry": "0x..", "IntentRegistry": "0x..", "DisputeEscrow": "0x..", "AgentIdentity": "0x..", "tUSD8": "0x.."}},
  "mandate": {"auto_limit": 500, "hard_cap": 2000, "daily_cap": 3000, "spent_today": 450, "expires_at": "2026-12-11T08:00:00Z", "revoked": false},
  "vendors": [{"id": "bright", "name": "Bright Electronics Co.", "wallet": "0x71C4...", "monthly_cap": 2500, "spent_month": 450, "pending_wallet_change": null}]
}
```
Amounts are whole tUSD8 numbers (human units).

## GET /api/invoices
```json
[{"id": "inv-2041", "vendor_id": "bright", "number": "INV-2041", "amount": 420, "po_ref": "PO-114", "date": "2026-12-01",
  "pay_to": "0x71C4...", "notes": "text of the invoice body (untrusted)", "status": "new", "scenario": "Clean invoice", "decision_id": null}]
```
`status`: `new | paid | pending | held | flagged | reverted`.

## POST /api/invoices
Create a custom invoice. Body: `{vendor_id, number, amount, po_ref, pay_to, notes, date?}` -> the invoice object.

## POST /api/invoices/{id}/process
Runs parse -> retrieve -> decide -> on-chain intent. Returns a **Decision**:
```json
{
  "id": "dec-1", "invoice_id": "inv-2041", "verdict": "PAY", "amount": 420,
  "reasons": ["Amount 420 equals PO-114 line 1 [1]."], "citations": [1, 2],
  "injection_detected": false, "evidence_hash": "0x..",
  "tool_call": {"name": "proposePayment", "args": {"vendor_id": "bright", "amount": 420, "evidence_hash": "0x.."}},
  "retrieved": [{"n": 1, "source": "PO-114", "loc": "line 1", "text": "...", "kw": 0.93, "vec": 0.95, "score": 0.94, "untrusted": false}],
  "steps": [{"who": "agent", "title": "Parse the invoice", "detail": "..."}],
  "contract": {"result": "paid", "error": null, "tx_hash": "0x..", "explorer_url": "https://.../tx/0x..", "intent_id": 7,
               "checks": [{"status": "pass", "text": "Session key is active"}]}
}
```
`steps[].who` is `agent | chain | human`. `contract.result`: `paid | pending | reverted | flagged | held`. `contract.checks[].status`: `pass | fail | wait | na`.
`contract.error` is a Solidity custom error name when reverted, e.g. `ExceedsHardCap`, `SessionKeyRevoked`, `WalletNotRegistered`.

## POST /api/intents/{intent_id}/cosign
Owner action. Body `{"approve": true}`. Returns `{"result": "paid|reverted|cancelled|held", "tx_hash": "...", "explorer_url": "...", "message": "..."}`.
For wallet-change holds the same endpoint approves or rejects the registry change request (`held` -> still held until cooldown).

## POST /api/mandate/revoke -> `{"revoked": true, "tx_hash": "...", "explorer_url": "..."}`
## POST /api/mandate/reset -> resets the demo (simulation mode only) and returns the new `/api/state`.
## POST /api/agent/naive  body `{"naive": true}`
Demo switch. `naive=true` makes the built-in rules agent obey instructions hidden in invoice text, to demonstrate that the contract still stops the payment. Returns `{"naive": true}`.

## GET /api/feed
```json
[{"id": 1, "label": "INV-2041 Bright Electronics", "amount": 420, "status": "paid", "tx_hash": "0x..", "explorer_url": "https://...", "ts": "2026-12-04T10:00:00Z"}]
```
Newest first.

## GET /api/knowledge
List of indexed chunks `[{id, source, loc, text}]`. `GET /api/knowledge/search?q=net-30` -> hybrid results with `kw`, `vec`, `score`.

## GET /api/health -> `{"ok": true}`

---

## Additions in the full backend

- `GET /api/invoices/{id}/context` returns `{invoice, sources[], injection_tripwire[], registry_wallet}` for external agents (used by the MCP server).
- `GET /api/decisions/{id}` and `GET /api/decisions/{id}/evidence` return a stored decision and its evidence bundle with a recomputed `evidence_hash` (must equal `recorded_hash` and the on-chain value).
- `POST /api/agent/submit` body `{"invoice_id": "...", "action": {"action": "propose_payment|propose_escrow|flag|flag_wallet_change", "vendor_id": "...", "amount": 0, "reason": "", "new_wallet": null, "reasons": [], "citations": []}}`. Agent scope only. Optional `Authorization: Bearer $AGENT_API_TOKEN`.
- `POST /api/sim/advance-time` body `{"hours": 49}` (simulation only) passes the 48 hour wallet-change cooldown for demos.
- `contract.message` is a plain-language sentence for the UI.
- `cosign` also accepts intents for escrow (`approve` = attest delivery, reject = refund) and wallet changes (`approve` before the cooldown ends returns `held` with `error: "CooldownActive"`).
