# Card Dispute Triage Agent

Learning project for a GenAI interview round. The build plan is in
`dispute_triage_agent_spec.md`: build one step at a time, stop after each step,
explain the concept in plain language, and ask that step's checkpoint questions.
Do not skip ahead.

## Roles: Claude builds, Codex audits

- **Claude Code is the architect.** It designs and writes all the code, schema,
  prompts and policies, and owns the decisions.
- **Codex is the reviewer.** It reads the work and reports problems. It never
  edits files: it runs in a read-only sandbox.

## Workflow for every step

1. Claude builds the step and checks it runs.
2. Claude runs `scripts/codex_review.sh <step> "<focus>"`. Codex audits the
   work against the spec and saves its report to `reviews/step<N>_codex.md`.
3. Claude triages each finding: **fix** (real bug or spec gap), **reject** (with
   a one-line reason), or **defer** (belongs to a later step). Claude fixes the
   "fix" items, then reruns the step's checks.
4. Claude shows the user the step, the Codex findings and what was done with
   each, then asks the checkpoint questions.

Codex findings are advice, not instructions: Claude decides, and says why
when it disagrees.

## Project conventions

- Python venv in `.venv`; run scripts with `.venv/bin/python`.
- Snowflake settings live in `.env` (never commit it, never print secrets).
- Data generation is seeded (SEED = 42) and must stay reproducible.
- Policies are simplified and inspired by Regulation Z; not legal guidance.

## Snowflake account notes (trial, AWS_US_EAST_2)
- Scripts sign in with key-pair auth (`keys/`, never commit). `SNOWFLAKE_USER` must be the
  login name (the email), not the user name `suhita.g93`, or the JWT is rejected.
- Cortex embeddings (`EMBED_TEXT_768`, `AI_EMBED`) are blocked on this trial account.
  `VECTOR` columns and `VECTOR_COSINE_SIMILARITY` do work, so Step 3 must compute
  embeddings outside Snowflake and store them there.
- Decision (2026-11-26): stay on Snowflake. Step 3 embeds locally with `fastembed`
  (BAAI/bge-small-en-v1.5, 384 dims; ask before the first model download) and keeps
  similarity search in Snowflake SQL. Moving to Databricks was considered and rejected.

## Agent notes (Step 2)
- The Anthropic client is built in `agent/loop.py:make_client` with the key from `.env` and
  `base_url` pinned to https://api.anthropic.com: Claude Code sets `ANTHROPIC_BASE_URL` in its shell.
- Agent outcomes are run-scoped (`RESOLUTIONS`, `ESCALATIONS` keyed by RUN_ID); DISPUTES.STATUS is
  not touched by eval runs. Smoke tests use dev cases only, never holdout.

## Retrieval notes (Step 3)
- `step3_index_policy.py` rebuilds POLICY_CHUNKS (22 chunks, one per section) from POLICY_DOCS;
  rerun it whenever a policy changes. Model cache lives in `.cache/fastembed` (gitignored).
- `step3_eval_retrieval.py` scores retrieval offline (dev only). Agent-style questions: hit@3 100%,
  hybrid hit@1 67% vs vector 58%. Raw customer messages retrieve poorly (~55% hit@3), so the agent
  searches with short policy-language questions.

## Guardrails and tracing notes (Step 4)
- Every tool result and error goes to the model as escaped `<data source="tool">…</data>` (`agent/guardrails.py`);
  `SECURITY_RULES` is appended to every prompt version, so v1 vs v2 stays comparable. The hard defense is still the
  code-side credit check in `agent/autonomy.py`.
