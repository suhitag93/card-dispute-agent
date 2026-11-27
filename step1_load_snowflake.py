"""Step 1b: create the schema in Snowflake and load data/*.csv into it.

Usage:  python step1_generate_data.py && python step1_load_snowflake.py
"""
from pathlib import Path

import pandas as pd
from snowflake.connector.pandas_tools import write_pandas

from db import DATABASE, SCHEMA, get_connection

ROOT = Path(__file__).parent
TABLES = {
    # table: (csv, date columns, timestamp columns)
    "CARDHOLDERS": ("cardholders", ["signup_date"], []),
    "MERCHANTS": ("merchants", [], []),
    "TRANSACTIONS": ("transactions", [], ["txn_ts"]),
    "STATEMENTS": ("statements", ["close_date", "sent_date"], []),
    "DISPUTES": ("disputes", [], ["submitted_at"]),
    "POLICY_DOCS": ("policy_docs", [], []),
    "GOLDEN_LABELS": ("golden_labels", [], []),
}


def run_sql_file(cur, path):
    for stmt in path.read_text().split(";"):
        lines = [l for l in stmt.splitlines() if not l.strip().startswith("--")]
        if "".join(lines).strip():
            cur.execute("\n".join(lines))


def main():
    conn = get_connection(use_db=False)
    cur = conn.cursor()
    run_sql_file(cur, ROOT / "sql" / "01_schema.sql")
    for table, (csv_name, date_cols, ts_cols) in TABLES.items():
        df = pd.read_csv(ROOT / "data" / f"{csv_name}.csv", dtype={"card_number": str})
        for c in date_cols:
            df[c] = pd.to_datetime(df[c]).dt.date
        for c in ts_cols:
            df[c] = pd.to_datetime(df[c])
        df.columns = [c.upper() for c in df.columns]
        ok, _, nrows, _ = write_pandas(conn, df, table, database=DATABASE, schema=SCHEMA,
                                       quote_identifiers=False, use_logical_type=True)
        good = ok and nrows == len(df)
        print(f"{table:<14} {nrows:>5} rows  {'ok' if good else 'FAILED'}")
        if not good:
            conn.close()
            raise SystemExit(f"Load stopped: {table} loaded {nrows} of {len(df)} rows.")

    print("\nCheck in Snowflake:")
    for q in ["SELECT SCENARIO, SPLIT, COUNT(*) FROM GOLDEN_LABELS GROUP BY 1, 2 ORDER BY 1, 2",
              "SELECT MIN(TXN_TS), MAX(TXN_TS), COUNT(*) FROM TRANSACTIONS"]:
        for row in cur.execute(q).fetchall():
            print("  ", row)
    conn.close()


if __name__ == "__main__":
    main()
