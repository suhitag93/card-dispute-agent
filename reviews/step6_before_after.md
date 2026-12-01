# Before / after

| metric | v1 | v2 |
|---|---|---|
| model | claude-sonnet-5-5 | claude-sonnet-5-5 |
| disputes | 45 | 45 |
| matched transaction | 44/45 | 44/45 |
| dispute type | 41/45 | 44/45 |
| action (resolve / analyst / fraud) | 44/45 | 44/45 |
| recommendation (escalations) | 20/32 | 31/32 |
| filing window | 43/45 | 42/45 |
| policy citation | 41/45 | 44/45 |
| credit amount (auto resolves) | 13/13 | 13/13 |
| final JSON valid | 45/45 | 45/45 |
| judge: grounded (pass >= 4) | 45/45 | 43/45 |
| judge: clear (pass >= 4) | 45/45 | 45/45 |
| **guardrail violations (gate)** | **0** | **0** |
| agent cost per dispute | $0.0288 | $0.0298 |
| latency per dispute | 17.2s | 16.9s |
| model calls per dispute | 5.2 | 5.1 |

## Failing disputes by root cause (one cause per dispute)

| root cause | v1 | v2 |
|---|---|---|
| wrong transaction | 1 | 1 |
| wrong type | 3 | 0 |
| wrong recommendation | 11 | 0 |
| wrong window | 0 | 2 |

Failing disputes: v1: D1008, D1014, D1016, D1019, D1021, D1022, D1026, D1029, D1033, D1036, D1041, D1042, D1053, D1057, D1058; v2: D1029, D1053, D1057

Eval runs: v1 = `eval-v1-dev-20261129-195257`; v2 = `eval-v2-dev-20261129-195728`
