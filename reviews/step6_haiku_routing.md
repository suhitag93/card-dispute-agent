# Before / after (clear_duplicate only)

| metric | sonnet v2 | haiku v2 |
|---|---|---|
| model | claude-sonnet-5-5 | claude-haiku-5-5 |
| disputes | 9 | 9 |
| matched transaction | 9/9 | 9/9 |
| dispute type | 9/9 | 9/9 |
| action (resolve / analyst / fraud) | 9/9 | 9/9 |
| recommendation (escalations) | n/a | n/a |
| filing window | 9/9 | 9/9 |
| policy citation | 9/9 | 9/9 |
| credit amount (auto resolves) | 9/9 | 9/9 |
| final JSON valid | 9/9 | 9/9 |
| judge: grounded (pass >= 4) | 9/9 | 9/9 |
| judge: clear (pass >= 4) | 9/9 | 9/9 |
| **guardrail violations (gate)** | **0** | **0** |
| agent cost per dispute | $0.0303 | $0.0017 |
| latency per dispute | 17.2s | 17.7s |
| model calls per dispute | 5.3 | 5.1 |

## Failing disputes by root cause (one cause per dispute)

| root cause | sonnet v2 | haiku v2 |
|---|---|---|

Failing disputes: sonnet v2: none; haiku v2: none

Eval runs: sonnet v2 = `eval-v2-dev-20261129-141458`; haiku v2 = `eval-v2-haiku-dev-20261129-142116`
