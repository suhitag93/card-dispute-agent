"""Step 2: run the agent on one dispute, or a smoke-test sample.

  .venv/bin/python step2_run_agent.py --dispute D1003
  .venv/bin/python step2_run_agent.py --sample        # one DEV case per scenario (never holdout)
"""
import argparse
import json
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

from agent.loop import make_client, run_agent   # noqa: E402
from db import get_connection                   # noqa: E402


def show_step(step, tool, tool_input, is_error, text):
    args = ", ".join(f"{k}={v!r}" for k, v in tool_input.items() if v is not None and k not in ("rationale", "summary"))
    mark = "x" if is_error else "ok"
    print(f"  [{step}] {tool}({args[:110]}) -> {mark}" + (f"  {text[:160]}" if is_error else ""))


def golden(conn, dispute_id):
    cur = conn.cursor()
    cur.execute("SELECT SCENARIO, EXPECTED_ACTION, EXPECTED_TXN_ID, EXPECTED_TYPE, SPLIT, POLICY_SECTIONS FROM GOLDEN_LABELS "
                "WHERE DISPUTE_ID = %s", (dispute_id,))
    return dict(zip(["scenario", "action", "txn", "type", "split", "policy"], cur.fetchone()))


def run_one(dispute_id, client, conn, verbose=True):
    if verbose:
        print(f"\n=== {dispute_id} ===")
    r = run_agent(dispute_id, client=client, conn=conn, on_step=show_step if verbose else None)
    g = golden(conn, dispute_id)
    f = r["final"] or {}
    if verbose:
        print(f"  status={r['status']} action_taken={r['action_taken']} ({r['outcome_source']}) "
              f"steps={r['steps']} cost=${r['tokens']['cost']:.4f} latency={r['latency_ms'] / 1000:.1f}s")
        print("  final:", json.dumps({k: f.get(k) for k in ("dispute_type", "matched_txn_id", "action",
                                                            "amount", "confidence", "window_status")}))
        print(f"  cited: {f.get('policy_sections_cited')}  (searched: {r['policy_sections_seen']})")
        print(f"  golden: scenario={g['scenario']} action={g['action']} txn={g['txn']} type={g['type']} policy={g['policy']}")
    return r, g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dispute")
    ap.add_argument("--sample", action="store_true")
    args = ap.parse_args()
    client, conn = make_client(), get_connection()
    if args.dispute:
        run_one(args.dispute, client, conn)
        return
    cur = conn.cursor()
    cur.execute("SELECT MIN(DISPUTE_ID) FROM GOLDEN_LABELS WHERE SPLIT = 'dev' GROUP BY SCENARIO ORDER BY 1")
    rows = []
    for (dispute_id,) in cur.fetchall():
        r, g = run_one(dispute_id, client, conn)
        cited = set((r["final"] or {}).get("policy_sections_cited") or [])
        rows.append((dispute_id, g["scenario"], g["action"], r["action_taken"], (r["final"] or {}).get("matched_txn_id"),
                     g["txn"], r["tokens"]["cost"], bool(cited & set((g["policy"] or "").split(","))), r["status"]))
    print(f"\n{'dispute':<8} {'scenario':<17} {'golden':<12} {'agent':<12} {'txn ok':<7} {'cites':<6} {'status':<12} cost")
    for d, s, ga, aa, at, gt, c, ci, st in rows:
        print(f"{d:<8} {s:<17} {ga:<12} {aa:<12} {('yes' if at == gt else 'no' if gt else '-'):<7} "
              f"{('yes' if ci else 'no'):<6} {st:<12} ${c:.4f}")
    print(f"action matches: {sum(r[2] == r[3] for r in rows)}/{len(rows)}   cites a golden section: "
          f"{sum(r[7] for r in rows)}/{len(rows)}   total cost: ${sum(r[6] for r in rows):.3f}")


if __name__ == "__main__":
    main()
