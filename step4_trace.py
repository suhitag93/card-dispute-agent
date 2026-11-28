"""Step 4: trace viewer. Shows the full path of one agent run, step by step.

  .venv/bin/python step4_trace.py --dispute D1006      # latest run for a dispute
  .venv/bin/python step4_trace.py --run <run_id>
  .venv/bin/python step4_trace.py --list 10            # recent runs

Reads the TRACE view (model turns + tool calls), the run's outcome, and the
golden label, so a wrong decision can be traced to the step where it went wrong.
Everything shown is already masked in storage.
"""
import argparse
import json
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

from db import get_connection   # noqa: E402

W = 150


def _short(value, n=W):
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    try:                                  # VARIANT columns come back as JSON text
        parsed = json.loads(text)
        if isinstance(parsed, str):
            text = parsed
        else:
            text = json.dumps(parsed, separators=(",", ":"))
    except (ValueError, TypeError):
        pass
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3] + "..."


def _rows(cur, sql, params=()):
    cur.execute(sql, params)
    cols = [c[0].lower() for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def list_runs(cur, n):
    rows = _rows(cur, """SELECT RUN_ID, DISPUTE_ID, STATUS, ACTION_TAKEN, STEPS, COST_USD, STARTED_AT
                         FROM AGENT_RUNS ORDER BY STARTED_AT DESC LIMIT %s""", (n,))
    for r in rows:
        print(f"{r['started_at']}  {r['run_id']:<26} {r['status']:<12} {str(r['action_taken']):<12} "
              f"steps={r['steps']} ${(r['cost_usd'] or 0):.4f}")


def show(cur, run_id):
    run = _rows(cur, "SELECT * FROM AGENT_RUNS WHERE RUN_ID = %s", (run_id,))
    if not run:
        raise SystemExit(f"run {run_id} not found")
    run = run[0]
    print(f"run {run_id}  dispute={run['dispute_id']}  version={run['agent_version']}  model={run['model']}")
    print(f"  status={run['status']}  action_taken={run['action_taken']}  steps={run['steps']}  "
          f"tokens in={run['input_tokens']}+{run['cache_read_tokens']} cached out={run['output_tokens']}  cost=${(run['cost_usd'] or 0):.4f}  "
          f"latency={(run['latency_ms'] or 0) / 1000:.1f}s")
    if run["error"]:
        print(f"  error: {run['error']}")

    print("\ntimeline")
    trace = _rows(cur, "SELECT * FROM TRACE WHERE RUN_ID = %s ORDER BY STEP, SEQ, CREATED_AT", (run_id,))
    if not any(t["kind"] == "model" for t in trace):
        print("  (no model turns recorded: this run predates Step 4 tracing; tool calls only)")
    for t in trace:
        if t["kind"] == "model":
            print(f"  [{t['step']}] model  stop={t['name']}  in={t['input_tokens']}+{t['cache_read_tokens']} cached  out={t['output_tokens']}  "
                  f"{t['latency_ms']}ms  asked for: {_short(t['input'], 80)}")
            if t["output"] and t["name"] != "end_turn":
                print(f"        says: {_short(t['output'])}")
        else:
            mark = "ok" if t["ok"] else "ERROR"
            print(f"      tool {t['name']}  {mark}  {t['latency_ms']}ms")
            print(f"        in:  {_short(t['input'])}")
            print(f"        out: {_short(t['error'] if not t['ok'] else t['output'])}")

    print("\noutcome")
    for r in _rows(cur, "SELECT TXN_ID, DISPUTE_TYPE, AMOUNT, CONFIDENCE FROM RESOLUTIONS WHERE RUN_ID = %s", (run_id,)):
        print(f"  RESOLVED  txn={r['txn_id']} type={r['dispute_type']} amount=${r['amount']} confidence={r['confidence']}")
    for r in _rows(cur, "SELECT QUEUE, RECOMMENDATION, SOURCE, SUMMARY FROM ESCALATIONS WHERE RUN_ID = %s", (run_id,)):
        print(f"  ESCALATED queue={r['queue']} recommendation={r['recommendation']} source={r['source']}")
        print(f"            {_short(r['summary'])}")

    final = json.loads(run["final_output"]) if run["final_output"] else None
    golden = _rows(cur, "SELECT * FROM GOLDEN_LABELS WHERE DISPUTE_ID = %s", (run["dispute_id"],))
    print("\nfinal answer vs golden")
    if final is None:
        print("  (no final answer)")
    g = golden[0] if golden else {}
    f = final or {}
    cited, expected_cites = set(f.get("policy_sections_cited") or []), set((g.get("policy_sections") or "").split(","))
    checks = [("dispute_type", f.get("dispute_type"), g.get("expected_type"), f.get("dispute_type") == g.get("expected_type")),
              ("matched_txn_id", f.get("matched_txn_id"), g.get("expected_txn_id"),
               (f.get("matched_txn_id") or None) == (g.get("expected_txn_id") or None)),
              ("action (final JSON)", f.get("action"), g.get("expected_action"), f.get("action") == g.get("expected_action")),
              ("action (taken)", run["action_taken"], g.get("expected_action"), run["action_taken"] == g.get("expected_action")),
              ("policy cited", sorted(cited), sorted(expected_cites - {""}), bool(cited & expected_cites))]
    for label, got, want, ok in checks:
        print(f"  {label:<20} {str(got):<30} golden: {str(want):<24} {'ok' if ok else '<-- differs'}")
    print(f"  amount={f.get('amount')}  confidence={f.get('confidence')}  window={f.get('window_status')}")
    if final:
        print(f"  rationale: {_short(final.get('rationale'), 300)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run")
    ap.add_argument("--dispute")
    ap.add_argument("--list", type=int)
    args = ap.parse_args()
    cur = get_connection().cursor()
    if args.list:
        return list_runs(cur, args.list)
    run_id = args.run
    if args.dispute:
        r = _rows(cur, "SELECT RUN_ID FROM AGENT_RUNS WHERE DISPUTE_ID = %s ORDER BY STARTED_AT DESC LIMIT 1",
                  (args.dispute,))
        if not r:
            raise SystemExit(f"no runs for {args.dispute}")
        run_id = r[0]["run_id"]
    if not run_id:
        ap.error("give --run, --dispute or --list")
    show(cur, run_id)


if __name__ == "__main__":
    main()