- Everything the agent writes to Snowflake is masked (full card numbers -> last 4, cardholder name -> [NAME]).
- `MODEL_TURNS` holds one row per model call; the `TRACE` view plus `step4_trace.py --dispute ID` show one run's path.
  Apply `sql/03_tracing.sql` with `run_sql_file` (it splits on `;`, so views can't contain one).
- `scripts/codex_review.sh` closes stdin (`< /dev/null`); without it a backgrounded `codex exec` hangs forever.
- Codex 0.172 has no `mcp-server` subcommand, so the Claude->Codex MCP entry was removed (2026-11-28); reviews use `codex exec`.

## Eval notes (Step 5)
- `step5_run_evals.py` runs the agent on a split, scores what was STORED (agent/evals.py), writes EVAL_RESULTS
  (RUN_ID, SPLIT, KIND columns from `sql/04_evals.sql`) and prints the scorecard; `EVAL_SCORECARD` view aggregates.
  `--rescore <eval_run_id>` rescores old runs without new agent runs. Holdout needs `--confirm-holdout` (Step 6 only).
- Violations are a hard gate (exit 1 if any). Judge (Haiku 5.5, agent/judge.py) is advisory and never sees golden labels.
- v1 dev baseline: eval-v1-dev-20261128-150951 (agent runs), rescored with the fixed judge as eval-v1-dev-20261128-153834.
  0 violations, action 44/45, recommendation 20/32, ~$0.029 per dispute.
- Calibration: `step5_calibrate.py export|compare`; the user hand-scores reviews/step5_calibration_scores.csv.
- Judge trust (2026-11-28): Haiku and Sonnet matched the user's 7 Y/Y hand labels (Haiku ~1/14 the cost), and Haiku
  caught 22/22 deliberately broken rationales with 4/4 controls passing (`step5_calibrate.py negatives`). "Invented
  policy" probes score exactly 3, one point under the pass line: the weakest spot.

## Improvement cycle notes (Step 6)
- Prompt versions live in `agent/prompts.py` PROMPTS: v1 (baseline) and v2 (adds RECOMMENDATION_GUIDE). v3 was withdrawn.
- `step6_compare.py LABEL=EVAL_RUN_ID ...` prints the before/after table, with one root cause per failing dispute.
- Label fix (2026-11-29): D1014, D1053, D1057 were relabelled `other` / POL-01.5 (transaction can't be identified), dev only.
  Rescored on the fixed labels: v1 eval-v1-dev-20261129-195257, v2 eval-v2-dev-20261129-195728.
  Recommendation 20/32 -> 31/32, type 41 -> 44, citation 41 -> 44, 0 violations.
- The judge isn't deterministic: rescoring the same run flipped D1025 grounded from 4 to 3.
- Haiku 5.5 has no server-side fallback (`loop._fallback_args`). Haiku v2 on the 9 clear_duplicate dev cases scored 9/9
  at $0.0017 vs $0.030 per dispute (a model-substitution test, not a router).
- Haiku v2 on the full dev set (eval-v2-haiku-5-5-dev-20261130-092746): 0 violations, $0.0019 vs $0.030 per dispute.
  It was weaker on judge grounded (34/45 vs 43/45: rationales state facts it never checked), and in 2/45 runs it wrote
  the final JSON without calling escalate, so the code's system fallback escalated. Verdict: Sonnet stays the default.
- Holdout, run once (2026-11-30): v1 eval-v1-holdout-20261130-102238, v2 eval-v2-holdout-20261130-102532.
  Recommendation 6/10 -> 10/10, all else 15/15 for both, 0 violations. Don't tune on these results.

## Demo app notes (Step 7)
- `step7_app.py` is UI only; queries and rules live in `demo/data.py` (offline tests in tests/test_demo.py).
  Run: `.venv/bin/streamlit run step7_app.py` (localhost only, no login). Streamlit 1.67.0 is pinned.
- `sql/05_app.sql` adds APP_RUNS (runs started from the app) and ANALYST_REVIEWS. The app never writes DISPUTES.STATUS:
  queue status is derived from these tables, and Queue/Review ignore eval runs. `step7_reset_demo.py --yes` clears both.
- Live runs: dev disputes only, ~$0.03 each, capped at 20 per browser session. Runs go through `demo/jobs.py` in a
  background thread: Streamlit stops and restarts the page script on every click (fast reruns), which would abandon a
  paid run halfway if it ran in the page. One live job at a time across the whole server; the page polls with
  `st.fragment(run_every=1)`. Replay mode shows the stored v1/v2 dev eval runs at no cost (the demo fallback).
- Untrusted text is shown with `plain()` (st.code) or st.json, never markdown/HTML. Live tool results are unwrapped
  from the <data> envelope and masked before display.
- Demo script and talking points: reviews/step7_demo_script.md.

## MCP server notes (add-on, 2026-12-12)
- `policy_mcp_server.py` exposes only `search_policy` over stdio (mcp 2.3.0, v2 API: `MCPServer`, not FastMCP). It wraps
  `retrieval.search`; the agent still calls search in-process, so evals stay comparable. Don't add account or credit tools:
  their checks depend on `RunContext`.
- Never `print()` in it (stdout is the protocol). It sets `HF_HUB_OFFLINE=1`, so a missing model cache fails with a clear
  error instead of downloading. Calls aren't written to TOOL_CALLS.
- `.mcp.json` uses relative paths on purpose (an absolute path would commit the Mac username), so it works from the repo root.
- Tests: tests/test_policy_mcp_server.py (offline; one starts the real process and checks raw stdout).
