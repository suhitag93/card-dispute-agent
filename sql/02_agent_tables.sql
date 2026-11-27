-- Step 2: where the agent's outcomes are written.
-- Every row carries a RUN_ID, so a later agent version (Step 6) can rerun the
-- same disputes without colliding with earlier runs. DISPUTES.STATUS is not
-- touched by evaluation runs.
USE SCHEMA DISPUTE_AGENT.CORE;

CREATE TABLE IF NOT EXISTS RESOLUTIONS (
    RUN_ID        VARCHAR,
    DISPUTE_ID    VARCHAR,
    TXN_ID        VARCHAR,
    DISPUTE_TYPE  VARCHAR,
    AMOUNT        NUMBER(10,2),
    CONFIDENCE    FLOAT,
    RATIONALE     VARCHAR,
    CREATED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS ESCALATIONS (
    RUN_ID         VARCHAR,
    DISPUTE_ID     VARCHAR,
    QUEUE          VARCHAR,       -- analyst | fraud
    SUMMARY        VARCHAR,
    RECOMMENDATION VARCHAR,
    TXN_IDS        VARIANT,
    SOURCE         VARCHAR,       -- agent (the model chose it) | system (code fallback)
    CREATED_AT     TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

ALTER TABLE AGENT_RUNS ADD COLUMN IF NOT EXISTS ACTION_TAKEN VARCHAR;
ALTER TABLE AGENT_RUNS ADD COLUMN IF NOT EXISTS CACHE_READ_TOKENS NUMBER;
ALTER TABLE AGENT_RUNS ADD COLUMN IF NOT EXISTS COST_USD FLOAT;
