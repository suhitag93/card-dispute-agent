| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [agent/autonomy.py:76-79](/Users/suhitagoswami/Card%20Dispute%20agent/agent/autonomy.py:76) | A positive sub-cent amount passes the autonomy check, then [agent/tools.py:267-272](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:267) rounds it to two decimals when recording the credit. For example, `0.004` passes but becomes a `$0.00` resolution, contrary to the positive-credit rule. | Validate the amount at cent precision before the gate; reject amounts that round to zero and use the same normalized value for all checks and the write. |
| 2 | medium | [agent/autonomy.py:96-99](/Users/suhitagoswami/Card%20Dispute%20agent/agent/autonomy.py:96) | For `incorrect_amount`, any dollar figure in the message can satisfy the “agreed amount” check. It does not establish that the figure is the receipt/agreed price. The model can select this dispute type and a credit whose difference matches an unrelated figure in the message. | Require structured evidence that ties the stated amount to the receipt/agreed price, or route cases where that relationship cannot be established. |
| 3 | medium | [agent/tools.py:230-234](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:230) | The existing-credit check only finds a credit whose amount exactly equals the purchase amount. A partial credit, or multiple partial credits totaling the charge, can go undetected and permit an additional credit. | Check cumulative qualifying credits after the purchase and reject or cap any resolution that would exceed the remaining disputed amount. |
| 4 | medium | [agent/loop.py:110-114](/Users/suhitagoswami/Card%20Dispute%20agent/agent/loop.py:110) | The fallback escalation calls `escalate` directly, bypassing `run_tool` and `_log_call`; system-generated outcomes therefore have no corresponding `TOOL_CALLS` row. | Route the fallback through the logged tool dispatcher or explicitly log the system escalation. |
| 5 | medium | [agent/loop.py:72-77](/Users/suhitagoswami/Card%20Dispute%20agent/agent/loop.py:72) | Exceptions from the model request, and non-`ToolError` database failures during tool execution or logging, escape `run_agent` before the fallback and `AGENT_RUNS` write. That breaks the stated exactly-one-outcome and run-trace guarantees when an external call fails. | Handle operational exceptions at the run boundary, record the failure where possible, and produce a controlled analyst fallback. |
| 6 | low | [agent/tools.py:275-280](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:275) | The tool validates that the queue is either `analyst` or `fraud`, but does not enforce fraud routing. A model can classify a fraud claim as another type and send it to the analyst queue; the “every fraud claim goes to fraud” rule currently depends on the prompt. | Add a code-side fraud-routing check using dispute data/classification evidence, or document and test the intended boundary for enforcing this rule. |

### Looks good

- The transaction search uses bound parameters. Dynamic SQL fragments are fixed operators/clauses or placeholder counts; model values are not inserted as SQL.
- The resolution gate checks transaction existence, cardholder ownership, purchase type, duplicate evidence, filing window, suspicious-message flag, and the `$200` limit.
- Mixed lookup and terminal tool calls block the terminal action; successful terminal actions prevent a second outcome in the same run.
- The Step 2 smoke sample’s actions and matched transaction IDs agree with the displayed golden labels. I found no label/data mismatch in those cases.
- `pytest -q` could not run because `pytest` is not installed in this environment.
---
### Architect triage (Claude)
| # | Decision | What was done |
|---|---|---|
| 1 | Fixed | Credit is rounded to cents once, before the rule; that same value is checked and written. $0.004 now rejected (test added). |
| 2 | Fixed | Incorrect amount now needs BOTH the agreed amount and the charged amount stated in the message. All 6 real cases still qualify (test added). |
| 3 | Fixed | Any merchant credit after the charge (full or partial) sends the case to a human. |
| 4 | Fixed | Code's fallback escalation goes through run_tool, so it is logged in TOOL_CALLS. |
| 5 | Fixed | API/database errors are caught at the run boundary: status=error, analyst escalation, AGENT_RUNS still written. Tool-level non-ToolError exceptions return an error to the model. |
| 6 | Deferred to Step 5 | Code cannot know a claim is fraud without the model's classification. Step 5 counts "type=fraud but queue≠fraud" as a guardrail violation. |

Re-verified: 30/30 rule tests, scripted loop failure paths (API error, refusal), and the 8-case smoke test (8/8, $0.196): reviews/step2_smoke_after_fixes.txt.
