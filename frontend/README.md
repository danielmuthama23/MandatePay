# MandatePay frontend

Next.js 14 (App Router, TypeScript, plain CSS). It only talks to the backend through the HTTP API in `../docs/API.md`.

## Run

```bash
cp .env.example .env.local        # NEXT_PUBLIC_API_URL, default http://localhost:8000
npm install
npm run dev                       # http://localhost:3000
```

No backend yet? Start the dependency-free mock API in a second terminal. It implements every endpoint with canned data for the five demo scenarios plus an over-limit invoice:

```bash
npm run mock                      # http://localhost:8000
```

Production build: `npm run build && npm start`. The build needs no network access (fonts load in the browser, with system fonts as the fallback).

## What is on the page

| Area | What it does |
|---|---|
| Mode banner | Simulation or on-chain mode, agent engine, contract addresses with copy buttons |
| Invoice inbox | Lists invoices with status pills. "Try your own invoice" adds one, including a one-click prompt-injection text |
| Decision tab | Plays the agent's steps one by one: parsed fields, retrieved passages with kw/vec scores (untrusted ones in red), reasons with citations, the tool call, evidence hash, the contract's checks and revert error, tx link |
| Office view tab | A walkable top-down office that replays the same steps. Visual layer only. Click the floor or use arrow keys / WASD |
| Mandate panel | Spend meters, key status, Revoke agent, Reset demo, and a "fooled agent" switch for the injection demo |
| Live feed | Polls `/api/feed` every 3 seconds, with explorer links |
| Knowledge base | `/knowledge` lists indexed clauses and runs the hybrid search |

If the backend is down the page says so and shows the command to start it.

## Roadmap, not built

Wallet connect with viem so the owner can co-sign and revoke from their own wallet instead of through the backend.
