| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [step7_app.py:123-134](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:123) | The busy flag and 20-run limit are per Streamlit session. A second browser tab has its own session state and can start another live run while the first is still running; two near-simultaneous clicks may also race before the busy state refreshes. | Add a server-side guard shared across sessions, keyed by an appropriate user/session or dispute identity, and reserve the run before starting paid work. |
| 2 | medium | [demo/data.py:208-215](/Users/suhitagoswami/Card%20Dispute%20agent/demo/data.py:208) | `INSERT … SELECT … WHERE NOT EXISTS` combines the review check and insert in one statement, but concurrent statements can both observe no review and insert. With no enforced uniqueness constraint, this does not guarantee double-review prevention under concurrent submissions. | Serialize review submissions for a run or use a storage mechanism with enforced uniqueness; treat duplicate attempts as “already reviewed.” |
| 3 | low | [demo/jobs.py:25-34,42-48](/Users/suhitagoswami/Card%20Dispute%20agent/demo/jobs.py:25) | `_LOCK` protects job insertion only. The worker mutates each job while the page reads its fields and iterates `steps` without synchronization, so the UI can observe a mixed job state. | Protect mutations and reads with the lock, or return a locked snapshot for each poll. |
| 4 | low | [step7_app.py:130,140-148](/Users/suhitagoswami/Card%20Dispute%20agent/step7_app.py:130) | Each live or replay job opens its own Snowflake connection as intended, but neither path closes it. Repeated demo runs can leave connections open. | Close each job’s connection in a `finally` block after its work completes. |

**Looks good**

- `st.fragment` polls job state each second. It does not query Snowflake while the job is running; after completion, it fetches the summary once and caches it on the job.
- Each job creates its own Snowflake connection; it does not reuse the page’s cached connection.
- The prior Markdown finding is fixed: model-produced fields are rendered as dataframe values or plain text/JSON. The remaining Markdown captions use app-controlled identifiers and metadata.
- Live runs are restricted to dev disputes, replay uses stored dev runs, and the scorecard includes model calls and missing-value formatting.
- The reviewed SQL uses bound parameters. I found no new unsafe SQL issue in the reviewed paths.
- I did not find a clear generated-data/golden-label mismatch to report in the Step 7 scope. D1029’s “I don’t recognize” wording is ambiguous against POL-01.4’s more specific “did not make or allow” criterion.

The focused test command could not run: pytest failed while creating a temporary file because no usable temporary directory was available in the read-only environment. No files were modified.
## Architect triage (Claude)

| # | Decision | What was done |
|---|---|---|
| 1 | **fix** | `demo/jobs.start` now allows one live (paid) job at a time across the whole app server, with the check and the reservation under one lock, so neither two tabs nor two quick clicks can start two paid runs. A refused start shows a warning and isn't counted. Free replays aren't blocked. Test: `test_only_one_live_job_at_a_time`. |
| 2 | **fix (scoped)** | Review writes are serialized by a process lock around the check and the insert. This app is a single local Streamlit server, so that closes the race it can actually have. Several servers writing to one table would need a store that enforces uniqueness; noted for production, out of scope for the demo. |
| 3 | **fix** | Step appends and the final state (run_id, error, done) are written under the lock. The page draws from a locked snapshot (`jobs.get`), and the cached summary is stored with `jobs.remember`. Test: `test_get_returns_a_snapshot`. |
| 4 | **fix** | Live and replay jobs close their own Snowflake connection in `finally`. |

Re-checked: 81 offline tests pass, and a replay in the app still streams and draws the outcome.
