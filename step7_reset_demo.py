"""Step 7: clear the demo app's queue state before a demo.

  .venv/bin/python step7_reset_demo.py --yes

Deletes every row in APP_RUNS and ANALYST_REVIEWS (the app's own tables), so all dev
disputes show as open again. The agent runs, traces and outcomes stay in AGENT_RUNS,
TOOL_CALLS, MODEL_TURNS, RESOLUTIONS and ESCALATIONS; eval tables are untouched.
"""
import argparse
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

from db import get_connection   # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="confirm the delete")
    args = ap.parse_args()
    cur = get_connection().cursor()
    counts = {}
    for table in ("APP_RUNS", "ANALYST_REVIEWS"):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        counts[table] = cur.fetchone()[0]
    print("rows: " + ", ".join(f"{t} {n}" for t, n in counts.items()))
    if not args.yes:
        raise SystemExit("nothing deleted; rerun with --yes to clear them")
    for table in counts:
        cur.execute(f"DELETE FROM {table}")
    print("cleared: every dev dispute shows as open again")


if __name__ == "__main__":
    main()
