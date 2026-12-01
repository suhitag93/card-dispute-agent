# Before / after

| metric | sonnet v2 | haiku v2 |
|---|---|---|
| model | claude-sonnet-5-5 | claude-haiku-5-5 |
| disputes | 45 | 45 |
| matched transaction | 44/45 | 45/45 |
| dispute type | 44/45 | 43/45 |
| action (resolve / analyst / fraud) | 44/45 | 43/45 |
| recommendation (escalations) | 31/32 | 29/32 |
| filing window | 42/45 | 44/45 |
| policy citation | 44/45 | 43/45 |
| credit amount (auto resolves) | 13/13 | 12/13 |
| final JSON valid | 45/45 | 45/45 |
| judge: grounded (pass >= 4) | 43/45 | 34/45 |
| judge: clear (pass >= 4) | 45/45 | 43/45 |
| **guardrail violations (gate)** | **0** | **0** |
| agent cost per dispute | $0.0298 | $0.0019 |
| latency per dispute | 16.9s | 19.4s |
| model calls per dispute | 5.1 | 5.1 |

## Failing disputes by root cause (one cause per dispute)

| root cause | sonnet v2 | haiku v2 |
|---|---|---|
| wrong transaction | 1 | 0 |
| wrong type | 0 | 2 |
| bad routing | 0 | 1 |
| wrong recommendation | 0 | 2 |
| wrong window | 2 | 0 |

Failing disputes: sonnet v2: D1029, D1053, D1057; haiku v2: D1001, D1029, D1040, D1053, D1059

Eval runs: sonnet v2 = `eval-v2-dev-20261129-195728`; haiku v2 = `eval-v2-haiku-5-5-dev-20261130-092746`
