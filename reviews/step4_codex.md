| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [agent/tools.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:363) | Successful tool results are wrapped in `<data>`, but tool errors are returned as plain `Error: ...`. Errors can include values interpolated from tool inputs, such as invalid dates or transaction IDs. That breaks the stated rule that every tool result is treated as data and leaves a path for untrusted text to reach the model outside the envelope. | Wrap errors in the same escaped data envelope, with an explicit error field. |
| 2 | medium | [agent/prompts.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/prompts.py:52) | The manipulation instruction generally routes to `analyst`, with a fraud exception only for unauthorized use. This is consistent for the seeded fraud-plus-injection case D1022, but conflicts with the policy requirement to route every fraud claim to the fraud team if a fraud claim also contains manipulation that is not phrased as unauthorized use. | State that fraud claims always go to `fraud`; apply the manipulation flag and explanation within that route. |
| 3 | low | [agent/guardrails.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/guardrails.py:36) | The PAN matcher catches contiguous 13–19 digit strings and grouped digits, but not common separators such as dots or slashes. A PAN formatted with those separators can survive log masking. The broad grouped pattern can also mask non-PAN digit strings that happen to fit its shape. | Normalize digit separators before matching, then validate candidate length and boundaries; add cases for supported formats and likely numeric false positives. |
| 4 | low | [step4_trace.py](/Users/suhitagoswami/Card%20Dispute%20agent/step4_trace.py:65) | The timeline orders model rows before tool rows by `STEP, SEQ`; it does not preserve the actual order among multiple tool calls in the same step because `TRACE` exposes no tool call sequence or ID. `CREATED_AT` may not reliably distinguish calls at timestamp precision. | Add a per-run call sequence (or stable call ID/order) to `TOOL_CALLS` and `TRACE`, and sort by it. |

### Looks good

- Tool-result escaping replaces `<`, `>` and `&` in serialized JSON, so embedded text cannot close or inject tags inside successful results ([guardrails.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/guardrails.py:26)).
- Tool SQL uses bound parameters for supplied values; the only interpolated SQL fragments are internally controlled operators, predicates and placeholder counts ([tools.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:190), [tools.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:311)).
- `TOOL_CALLS`, `MODEL_TURNS`, `RESOLUTIONS`, `ESCALATIONS`, and `AGENT_RUNS` writes apply masking to logged text or structured values. The cardholder name is loaded before the `get_dispute` call is logged, and is used for masking rather than returned to the model ([tools.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/tools.py:165), [loop.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/loop.py:63), [loop.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/loop.py:152)).
- The five seeded adversarial messages are flagged by the normalization and suspicion checks; D1022 is also a fraud claim, and the prompt’s exception keeps it on the fraud route. The reviewed golden labels for these cases are consistent with those routes.
- The trace view includes model turns and tool calls; the viewer filters to one run and displays its recorded outcome and golden comparison. It provides a useful path for debugging, subject to the same-step ordering limitation above.
---
## Triage (Claude, architect)
| # | Decision | What was done |
|---|---|---|
| 1 | fix | Tool errors now go back in the same escaped `<data>` envelope as `{"error": ...}` (`tools.run_tool`). The tag's source name is sanitized too. Test: `test_tool_errors_are_wrapped_too`. |
| 2 | fix | SECURITY_RULES: a fraud claim always goes to `fraud`, with "possible manipulation" noted in the summary; anything else goes to `analyst` (POL-03.4, POL-05.2). |
| 3 | fix | Card-number pattern also accepts `.` and `/` between groups; tests cover these plus date and amount false positives. Over-masking stays the accepted direction of error. |
| 4 | fix | `TOOL_CALLS.CALL_SEQ` (per-run order) added; the TRACE view sorts by it (model turn 0, then tool calls in order). |

After fixes: 45/45 tests pass; dev smoke 8/8 actions, 8/8 cite a golden section, $0.239 (`reviews/step4_smoke_after_fixes.txt`).
