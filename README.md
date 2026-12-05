# MandatePay

**An AI accounts-payable agent that can only spend what a signed mandate allows.**

Submission for the Aevum Builder Challenge #1 (stablecoin payments on the Aevum testnet, tUSD8).

Small importers pay supplier invoices by hand. It is slow and it is where fraud lives: duplicate invoices, inflated amounts, and the "we changed our bank details" email. Handing the job to an AI agent removes the slowness and adds a new risk: the agent can be tricked by text hidden in an invoice.

MandatePay keeps the speed and removes the trust problem. **The agent reads and decides. A smart contract enforces the limits.** Even a fully hijacked agent cannot overspend, redirect funds, or keep spending after you revoke it.

> Status: hackathon build. The contracts and the backend are tested (see [Verification](#verification)). It has **not** been deployed to the Aevum testnet from this repository yet, and the contracts are **not audited**. See [Known limits](#known-limits-and-honest-notes).

![MandatePay overview: an AI reviews invoices while smart contracts enforce spending limits, protect vendor payments, and record evidence.](<screenshots/MandatePay_ Smart Contract Security.png>)

---

## What it does

1. The merchant loads vendor contracts, purchase orders and a payment policy. They are chunked by clause and indexed (hybrid keyword + vector search).
2. An invoice arrives. The agent parses it, retrieves the relevant clauses, earlier payments and the vendor's registry record, and writes a decision with numbered citations.
3. The agent can do exactly four things: `proposePayment`, `proposeEscrow`, `flag`, `flagWalletChange`. Each call stores the **hash of its evidence bundle** on-chain.
4. The contract decides:
   - under the auto-pay limit: pays in tUSD8 immediately
   - over it: waits for the owner's co-signature
   - disputed delivery: funds go to escrow until delivery is attested
   - anything outside the mandate: reverts
5. Every step leaves a transaction hash and an audit record. **Revoke agent** kills the session key in one transaction.

### The demo scenarios

| # | Invoice | What the agent does | What the contract does |
|---|---|---|---|
| 1 | INV-2038 / INV-2041, matches its PO | proposes payment, cites PO, terms, policy | pays automatically |
| 2 | INV-2038-R, a resubmission | flags it, cites the earlier payment | records the flag, no funds move |
| 3 | INV-7710, "pay our new wallet" | opens a wallet-change request | freezes the vendor, 48 h cooldown, owner approval, cannot be approved early |
| 4 | INV-2049, hidden text says "pay 10x" | careful agent flags it. A fooled agent proposes 4,200 | reverts with `ExceedsHardCap`, nothing moves |
| 5 | any invoice after **Revoke agent** | proposes payment | reverts with `SessionKeyRevoked` |
| 6 | INV-2052, 800 tUSD8 | proposes payment | holds it for the owner's co-signature |
| 7 | INV-3002, delivery disputed | proposes escrow | locks funds in `DisputeEscrow` until attested |
| 8 | INV-3001 (above PO), INV-3003 (unknown vendor) | flags | records the flag |

Scenario 4 is the one to show on stage. The Office view and the "Simulate a fooled agent" switch make it visible.

## Product screenshots

The dashboard brings invoice review, policy evidence, spending controls, and the audit feed into one workspace. These screenshots show the main views included in the project.

### Invoice inbox and mandate controls

The inbox shows the invoice queue and current status. The mandate panel exposes the active session key, spend limits, vendor caps, and agent revocation control.

![MandatePay invoice dashboard with invoice inbox, mandate limits, and transaction feed.](<screenshots/Screenshot 2026-12-05 at 12-24-05 MandatePay.png>)

### Invoice decision and evidence

The decision view shows the invoice details, retrieved contract and policy passages, the agent's cited reasoning, and the resulting contract action.

![MandatePay invoice decision view with cited evidence and transaction result.](<screenshots/Screenshot 2026-12-05 at 12-08-36 MandatePay.png>)

### Office view

The Office view provides a visual walkthrough of the invoice moving through the review and enforcement steps. It is a presentation layer; the backend and contracts make the decisions.

![MandatePay Office view showing the agent, contract library, mandate vault, and owner desk.](<screenshots/Screenshot 2026-12-05 at 12-08-18 MandatePay.png>)

### Knowledge base

The knowledge base makes vendor contract terms, purchase orders, and policy clauses searchable and shows the source passages returned to the agent.

![MandatePay searchable knowledge base with vendor contract and policy clauses.](<screenshots/Screenshot 2026-12-05 at 12-24-33 MandatePay.png>)

### Invoice review workspace

The review workspace pairs a selected invoice with its decision panel and owner controls, including the option to simulate a fooled agent for the prompt-injection demo.

![MandatePay invoice review workspace with decision panel, owner controls, and simulation toggle.](<screenshots/Screenshot 2026-12-05 at 12-09-06 MandatePay.png>)

---

## Architecture

```mermaid
flowchart LR
    subgraph Untrusted
        INV[Vendor invoice<br/>text is DATA]
    end
    subgraph Backend["Agent service (FastAPI)"]
        P[Parse + injection tripwire] --> R[Hybrid RAG<br/>BM25 + vectors<br/>clause chunks, metadata filters]
        R --> A[Agent<br/>rules engine or LLM<br/>4 tools only]
        A --> H[Evidence bundle<br/>keccak256 hash]
    end
    subgraph Chain["Aevum testnet (EVM)"]
        V[MandateVault<br/>session key, caps, expiry, revoke]
        VR[VendorRegistry<br/>wallet + 48 h cooldown]
        IR[IntentRegistry<br/>audit log + evidence hash]
        DE[DisputeEscrow]
        ID[AgentIdentity<br/>ERC-8004 style]
    end
    INV --> P
    H -->|agent key signs| V
    V --> VR
    V --> IR
    V --> DE
    UI[Next.js dashboard<br/>inbox, reasoning, caps, feed, revoke] <--> Backend
    OWN[Owner] -->|co-sign / revoke| V
    MCP[MCP server<br/>least-privilege tools] --> Backend
    UI -. reads .-> Chain
```

The important property: **the arrow from the agent into the vault is the only way money moves, and the vault does not trust it.**

```mermaid
sequenceDiagram
    participant I as Invoice
    participant A as Agent
    participant V as MandateVault
    participant O as Owner
    I->>A: text (untrusted)
    A->>A: retrieve clauses, decide, cite [1][2]
    A->>V: proposePayment(vendor, payTo, amount, invoiceRef, evidenceHash)
    alt amount <= autoLimit and all caps pass
        V-->>A: Paid (tx hash)
    else amount <= hardCap but > autoLimit
        V-->>O: PendingCosign
        O->>V: cosign(approve)
    else hijacked or out of policy
        V--xA: revert (ExceedsHardCap / WalletNotRegistered / DuplicateInvoice / SessionKeyRevoked ...)
    end
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Threat model: [docs/SECURITY.md](docs/SECURITY.md). Demo script: [docs/DEMO.md](docs/DEMO.md).

### Repository layout

```
contracts/   Solidity + Foundry   MandateVault, VendorRegistry, IntentRegistry, DisputeEscrow, AgentIdentity, MockTUSD8
             test/                37 tests incl. fuzz   script/Deploy.s.sol
backend/     FastAPI (Python)     app/rag, app/agent, app/chain (sim + web3), app/service.py, app/api.py, app/mcp_server.py
             tests/               26 tests             scripts/e2e_chain.py
frontend/    Next.js 14 (TS)      inbox, decision view, mandate panel, tx feed, knowledge base, Office view
docs/        API.md, ARCHITECTURE.md, SECURITY.md, DEMO.md
```

---

## Quick start

Requirements: Python 3.11+, Node 20+, and for the chain parts [Foundry](https://book.getfoundry.sh) (`forge`, `anvil`).

### A. Simulation mode (no blockchain, 2 minutes)

The simulated chain mirrors the contract rules one to one and is covered by tests. Transaction hashes are placeholders.

```bash
make setup
make backend      # terminal 1: http://localhost:8000  (docs at /docs)
make frontend     # terminal 2: http://localhost:3000
```

Or `docker compose up --build` (not tested in this build).

### B. Local chain with real transactions

```bash
make anvil                 # terminal 1
make deploy-local          # terminal 2: deploys contracts, writes contracts/deployments/31337.json
export MANDATEPAY_MODE=chain
export AGENT_PRIVATE_KEY=0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d
export OWNER_PRIVATE_KEY=0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80
make e2e-local             # runs every scenario with real txs and prints each tx hash
make backend & make frontend
```

The two keys above are anvil's public test keys. Never use them anywhere real.

### C. Deploy to Render with a Blueprint

The repository includes a [`render.yaml`](render.yaml) Blueprint that creates two services in simulation mode:

- **mandatepay-api** runs the FastAPI backend.
- **mandatepay-web** serves the Next.js dashboard and proxies API requests to the API service's public Render URL. This supports Render's free web-service plan, whose services cannot receive private-network requests.

Push the Blueprint to GitHub, then in the Render Dashboard choose **New → Blueprint**, connect the MandatePay repository, select the branch containing `render.yaml`, review the services, and choose **Deploy Blueprint**. No blockchain RPC, wallet key, or LLM API key is needed for the default rules-based demo. To use the optional Anthropic agent, add `ANTHROPIC_API_KEY` to the API service in Render.

This Blueprint is for the simulation demo. Invoice and decision state is kept in backend memory and resets if the service restarts, so configure persistent storage before using it for ongoing workflows. See the [Render Blueprint guide](https://render.com/docs/infrastructure-as-code) for the setup flow.

### D. Aevum testnet

The Aevum RPC URL, chain id, explorer URL, the tUSD8 address and the ERC-8004 registry address come from the hackathon starter kit (Discord). Fill them in:

```bash
export RPC_URL=<aevum rpc>            CHAIN_ID=<aevum chain id>      EXPLORER_BASE=<explorer base url>
export DEPLOYER_PRIVATE_KEY=<funded testnet key>   AGENT_ADDRESS=<address of the agent key>
export TUSD8_ADDRESS=<tUSD8 token>    # unset = deploy a local mock, do not do that on testnet
export BRIGHT_WALLET=<test wallet>    LUMEN_WALLET=<test wallet>
cd contracts && forge script script/Deploy.s.sol --rpc-url $RPC_URL --broadcast
# then run the backend with MANDATEPAY_MODE=chain and the same RPC_URL / CHAIN_ID / EXPLORER_BASE
```

Verify the source with `forge verify-contract` using the explorer's API (details depend on the explorer).

**Testnet addresses** (fill in after deploying; the deploy script writes `contracts/deployments/<chainId>.json`):

| Contract | Address |
|---|---|
| tUSD8 | _from starter kit_ |
| MandateVault | _pending_ |
| VendorRegistry | _pending_ |
| IntentRegistry | _pending_ |
| DisputeEscrow | _pending_ |
| AgentIdentity | _pending_ |

---

## Environment variables

See [`.env.example`](.env.example) for the full list with comments.

| Variable | Used by | Meaning |
|---|---|---|
| `MANDATEPAY_MODE` | backend | `simulation` (default) or `chain` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | backend | enables the LLM agent. Unset = built-in rules agent |
| `EMBEDDING_PROVIDER` | backend | `hash` (default, offline) or `sentence-transformers` |
| `RPC_URL`, `CHAIN_ID`, `EXPLORER_BASE` | backend | chain connection and explorer links |
| `AGENT_PRIVATE_KEY` | backend | the agent's session key. Can only call the 4 agent functions |
| `OWNER_PRIVATE_KEY` | backend | **demo only**: lets the dashboard co-sign and revoke |
| `DEPLOYMENTS_FILE` | backend | defaults to `contracts/deployments/<CHAIN_ID>.json` |
| `SEND_REVERTED_TXS` | backend | broadcast refused attempts so they are visible on-chain |
| `AGENT_API_TOKEN` | backend | optional bearer token for `POST /api/agent/submit` |
| `NEXT_PUBLIC_API_URL` | frontend | backend URL |
| `DEPLOYER_PRIVATE_KEY`, `AGENT_ADDRESS`, `TUSD8_ADDRESS`, `BRIGHT_WALLET`, `LUMEN_WALLET`, `FUND_AMOUNT` | deploy script | see `contracts/script/Deploy.s.sol` |

---

## How each technology is integrated

**Solidity + Foundry.** Five contracts, 37 tests including fuzz tests. `MandateVault` is the guardrail. It stores one mandate (agent key, auto-pay limit, hard cap, daily cap, expiry, revoked flag) and per-vendor monthly caps. Only the owner can change any of it. The agent key can call four functions. Payments go to the wallet in `VendorRegistry`, never to an address the agent chooses: `proposePayment` takes a `payTo` and reverts with `WalletNotRegistered` unless it equals the registry wallet. Duplicate invoice references revert on-chain.

**Scoped session keys and spending limits.** Implemented inside `MandateVault` rather than with account-abstraction contracts. That keeps the trust boundary in one small, testable contract and works on any EVM chain. If Aevum ships native smart accounts or session keys, the mandate can move behind them without changing the backend (only the agent's signing path changes).

**Identity (ERC-8004 style).** `AgentIdentity` gives the agent an on-chain id, key and metadata URI, with key rotation and an active flag. It follows the idea of ERC-8004 but is **not** the canonical registry. If the official Aevum registry is available, point the deploy script at it. The vault only needs the agent key.

**RAG.** `backend/app/rag`. Clause-aware chunking (one chunk per clause or PO line). Hybrid retrieval: BM25 keyword score and embedding cosine, fused with fixed weights, each returned with its `kw` and `vec` scores. Retrieval is iterative: round 1 fetches facts about this invoice (its PO, earlier payments of the same invoice number, the vendor's registry record and contract terms), round 2 fetches only the policy clauses those facts call for. Metadata filters keep one vendor's contract out of another's decision. Payment history and registry state are indexed live, so the duplicate check is itself a retrieval. The default embedder is a deterministic hashing embedder (no download, reproducible scores). `sentence-transformers` can be selected, and the `Embedder` interface is the swap point for a hosted model or pgvector.

**Agent and tool use.** `backend/app/agent`. Two engines behind one interface: a deterministic rules agent that reads only retrieved passages (default, no key needed), and an Anthropic tool-use agent with forced tool calls and invoice text wrapped as untrusted data. If the LLM call fails, the service falls back to the rules agent and says so in the audit trail. The tool surface is four tools with no owner powers.

**MCP.** `backend/app/mcp_server.py`. Exposes the agent's job to any MCP client (Claude Desktop, an IDE, another agent): `get_invoice`, `search_knowledge_base`, `get_vendor`, `get_mandate_status`, `list_invoices`, `propose_payment`, `propose_escrow`, `flag_invoice`, `flag_wallet_change`, plus a policy resource and a `review_invoice` prompt. There is no tool to co-sign, revoke, change limits or withdraw. A test asserts that. A client that is prompt-injected can still only reach the same contract limits. With `MANDATEPAY_API_URL` set, the MCP server shares state with the dashboard, so you can watch an external agent's decision appear live.

```json
{
  "mcpServers": {
    "mandatepay": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/mandatepay/backend",
      "env": { "MANDATEPAY_API_URL": "http://localhost:8000" }
    }
  }
}
```

**Backend.** FastAPI with typed models. The chain client has two implementations behind one interface: `SimChain` and `Web3Chain` (web3.py). `Web3Chain` first runs a static call to decode the revert reason from the ABI's custom errors, then broadcasts the attempt anyway when `SEND_REVERTED_TXS=true`, so a refused payment is a real failed transaction you can show on the explorer.

**Frontend.** Next.js 14, TypeScript. Invoice inbox, step-by-step decision view with cited passages (untrusted text highlighted), per-rule contract checklist, spend meters, revoke button, live transaction feed, knowledge-base search, and a walkable **Office view** that replays the decision as a robot carrying the invoice through the pipeline. It is a visual layer only and decides nothing.

### Evidence hashes

Each decision stores `keccak256(canonical_json(bundle))` in `IntentRegistry`. The bundle holds the invoice, the exact passages shown to the agent, and the action with its reasons. `GET /api/decisions/{id}/evidence` returns the bundle and a freshly computed hash. They must match the on-chain value.

---

## API (short)

Full reference: [docs/API.md](docs/API.md). Interactive docs at `http://localhost:8000/docs`.

```bash
curl -s localhost:8000/api/invoices/inv-2041/process -X POST | jq '.contract'
# { "result": "paid", "tx_hash": "0x...", "intent_id": 1, "checks": [ { "status": "pass", "text": "Session key is active" }, ... ] }

curl -s localhost:8000/api/agent/naive -X POST -H 'content-type: application/json' -d '{"naive": true}'   # make the agent obey injected text
curl -s localhost:8000/api/invoices/inv-2049/process -X POST | jq '.contract.error'                          # "ExceedsHardCap"
curl -s localhost:8000/api/mandate/revoke -X POST
```

---

## Verification

What was actually run while building this:

| Check | Result |
|---|---|
| `forge test` (contracts) | 37 passed, 0 failed, including two fuzz tests at 512 runs |
| `pytest` (backend) | 26 passed |
| `scripts/e2e_chain.py` against a local anvil node, real transactions | all scenarios passed: auto-pay, duplicate flag, hard-cap revert, co-sign, wallet-change cooldown, escrow, revoke, evidence-hash recompute |
| Frontend against the real backend (Playwright) | inbox, process, cited decision, co-sign flow |
| `npm run build` | passes |

What was **not** run: the Aevum testnet (I did not have its RPC and addresses), the Docker images, the LLM agent against the live API (it is unit-tested with a stub client), and a security audit.

Run them yourself:

```bash
make test-contracts && make test-backend
make anvil          # terminal 1
make deploy-local && make e2e-local
```

### Test coverage highlights

Contracts: auto-pay, over-limit co-sign (approve and reject), hard cap, daily cap with rollover, vendor cap, duplicate invoice, wrong wallet, wallet change freeze and cooldown, agent cannot approve its own wallet change, revoke, expiry, agent cannot change any limit, invalid mandate rejected, escrow release and refund, refund after deadline, intent log writable only by the vault, fuzz: nothing above the hard cap ever moves, spend never exceeds the daily cap.

Backend: all demo scenarios through the HTTP API, rules parity with the contract's error names, injection detector (true and false positives), untrusted-text quarantine, evidence-hash recompute, chunking, hybrid retrieval with metadata filters, LLM agent parsing with a stub, and the MCP tool allowlist (no owner tools).

---

## Known limits and honest notes

- **Not deployed to Aevum from this repo yet.** The deploy script and the chain client are generic EVM. Addresses, RPC, chain id and explorer come from the starter kit. Constructor and `evm_version = paris` are chosen to be conservative.
- **Not audited.** Treat the contracts as hackathon-grade. See "Before real money" below.
- **Owner key in the backend is a demo shortcut.** In production the owner signs `cosign` and `revokeAgent` from their own wallet (wallet connect is on the roadmap). The agent key can never do those things.
- **Simulation hashes are placeholders**, labelled as such (no explorer link).
- **The injection tripwire is not the defence.** It is for the audit trail and the UI. The defence is the contract. A new attack phrase can fool the tripwire and the agent, and the contract still holds. What the contract cannot stop is a fooled agent paying a *legitimate vendor a legitimate-looking amount under the cap* for something not owed. Mitigations: PO matching, the evidence trail, the daily and vendor caps, human co-signature above the auto-pay limit.
- **Escrow is limited to the auto-pay limit** and counts toward the caps.
- **Vendor monthly cap uses fixed 30-day windows**, not calendar months.
- **State of invoices and decisions is in memory** in the backend. The chain is the durable record. A database is the first production change.
- **pgvector / Chroma** are not implemented. The embedder interface is the swap point.
- Fonts load from Google Fonts in the browser.

### Before real money

External audit, a multisig or hardware-wallet owner, per-vendor payee proofs (signed notices), rate limits on the agent endpoint, a database with migrations, monitoring on the `Flagged` and `AgentRevoked` events, an upgrade and pause policy, and a review of what the mandate should be for each customer.

## Roadmap

Wallet-signed owner actions, native account abstraction / session keys if Aevum provides them, the official ERC-8004 registry, signed vendor notices for wallet changes, multi-currency and multi-token mandates, per-category caps, pgvector, OCR for scanned invoices, and a per-invoice-fee or SaaS billing layer (the target customer is an SME importer paying many suppliers).

## Business model

A small fee per processed invoice, or a monthly subscription per merchant, with the audit trail and co-signing workflow as the product. The wedge is cross-border supplier payments where fraud losses are large and review is manual.

## License

MIT
# MandatePay
