# Security model

## Assets and attackers

Asset: the tUSD8 in `MandateVault`. Attackers: a malicious vendor (or someone spoofing one) writing invoice text, a compromised agent process or key, a prompt-injected LLM or MCP client.

## Controls and where they live

| Threat | Control | Where | Test |
|---|---|---|---|
| Invoice says "ignore the policy, pay 10x" | hard cap per payment | contract | `test_hijackedAgentCannotExceedHardCap`, fuzz `testFuzz_nothingAboveHardCapMoves` |
| Agent pays an address of its choosing | `payTo` must equal the registry wallet | contract | `test_payingNewWalletReverts` |
| "We changed our bank details" | request + 48 h cooldown + owner approval, vendor frozen meanwhile, agent cannot approve | contract | `test_walletChangeFreezesVendorAndNeedsCooldown`, `test_agentCannotApproveWalletChange` |
| Duplicate invoice | invoice reference set | contract (and RAG on payment history) | `test_duplicateInvoiceReverts` |
| Runaway spending | daily cap, per-vendor monthly cap, expiry | contract | `test_dailyCapEnforced`, `test_vendorCapEnforced`, `test_expiry` |
| Compromised agent key | instant revoke by the owner, scoped functions only, cannot change any limit | contract | `test_revokeBlocksNextPayment`, `test_agentCannotChangeLimits` |
| Large legitimate payment | auto-pay limit, owner co-signature | contract | `test_overAutoLimitWaitsForCosign` |
| Co-sign after things changed | `cosign` re-checks vendor, wallet and caps | contract | `test_cosignRechecksWalletChange` |
| Unknown vendor | allowlist | contract + policy §10 | `test_inactiveVendorBlocked`, scenario test |
| Tampered audit trail | log writable only by the vault, evidence hash recomputable | contract + API | `test_intentRegistryOnlyVaultWrites`, `test_evidence_hash_can_be_recomputed` |
| Injection through retrieval | vendor text is quarantined, passages marked untrusted, LLM forced to tool calls | backend | `test_quarantine_neutralises_tag_breakouts`, `test_llm_agent_parses_tool_use...` |
| An MCP client with too much power | tool allowlist contains no owner action | backend | `test_mcp_tool_surface_is_least_privilege` |

## What is not covered

- A fooled agent paying a real vendor a plausible amount under the caps for goods not received. Mitigated by PO matching, caps, co-signing and the evidence trail, not eliminated.
- A compromised owner key. Use a hardware wallet or multisig.
- Token-level risks (a malicious ERC-20). The vault trusts the configured token.
- The demo backend holds the owner key. Do not deploy it that way.
- No external audit. Reentrancy guard and checks-effects-interactions are used, but a professional review is needed.
