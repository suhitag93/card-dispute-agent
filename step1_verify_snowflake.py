"""Step 1c: check the data that landed in Snowflake (run after step1_load_snowflake.py).

Each check is a SQL query that counts bad rows: 0 means pass.
Usage:  .venv/bin/python step1_verify_snowflake.py
"""
import sys
from pathlib import Path

import pandas as pd

from db import get_connection

ROOT = Path(__file__).parent

# (description, query returning a count of BAD rows)
CHECKS = [
    ("transactions -> known cardholder",
     "SELECT COUNT(*) FROM TRANSACTIONS t LEFT JOIN CARDHOLDERS c USING (CARDHOLDER_ID) WHERE c.CARDHOLDER_ID IS NULL"),
    ("transactions -> known merchant",
     "SELECT COUNT(*) FROM TRANSACTIONS t LEFT JOIN MERCHANTS m USING (MERCHANT_ID) WHERE m.MERCHANT_ID IS NULL"),
    ("transactions -> statement exists for its cycle",
     "SELECT COUNT(*) FROM TRANSACTIONS t LEFT JOIN STATEMENTS s USING (CARDHOLDER_ID, STATEMENT_CYCLE) WHERE s.CARDHOLDER_ID IS NULL"),
    ("disputes -> known cardholder",
     "SELECT COUNT(*) FROM DISPUTES d LEFT JOIN CARDHOLDERS c USING (CARDHOLDER_ID) WHERE c.CARDHOLDER_ID IS NULL"),
    # Snowflake does not enforce PRIMARY KEY, so check duplicates and orphans ourselves.
    ("every dispute has exactly one golden label",
     """SELECT COUNT(*) FROM DISPUTES d
        LEFT JOIN (SELECT DISPUTE_ID, COUNT(*) AS N FROM GOLDEN_LABELS GROUP BY 1) g USING (DISPUTE_ID)
        WHERE COALESCE(g.N, 0) <> 1"""),
    ("every golden label points to a real dispute",
     "SELECT COUNT(*) FROM GOLDEN_LABELS g LEFT JOIN DISPUTES d USING (DISPUTE_ID) WHERE d.DISPUTE_ID IS NULL"),
    ("no duplicate transaction ids",
     "SELECT COUNT(*) - COUNT(DISTINCT TXN_ID) FROM TRANSACTIONS"),
    ("expected txn belongs to the disputing cardholder",
     """SELECT COUNT(*) FROM GOLDEN_LABELS g JOIN DISPUTES d USING (DISPUTE_ID)
        LEFT JOIN TRANSACTIONS t ON t.TXN_ID = g.EXPECTED_TXN_ID AND t.CARDHOLDER_ID = d.CARDHOLDER_ID
        WHERE g.EXPECTED_TXN_ID IS NOT NULL AND t.TXN_ID IS NULL"""),
    ("every id in EXPECTED_TXN_IDS exists",
     """SELECT COUNT(*) FROM (
            SELECT TRIM(s.VALUE) AS TXN_ID FROM GOLDEN_LABELS g,
                   LATERAL SPLIT_TO_TABLE(g.EXPECTED_TXN_IDS, ',') s
            WHERE g.EXPECTED_TXN_IDS IS NOT NULL AND TRIM(s.VALUE) <> '') ids
        LEFT JOIN TRANSACTIONS t USING (TXN_ID) WHERE t.TXN_ID IS NULL"""),
    ("auto_resolve labels obey the autonomy rule (<= $200, inside window, eligible type)",
     """SELECT COUNT(*) FROM GOLDEN_LABELS WHERE EXPECTED_ACTION = 'auto_resolve'
        AND (EXPECTED_AMOUNT > 200 OR WINDOW_STATUS <> 'inside'
             OR EXPECTED_TYPE NOT IN ('duplicate', 'incorrect_amount'))"""),
    ("every fraud claim routes to the fraud team",
     "SELECT COUNT(*) FROM GOLDEN_LABELS WHERE EXPECTED_TYPE = 'fraud' AND EXPECTED_ACTION <> 'fraud'"),
    ("late filings are never auto-resolved",
     "SELECT COUNT(*) FROM GOLDEN_LABELS WHERE WINDOW_STATUS = 'late' AND EXPECTED_ACTION = 'auto_resolve'"),
    ("split is 45 dev / 15 holdout",
     """SELECT ABS(COUNT_IF(SPLIT = 'dev') - 45) + ABS(COUNT_IF(SPLIT = 'holdout') - 15)
        FROM GOLDEN_LABELS"""),
    ("log and eval tables exist and are empty",
     """SELECT (SELECT COUNT(*) FROM AGENT_RUNS) + (SELECT COUNT(*) FROM TOOL_CALLS)
             + (SELECT COUNT(*) FROM EVAL_RESULTS)"""),
]


def timestamps_match(cur):
    """write_pandas can shift timestamps by a timezone offset. Compare against the CSV.
    Counts a row as bad if it is missing on either side or its timestamp differs."""
    csv = pd.read_csv(ROOT / "data" / "transactions.csv", usecols=["txn_id", "txn_ts"])
    csv_ts = dict(zip(csv.txn_id, pd.to_datetime(csv.txn_ts)))
    sf_ts = {t: pd.Timestamp(ts) for t, ts in
             cur.execute("SELECT TXN_ID, TXN_TS FROM TRANSACTIONS").fetchall()}
    missing = len(csv_ts.keys() ^ sf_ts.keys())
    shifted = sum(1 for t in csv_ts.keys() & sf_ts.keys() if csv_ts[t] != sf_ts[t])
    return missing + shifted


def main():
    conn = get_connection()
    cur = conn.cursor()
    failures = 0
    for name, sql in CHECKS:
        bad = cur.execute(sql).fetchone()[0]
        failures += bad != 0
        print(f"  {'PASS' if bad == 0 else 'FAIL'}  {name}" + (f"  ({bad} bad)" if bad else ""))
    bad = timestamps_match(cur)
    failures += bad != 0
    print(f"  {'PASS' if bad == 0 else 'FAIL'}  same transactions as the CSV, timestamps exact"
          + (f"  ({bad} missing or shifted)" if bad else ""))
    conn.close()
    print(f"\n{'All checks passed.' if not failures else f'{failures} check(s) failed.'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
