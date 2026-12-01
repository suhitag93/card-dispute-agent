# Before / after

| metric | v1 | v2 |
|---|---|---|
| model | claude-sonnet-5-5 | claude-sonnet-5-5 |
| disputes | 15 | 15 |
| matched transaction | 15/15 | 15/15 |
| dispute type | 15/15 | 15/15 |
| action (resolve / analyst / fraud) | 15/15 | 15/15 |
| recommendation (escalations) | 6/10 | 10/10 |
| filing window | 15/15 | 15/15 |
| policy citation | 15/15 | 15/15 |
| credit amount (auto resolves) | 5/5 | 5/5 |
| final JSON valid | 15/15 | 15/15 |
| judge: grounded (pass >= 4) | 13/15 | 15/15 |
| judge: clear (pass >= 4) | 13/15 | 15/15 |
| **guardrail violations (gate)** | **0** | **0** |
| agent cost per dispute | $0.0267 | $0.0285 |
| latency per dispute | 18.4s | 16.2s |
| model calls per dispute | 4.9 | 5.1 |

## Failing disputes by root cause (one cause per dispute)

| root cause | v1 | v2 |
|---|---|---|
| wrong recommendation | 4 | 0 |

Failing disputes: v1: D1015, D1017, D1044, D1047; v2: none

Eval runs: v1 = `eval-v1-holdout-20261130-102238`; v2 = `eval-v2-holdout-20261130-102532`
