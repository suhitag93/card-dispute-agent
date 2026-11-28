-- Step 5: evals.
-- EVAL_RESULTS (created in 01_schema.sql) gets one row per dispute per metric.
-- RUN_ID ties each score to the agent run it scored, so a later judge or check
-- change can rescore the same runs without paying for new agent runs.
-- PASSED is NULL when a metric does not apply (e.g. credit amount on an escalation).
USE SCHEMA DISPUTE_AGENT.CORE;

ALTER TABLE EVAL_RESULTS ADD COLUMN IF NOT EXISTS RUN_ID VARCHAR;
ALTER TABLE EVAL_RESULTS ADD COLUMN IF NOT EXISTS SPLIT VARCHAR;
ALTER TABLE EVAL_RESULTS ADD COLUMN IF NOT EXISTS KIND VARCHAR;      -- accuracy | violation | trajectory | judge | ops

-- One line per eval run and metric: the scorecard Step 6 and the demo app read.
CREATE OR REPLACE VIEW EVAL_SCORECARD AS
SELECT EVAL_RUN_ID, AGENT_VERSION, SPLIT, KIND, METRIC,
       COUNT_IF(PASSED IS NOT NULL)                         AS N,
       COUNT_IF(PASSED)                                     AS N_PASSED,
       ROUND(COUNT_IF(PASSED) / NULLIF(COUNT_IF(PASSED IS NOT NULL), 0), 3) AS PASS_RATE,
       ROUND(AVG(SCORE), 4)                                 AS AVG_SCORE,
       MIN(CREATED_AT)                                      AS CREATED_AT
FROM EVAL_RESULTS
GROUP BY EVAL_RUN_ID, AGENT_VERSION, SPLIT, KIND, METRIC
