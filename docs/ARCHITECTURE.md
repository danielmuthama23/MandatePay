# Architecture

## Trust boundaries

| Component | Trusted? | Why |
|---|---|---|
| Vendor invoice text | No | written by a counterparty. Treated as data everywhere |
| Agent (rules or LLM, or an external MCP client) | No | assumed fallible or hijacked. Its output is a *proposal* |
| Backend service | Partly | it orchestrates and records, but cannot move money the contract forbids |
| MandateVault + registries | Yes | small, tested, the only place limits live |
| Owner | Yes | the only party that can raise limits, co-sign, approve a wallet change or revoke |

## Contracts

- **MandateVault**: holds tUSD8. One mandate (agent key, `autoLimit`, `hardCap`, `dailyCap`, `expiresAt`, `revoked`), per-vendor monthly caps, duplicate-invoice set, pending co-sign queue. Agent functions: `proposePayment`, `proposeEscrow`, `flag`, `flagWalletChange`. Owner functions: `setMandate`, `setVendorCap`, `revokeAgent`, `cosign`, `withdraw`.
- **VendorRegistry**: vendor allowlist and payout wallets. `requestWalletChange` (owner or the vault as operator) starts a 48 hour cooldown and freezes the vendor. Only the owner can approve, and only after the cooldown.
- **IntentRegistry**: append-only audit log written only by the vault. Stores kind, status, vendor, amount, invoice reference, evidence hash, proposer, time.
- **DisputeEscrow**: holds disputed funds. Release by owner or attestor. Refund by owner, or by anyone after the deadline.
- **AgentIdentity**: ERC-8004-style agent record (id, key, metadata URI, active flag, key rotation).

Check order in `proposePayment` (mirrored in `backend/app/rules.py`): live agent key, not revoked, not expired, non-zero amount, vendor active, vendor not frozen, `payTo` equals registry wallet, invoice not used, hard cap, daily cap, vendor cap, then auto-pay or pending co-sign.

## Backend

```
api.py            HTTP routes (docs/API.md)
service.py        pipeline: parse -> retrieve -> decide -> post intent -> contract decides; owner actions; feed
rag/              chunker, BM25, embeddings, hybrid retriever (+ metadata filters)
agent/            rules_agent, llm_agent, tools (the 4-tool surface)
chain/            base interface, sim.py (SimChain), web3_chain.py (Web3Chain), abis/
rules.py          pure re-statement of the vault rules, used by SimChain and the per-rule checklist
security.py       injection tripwire, quarantine wrapper, canonical hashing
mcp_server.py     MCP tools, resource and prompt (agent scope only)
```

## Retrieval

Round 1 (facts about this invoice): its PO, payment history that shares its base invoice number, the vendor's registry record, the vendor's contract terms. Round 2 (policy): only the clauses those facts call for (auto-pay vs co-sign, duplicates, wallet change, disputed delivery, amount mismatch, unknown vendor, untrusted text). Final score is `0.55 * keyword + 0.45 * vector`. The vendor's own invoice text enters the passage list only when the tripwire fires, marked untrusted.

## Evidence

`evidence_hash = keccak256(canonical_json({invoice, sources[], action{name,args,reasons,citations}, engine}))`. The hash goes into `IntentRegistry` with the intent. Anyone with the bundle can verify it.

## Chain client behaviour

`Web3Chain._send`: static call first (decodes the custom error name from the ABI), then broadcast. If the call would revert and `SEND_REVERTED_TXS=true`, the transaction is still broadcast with a fixed gas limit so the refusal appears on-chain as a failed transaction. Owner calls use the owner key, agent calls use the agent key.
