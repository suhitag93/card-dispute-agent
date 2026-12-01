| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [step7_app.py:69,77-79](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:69) | Model-produced values such as the escalation recommendation and final output fields are interpolated into `st.write`, which renders Markdown. The spec requires untrusted summaries and rationales to be displayed as plain text; the same caution applies to other model-produced fields. | Render those values with `plain()` or as JSON, and keep formatting separate from the untrusted text. |
| 2 | medium | [step7_app.py:208-211](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:208) | The scorecard omits “model calls per dispute,” which `step6_compare` includes. That makes the app’s scorecard incomplete relative to the Step 6 comparison. | Add the `steps` metric to the table, with the same label and missing-value formatting as Step 6. |
| 3 | medium | [demo/data.py:196-211](/Users/suhitagoswami/Card%20Dispute%20agent/demo/data.py:196) · [sql/05_app.sql:14-22](/Users/suhitagoswami/Card%20Dispute%20agent/sql/05_app.sql:14) | Double-review prevention is a check followed by an insert, with no database uniqueness constraint. Two concurrent submissions can both pass the check and create reviews for the same run. | Enforce uniqueness on `ANALYST_REVIEWS.RUN_ID` and handle a duplicate insert as “already reviewed.” |
| 4 | medium | [step7_app.py:122-143](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:122) | The live-run click has no in-progress/idempotency guard. If a Streamlit session reruns or is interrupted while the paid call is underway, another click can start a second run before `last_run` is saved. | Set a per-session in-progress token before calling the agent; clear it after completion or failure, and prevent another live call while it is set. |
| 5 | medium | [data/golden_labels.csv:30](/Users/suhitagoswami/Card%20Dispute%20agent/data/golden_labels.csv:30) | D1029’s message says the cardholder does not recognize the charge, but its golden label is `ambiguous` / `other` / `request_info`. That conflicts with POL-01.4’s unauthorized-use rule and is documented in the prior Step 6 review. | Reconcile the synthetic message and label with the policy, then rescore affected evals. |
| 6 | low | [step7_app.py:202-205,210-211](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:202) | Cost and latency are formatted as floats without handling `None`, while `step6_compare` explicitly renders missing operational metrics as `n/a`. An eval run with missing ops data can break the scorecard view. | Use the same `n/a` formatting as `step6_compare` for these metrics. |

**Looks good**

- Live runs check the dispute against the dev split; replay uses stored dev eval runs.
- Queue and Review derive their runs through `APP_RUNS`; the scorecard reads eval runs separately.
- Customer messages, live step inputs/results, summaries, rationales, and review notes are masked before display or storage; the main free-text fields use `plain()` or JSON.
- Review validation rejects unknown decisions/recommendations, same-value overrides, and overrides without a note.
- App SQL calls use bound parameters. The reset script interpolates only fixed table names.
- The review SQL filters pending cases to the latest app run per dispute.
## Architect triage (Claude)

| # | Decision | What was done |
|---|---|---|
| 1 | **fix** | Model-produced fields (recommendation, type, matched transaction, window, citations, source) now go in a table as data (`st.dataframe`), never into markdown. The Review header uses a table too. Free text was already plain. |
| 2 | **fix** | Scorecard table now includes "model calls per dispute", as in step6_compare. |
| 3 | **fix (different method)** | Snowflake accepts UNIQUE but doesn't enforce it, so a constraint would not help. The review insert is now one statement, `INSERT ... SELECT ... WHERE NOT EXISTS`, and a 0-row insert reports "already reviewed". Checked: a second review of D1033 is refused. |
| 4 | **fix (bigger than reported)** | Testing showed the real risk: Streamlit stops the page script on any click (fast reruns start a new script in parallel), so a click mid-run abandoned a paid run halfway. Catching the stop exception did not help, because the new script never saw the old one's result. Live and replay runs now run in a background thread (`demo/jobs.py`) that the page can't stop. The page polls the job each second (`st.fragment(run_every=1)`), and the Run button is disabled while a job runs, so one session can't start two paid runs. Verified in the app: a click mid-replay no longer loses the run, and a live run (D1012) completed through the thread. Tests: tests/test_jobs.py. |
| 5 | **reject** | D1029 is out of Step 7's scope and was already triaged in Step 6 (reviews/step6_codex.md #2): "don't recognize" isn't a POL-01.4 "did not make or allow" claim. The labels stay frozen after the holdout run. |
| 6 | **fix** | Cost, latency and model calls show "n/a" when missing, like step6_compare. |
