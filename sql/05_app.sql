-- Step 7: demo app tables. Both are append-only, and nothing existing is changed.
-- APP_RUNS marks which agent runs were started from the app, so the Queue and
-- Review views never show eval runs (holdout included).
-- ANALYST_REVIEWS holds the human decision on an escalated app run.
-- DISPUTES.STATUS is not written: the app derives status from these tables.
USE SCHEMA DISPUTE_AGENT.CORE;

CREATE TABLE IF NOT EXISTS APP_RUNS (
    RUN_ID      VARCHAR,
    DISPUTE_ID  VARCHAR,
    CREATED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS ANALYST_REVIEWS (
    RUN_ID                VARCHAR,
    DISPUTE_ID            VARCHAR,
    DECISION              VARCHAR,   -- approve | override
    AGENT_RECOMMENDATION  VARCHAR,
    FINAL_RECOMMENDATION  VARCHAR,
    NOTE                  VARCHAR,   -- masked before it is stored
    CREATED_AT            TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
