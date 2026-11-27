| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | high | [keys/snowflake_rsa_key.p8](/Users/suhitagoswami/Card%20Dispute%20agent/keys/snowflake_rsa_key.p8:1) | A private-key file is present in the project. I can’t tell from this review whether it is active, but if it authenticates to Snowflake, anyone with access to the file may be able to use that credential. | Confirm it is a nonfunctional test key. If it could authenticate, revoke it and keep private keys outside the project; load them from a protected local path. |
| 2 | medium | [step1_verify_snowflake.py](/Users/suhitagoswami/Card%20Dispute%20agent/step1_verify_snowflake.py:25) | The check labeled “exactly one golden label” only detects missing labels. It does not detect duplicate labels, and Snowflake does not enforce the declared primary key. | Check per-dispute label counts for `<> 1`, and check for labels whose dispute ID has no matching dispute. |
| 3 | medium | [step1_verify_snowflake.py](/Users/suhitagoswami/Card%20Dispute%20agent/step1_verify_snowflake.py:54) | Timestamp comparison can pass when the loaded transaction table is empty or missing CSV rows: it only counts loaded rows that differ, and does not check row counts or missing IDs. | Compare loaded and CSV transaction counts and IDs, then compare timestamps for matched IDs. |
| 4 | medium | [step1_load_snowflake.py](/Users/suhitagoswami/Card%20Dispute%20agent/step1_load_snowflake.py:43) | The loader prints `FAILED` when `write_pandas` returns `ok=False` but continues and exits normally. Later tables and summary queries can run after a partial load, making failure easy to miss. | Stop with a nonzero exit on failure and report the affected table. Also verify the returned row count against the CSV row count. |

### Looks good

- `CREATE OR REPLACE` is limited to the seven data and label tables. `AGENT_RUNS`, `TOOL_CALLS`, and `EVAL_RESULTS` use `CREATE TABLE IF NOT EXISTS`, so rerunning the schema does not replace those tables.
- The schema uses `DATE` for date columns, `TIMESTAMP_NTZ` for timestamps, `BOOLEAN` for `IS_ONLINE`, and `NUMBER(10,2)` for monetary fields.
- The loader uses fixed SQL from the schema file and `write_pandas`; I found no model-controlled SQL in the reviewed loading path.
- The verifier checks key relationships, transaction ID existence, the auto-resolution limits, fraud routing, late-case routing, and the 45/15 split.

Snowflake was unavailable in the sandbox, so I reviewed the code and schema without running queries against the database.---
### Architect triage (Claude)
| # | Decision | What was done |
|---|---|---|
| 1 | Rejected | It is the live key-pair login CLAUDE.md requires; `keys/` is gitignored and never leaves this machine. Moving it outside the project is optional hardening. |
| 2 | Fixed | Label check now counts labels per dispute (`<> 1`); added orphan-label and duplicate-TXN_ID checks, since Snowflake does not enforce PRIMARY KEY. |
| 3 | Fixed | Timestamp check now also counts transactions missing on either side. |
| 4 | Fixed | Loader stops with an error if `write_pandas` fails or the loaded row count differs from the CSV. |

Rerun: reload succeeded, a test row in AGENT_RUNS survived the reload, 15/15 verifier checks pass.
