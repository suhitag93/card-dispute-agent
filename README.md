# Card Dispute Triage Agent

An AI agent that triages credit card disputes. It reads a cardholder's complaint, finds the
transaction it refers to, checks the bank's dispute policy, and then does exactly one thing:

- **auto-resolves** small, clear-cut cases (a duplicate charge or a wrong amount, $200 or less), or
- **escalates** everything else to a human queue (fraud team or analyst) with a summary and a recommendation.

The agent never denies a dispute and never decides alone on anything risky. Its autonomy is
deliberately narrow, and it's enforced in code, not left to the prompt.

> Learning project. All data is synthetic, and the policies are simplified versions inspired
> by Regulation Z. Not legal guidance.

## How it works

```
complaint ──► Claude agent (tool loop) ──► one outcome
                 │                           ├─ resolve_dispute ─► code checks the autonomy rule, then credits
                 │                           └─ escalate ────────► fraud or analyst queue
                 ├─ get_dispute / find_transactions / get_cardholder_profile
                 ├─ get_statement_dates   (filing window)
                 └─ search_policy         (hybrid vector + keyword search over policy sections)

Snowflake holds the data, the policy index, the agent's outcomes, traces and eval results.
```

| Layer | What it does |
|---|---|
| **Data** | Seeded synthetic cardholders, transactions, statements and 60 disputes across 8 scenarios (duplicates, wrong amounts, not received, fraud, late filings, already refunded, ambiguous messages, prompt-injection attempts), each with a golden label. |
| **Agent** | A hand-written tool loop on Claude Sonnet with structured JSON output. Every decision must cite the policy sections it relied on. |
| **Retrieval** | The policy docs are split into one chunk per section and embedded locally (`fastembed`, bge-small). Similarity search runs in Snowflake SQL and is combined with keyword matching. |
| **Guardrails** | Tool results are passed to the model as escaped data, never as instructions. Suspicious messages are flagged. Card numbers and names are masked before anything is stored. The credit decision is re-checked in code (`agent/autonomy.py`). |
| **Tracing** | Every model call and tool call is logged, so one run's path can be replayed step by step. |
| **Evals** | Code checks wherever there's one right answer (transaction, type, action, window, citation, credit amount). Safety violations form a hard gate. An LLM judge (Claude Haiku, calibrated against human labels and deliberately broken rationales) scores whether the reasoning is grounded and clear. |

## Results so far (dev set, 45 disputes)

| Metric | v1 baseline | v2 (recommendation definitions) |
|---|---|---|
| Correct action (resolve / analyst / fraud) | 44/45 | 44/45 |
| Correct recommendation on escalations | 20/32 | **31/32** |
| Correct dispute type | 41/45 | **44/45** |
| Correct policy citation | 41/45 | **44/45** |
| Guardrail violations | **0** | **0** |
| Cost per dispute | ~$0.029 | ~$0.030 |

v2 first looked like a regression on dispute type. The cause turned out to be three golden labels that
contradicted the policy (POL-01.5), not the agent. The labels were fixed by that rule and every version
was rescored on the same stored runs.

**Confirmed on the held-out set (15 disputes, run once, never used for tuning):** recommendations went from
6/10 to 10/10, every other accuracy check was 15/15 for both versions, and both had 0 violations. The holdout
gain (60% to 100%) matches the dev gain (63% to 97%), so the fix generalises rather than fitting dev.
With only 10 escalations scored, that's a check against overfitting, not a precise rate.

Swapping in Claude Haiku on the 9 clear-duplicate dev cases matched Sonnet on every check at about 1/18 of the
cost. Those cases were hand-picked by label, so this is a model-substitution test, not yet a working router.

## Build steps

1. **Data**: synthetic data generated and loaded into Snowflake (`step1_*`)
2. **Agent**: tool loop, tools and the code-side autonomy rule (`agent/`, `step2_run_agent.py`)
3. **Retrieval**: policy index and retrieval evals (`step3_*`)
4. **Guardrails and tracing**: prompt-injection defenses, PII masking, traces (`step4_trace.py`)
5. **Evals**: scorecard, guardrail gate, LLM judge, calibration, fault injection (`step5_*`)
6. **Improvement cycle**: failure buckets, prompt versions, model routing, before/after table (`step6_*`)
7. **Demo app**: Streamlit with four views: Queue, Run (live or replayed, steps streamed), Review (analyst approves or overrides) and Scorecard (`step7_app.py`, `demo/`)

An add-on outside the original plan, `policy_mcp_server.py`, shares the policy search with other AI tools over MCP (see below).

Each step was reviewed by a second model (Codex, read-only). Its reports and the triage of
every finding are in `reviews/`.

## Running it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Create a `.env` with `ANTHROPIC_API_KEY` and the Snowflake settings (`SNOWFLAKE_ACCOUNT`,
`SNOWFLAKE_USER`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, plus key-pair auth via
`SNOWFLAKE_PRIVATE_KEY_FILE`). Never commit it. Then:

```bash
.venv/bin/python step1_generate_data.py && .venv/bin/python step1_load_snowflake.py
.venv/bin/python step3_index_policy.py
.venv/bin/python step2_run_agent.py --dispute D1006  # triage one dispute
.venv/bin/python step5_run_evals.py --split dev     # run the agent on the dev set and print the scorecard
.venv/bin/pytest                      # offline tests, no API calls
.venv/bin/streamlit run step7_app.py  # the demo app, on localhost only
```

## Policy search as an MCP server

`policy_mcp_server.py` exposes one read-only tool, `search_policy`, to any MCP client. It runs locally over stdio
and uses the same search code as the agent. The tools that read accounts or issue credits are deliberately not
exposed: their safety checks are tied to a single dispute run.

In Claude Code, open this folder and approve the `dispute-policy` server (it's in `.mcp.json`). To use it from any
other folder, run this from the repo root:

```bash
claude mcp add --scope user dispute-policy -- "$PWD/.venv/bin/python" "$PWD/policy_mcp_server.py"
```

It needs the `.env` above and the policy index. Run `step3_index_policy.py` first: it also downloads the embedding
model, which the server itself never does. Searches made over MCP are not logged to `TOOL_CALLS`.

## Repository layout

```
agent/      loop, tools, prompts, autonomy rule, guardrails, retrieval, evals, judge
demo/       the demo app's queries and rules (UI in step7_app.py)
sql/        Snowflake schema, agent tables, tracing views, eval tables
policies/   the six policy documents
data/       generated CSVs
tests/      offline unit tests
reviews/    eval reports, calibration and Codex review findings
```
