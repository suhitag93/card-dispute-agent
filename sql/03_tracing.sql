-- Step 4: tracing.
-- MODEL_TURNS holds one row per call to the model (AGENT_RUNS only has totals).
-- TRACE puts model turns and tool calls for a run in order: the full path one
-- dispute took. All text in these tables is masked (agent/guardrails.py).
USE SCHEMA DISPUTE_AGENT.CORE;

ALTER TABLE TOOL_CALLS ADD COLUMN IF NOT EXISTS CALL_SEQ NUMBER;   -- order within the run (Codex step 4 #4)

CREATE TABLE IF NOT EXISTS MODEL_TURNS (
    RUN_ID             VARCHAR,
    STEP               NUMBER,
    MODEL              VARCHAR,       -- the model that answered (can differ if a fallback served it)
    STOP_REASON        VARCHAR,
    INPUT_TOKENS       NUMBER,
    OUTPUT_TOKENS      NUMBER,
    CACHE_READ_TOKENS  NUMBER,
    CACHE_WRITE_TOKENS NUMBER,
    COST_USD           FLOAT,
    LATENCY_MS         NUMBER,
    TOOLS_REQUESTED    VARIANT,       -- names of the tools the model asked for this turn
    TEXT               VARCHAR,       -- text the model wrote (the final JSON on the last turn)
    THINKING           VARCHAR,       -- thinking summary, when the API returns one
    CREATED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE OR REPLACE VIEW TRACE AS
SELECT RUN_ID, STEP, 0 AS SEQ, CREATED_AT, 'model' AS KIND,
       STOP_REASON AS NAME, NULL::BOOLEAN AS OK, LATENCY_MS,
       INPUT_TOKENS, CACHE_READ_TOKENS, OUTPUT_TOKENS, COST_USD,
       TO_VARIANT(TOOLS_REQUESTED) AS INPUT, TO_VARIANT(TEXT) AS OUTPUT, NULL AS ERROR
FROM MODEL_TURNS
UNION ALL
SELECT RUN_ID, STEP, COALESCE(CALL_SEQ, 1) AS SEQ, CREATED_AT, 'tool' AS KIND,
       TOOL_NAME AS NAME, OK, LATENCY_MS,
       NULL, NULL, NULL, NULL,
       TOOL_INPUT AS INPUT, TOOL_OUTPUT AS OUTPUT, ERROR
FROM TOOL_CALLS;
