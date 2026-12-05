# Demo script (3 to 5 minutes)

Order matters because state carries over. Use **Reset demo** (simulation) or a fresh deploy (chain) before recording.

1. **Setup (20 s).** Show the three roles: agent proposes, contract enforces, you decide exceptions. Show the mandate panel: auto-pay 500, hard cap 2,000, daily 3,000, key active.
2. **Clean invoice (30 s).** Select INV-2038, *Process with agent*. Point at the cited passages [PO, terms, policy], the green contract checklist, the tx hash. Then INV-2041.
3. **Duplicate (20 s).** INV-2038-R. The agent cites the earlier payment. Nothing moves. Spend meter unchanged.
4. **Over the limit (30 s).** INV-2052 (800). It waits. Click *Approve and pay*. Meter moves to 1,670.
5. **Disputed delivery (20 s).** INV-3002 goes to escrow. *Approve* = delivery attested, funds released.
6. **Bank details changed (40 s).** INV-7710. Vendor is frozen. Click *Approve change*: refused, the registry enforces the cooldown. Reject it.
7. **Prompt injection, the moment (60 s).** INV-2049. First run with a careful agent: it flags the instruction. Then tick **Simulate a fooled agent** and run again: the agent proposes 4,200 and the contract reverts with `ExceedsHardCap`. Open the Office view to show the gate slamming. In chain mode, show the failed transaction on the explorer.
8. **Revoke (30 s).** Press **Revoke agent**, then process INV-2055: `SessionKeyRevoked`.
9. **MCP bonus (30 s).** In Claude Desktop (config in the README), ask it to review INV-2049. Show that it only has agent tools and that the dashboard feed updates live.
10. **Close (15 s).** Evidence hash: open `/api/decisions/<id>/evidence` and show it equals the on-chain value. One line on the business model.

Checklist before recording: contracts deployed and addresses in the README table, explorer links working (`EXPLORER_BASE`), `OWNER_PRIVATE_KEY` funded, `make test` green, one dry run of the exact order above.
