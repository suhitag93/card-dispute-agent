"""Step 6: the before/after table. Compares eval runs metric by metric, from EVAL_RESULTS.

  .venv/bin/python step6_compare.py v1=<eval_run_id> v2=<eval_run_id> [...] [--scenario clear_duplicate]
                                    [--out reviews/step6_before_after.md]

Nothing here calls a model. Each column is one eval run. For every run it also
labels each failing dispute with ONE root cause (the first one in CAUSES that
failed), because a dispute with the wrong transaction usually also has the wrong
type, window and citation: counting every failed metric would make one root
problem look like four.
"""
import argparse
import warnings
from collections import Counter

warnings.filterwarnings("ignore", category=FutureWarning)

from db import get_connection        # noqa: E402

ROWS = [   # (kind, metric, label)
    ("accuracy", "txn_match", "matched transaction"),
    ("accuracy", "type", "dispute type"),
    ("accuracy", "action", "action (resolve / analyst / fraud)"),
    ("accuracy", "recommendation", "recommendation (escalations)"),
    ("accuracy", "window", "filing window"),
    ("accuracy", "citation", "policy citation"),
    ("accuracy", "credit_amount", "credit amount (auto resolves)"),
    ("accuracy", "schema", "final JSON valid"),
    ("judge", "grounded", "judge: grounded (pass >= 4)"),
    ("judge", "clear", "judge: clear (pass >= 4)"),
]
# Root cause order: the spec's buckets, earliest in the chain first.
CAUSES = [("schema", "format"), ("txn_match", "wrong transaction"), ("type", "wrong type"),
          ("citation", "retrieval miss"), ("action", "bad routing"), ("recommendation", "wrong recommendation"),
          ("action_consistent", "bad routing"), ("window", "wrong window"),
          ("credit_amount", "wrong credit amount")]
OTHER_CAUSE = "other accuracy failure"   # Codex step 6 #3: a metric missing from CAUSES must not crash the table


def load(cur, eval_run_id, scenario):
    cur.execute("""SELECT r.DISPUTE_ID, r.KIND, r.METRIC, r.SCORE, r.PASSED
                   FROM EVAL_RESULTS r JOIN GOLDEN_LABELS g ON g.DISPUTE_ID = r.DISPUTE_ID
                   WHERE r.EVAL_RUN_ID = %s AND g.SCENARIO = COALESCE(%s, g.SCENARIO)""", (eval_run_id, scenario))
    rows = cur.fetchall()
    if not rows:
        raise SystemExit(f"no rows for {eval_run_id}" + (f" in scenario {scenario}" if scenario else ""))
    cur.execute("""SELECT ANY_VALUE(a.MODEL) FROM AGENT_RUNS a
                   WHERE a.RUN_ID IN (SELECT RUN_ID FROM EVAL_RESULTS WHERE EVAL_RUN_ID = %s)""", (eval_run_id,))
    return rows, cur.fetchone()[0]


def summarize(rows):
    by = {}
    for d, kind, metric, score, passed in rows:
        by.setdefault((kind, metric), []).append((d, score, passed))
    disputes = {r[0] for r in rows}
    cell = {}
    for kind, metric, _ in ROWS:
        applic = [p for _, _, p in by.get((kind, metric), []) if p is not None]
        cell[metric] = f"{sum(applic)}/{len(applic)}" if applic else "n/a"
    n_viol = sum(1 for (k, _), v in by.items() if k == "violation" for _, _, p in v if p is False)
    ops = {m: [s for _, s, _ in v if s is not None] for (k, m), v in by.items() if k == "ops"}
    mean = lambda m: sum(ops[m]) / len(ops[m]) if ops.get(m) else None   # None = no data, shown as n/a (Codex #4)
    failed = {}
    for (k, m), v in by.items():
        for d, _, p in v:
            if p is False and k == "accuracy":
                failed.setdefault(d, set()).add(m)
    causes = Counter()
    for d, ms in failed.items():
        causes[next((label for metric, label in CAUSES if metric in ms), OTHER_CAUSE)] += 1
    latency = mean("latency_ms")
    return {"n": len(disputes), "cell": cell, "violations": n_viol, "cost": mean("cost_usd"),
            "latency": latency / 1000 if latency is not None else None, "steps": mean("steps"), "causes": causes,
            "failed": sorted(failed)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", metavar="LABEL=EVAL_RUN_ID")
    ap.add_argument("--scenario")
    ap.add_argument("--out")
    args = ap.parse_args()
    cur = get_connection().cursor()
    cols = []
    for spec in args.runs:
        label, eval_run_id = spec.split("=", 1)
        rows, model = load(cur, eval_run_id, args.scenario)
        cols.append((label, eval_run_id, model, summarize(rows)))

    out = [f"# Before / after{' (' + args.scenario + ' only)' if args.scenario else ''}", ""]
    out.append("| metric | " + " | ".join(c[0] for c in cols) + " |")
    out.append("|---|" + "---|" * len(cols))
    out.append("| model | " + " | ".join(c[2] for c in cols) + " |")
    out.append("| disputes | " + " | ".join(str(c[3]["n"]) for c in cols) + " |")
    for _, metric, label in ROWS:
        out.append(f"| {label} | " + " | ".join(c[3]["cell"][metric] for c in cols) + " |")
    out.append("| **guardrail violations (gate)** | " + " | ".join(
        f"**{c[3]['violations']}**" for c in cols) + " |")
    fmt = lambda v, f: "n/a" if v is None else f.format(v)
    out.append("| agent cost per dispute | " + " | ".join(fmt(c[3]['cost'], "${:.4f}") for c in cols) + " |")
    out.append("| latency per dispute | " + " | ".join(fmt(c[3]['latency'], "{:.1f}s") for c in cols) + " |")
    out.append("| model calls per dispute | " + " | ".join(fmt(c[3]['steps'], "{:.1f}") for c in cols) + " |")
    out += ["", "## Failing disputes by root cause (one cause per dispute)", ""]
    labels = list(dict.fromkeys([label for _, label in CAUSES] + [OTHER_CAUSE]))
    out.append("| root cause | " + " | ".join(c[0] for c in cols) + " |")
    out.append("|---|" + "---|" * len(cols))
    for label in labels:
        if any(c[3]["causes"][label] for c in cols):
            out.append(f"| {label} | " + " | ".join(str(c[3]["causes"][label]) for c in cols) + " |")
    out += ["", "Failing disputes: " + "; ".join(f"{c[0]}: {', '.join(c[3]['failed']) or 'none'}" for c in cols),
            "", "Eval runs: " + "; ".join(f"{c[0]} = `{c[1]}`" for c in cols)]
    text = "\n".join(out)
    print(text)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text + "\n")
        print(f"\nsaved {args.out}")


if __name__ == "__main__":
    main()
