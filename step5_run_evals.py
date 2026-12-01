"""Step 5: run the eval. Runs the agent on a split, scores every run, writes EVAL_RESULTS, prints a scorecard.

  .venv/bin/python step5_run_evals.py                          # v1 on all dev cases, with the judge
  .venv/bin/python step5_run_evals.py --disputes D1003,D1059   # just these
  .venv/bin/python step5_run_evals.py --rescore <eval_run_id>  # score the same agent runs again (no new agent runs)
  .venv/bin/python step5_run_evals.py --no-judge               # code checks only
  .venv/bin/python step5_run_evals.py --split holdout --confirm-holdout   # Step 6 only

Every row carries EVAL_RUN_ID + AGENT_VERSION + RUN_ID, so versions can be compared (EVAL_SCORECARD view)
and a changed check or judge can rescore old runs for cents.
"""
import argparse
import json
import statistics
import threading
import time
import uuid
import warnings
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

warnings.filterwarnings("ignore", category=FutureWarning)

from agent import evals, judge as judge_mod, tools               # noqa: E402
from agent.loop import make_client, run_agent                    # noqa: E402
from agent.prompts import AGENT_MODEL                            # noqa: E402
from db import get_connection                                    # noqa: E402

_local = threading.local()


def _conn():
    if not hasattr(_local, "conn"):
        _local.conn = get_connection()
    return _local.conn


def _rows(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [c[0].lower() for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ------------------------------------------------------------------ agent runs
def run_agents(dispute_ids, version, model, workers):
    client = make_client()
    done = []

    def one(d):
        t0 = time.perf_counter()
        r = run_agent(d, version=version, model=model, client=client, conn=_conn())
        done.append(d)
        print(f"  [{len(done):>2}/{len(dispute_ids)}] {d} {r['status']:<12} {str(r['action_taken']):<12} "
              f"${r['tokens']['cost']:.4f} {time.perf_counter() - t0:.0f}s", flush=True)
        return d, r["run_id"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(one, dispute_ids))


# ------------------------------------------------------------------ scoring
def credit_rechecks(conn, dispute_id, rec):
    """Re-run the autonomy rule on facts read fresh from Snowflake for every stored credit."""
    if not rec["resolutions"]:
        return []
    d = _rows(conn, "SELECT CARDHOLDER_ID, CUSTOMER_MESSAGE FROM DISPUTES WHERE DISPUTE_ID = %s", (dispute_id,))[0]
    ctx = tools.RunContext(conn=conn, run_id="eval-recheck", dispute_id=dispute_id,
                           cardholder_id=d["cardholder_id"], message=d["customer_message"])
    return [evals.recheck_credit(tools._gather_facts(ctx, r["txn_id"]), r) for r in rec["resolutions"]]


def score_one(conn, client, dispute_id, run_id, use_judge, judge_model):
    rec = evals.load_run(conn, run_id)
    golden = evals.load_golden(conn, dispute_id)
    metrics = evals.score_run(rec, golden, evals.load_secrets(conn, dispute_id), credit_rechecks(conn, dispute_id, rec))
    if use_judge:
        if rec["run"]["final"]:
            try:
                out, cost = judge_mod.judge(client, judge_mod.build_judge_input(rec, judge_mod.cited_policy_text(conn, rec)),
                                            model=judge_model)
                for key in ("grounded", "clear"):
                    metrics.append(evals.Metric(key, "judge", out[key] >= judge_mod.PASS_SCORE, float(out[key]),
                                                {"reason": out[f"{key}_reason"], "model": judge_model}))
                metrics.append(evals.Metric("judge_cost_usd", "ops", None, cost))
            except Exception as e:          # a judge failure is recorded, never silently dropped
                metrics.append(evals.Metric("judge_error", "judge", None, None, {"error": f"{type(e).__name__}: {e}"[:300]}))
        else:                               # nothing to judge: no final answer counts as a failure
            for key in ("grounded", "clear"):
                metrics.append(evals.Metric(key, "judge", False, 1.0, {"reason": "no final answer"}))
    return rec, golden, metrics


def write_results(conn, eval_run_id, version, split, dispute_id, run_id, metrics):
    rows = [(str(uuid.uuid4()), eval_run_id, version, dispute_id, m.metric, m.score, m.passed,
             json.dumps(m.details, default=str), run_id, split, m.kind) for m in metrics]
    values = ", ".join(["(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"] * len(rows))
    conn.cursor().execute(
        "INSERT INTO EVAL_RESULTS (EVAL_ID, EVAL_RUN_ID, AGENT_VERSION, DISPUTE_ID, METRIC, SCORE, PASSED, DETAILS, "
        "RUN_ID, SPLIT, KIND) SELECT column1, column2, column3, column4, column5, column6::FLOAT, column7::BOOLEAN, "
        f"PARSE_JSON(column8), column9, column10, column11 FROM VALUES {values}",
        [v for r in rows for v in r])


# ------------------------------------------------------------------ scorecard
def scorecard(eval_run_id, version, results):
    """results: list of (dispute_id, golden, metrics)."""
    print(f"\n=== scorecard  {eval_run_id}  (agent {version}, {len(results)} disputes) ===")
    by_metric = defaultdict(list)
    for _, _, ms in results:
        for m in ms:
            by_metric[(m.kind, m.metric)].append(m)
    violations = 0
    for kind in ("accuracy", "violation", "trajectory", "judge"):
        print(f"\n{kind}")
        for (k, name), ms in by_metric.items():
            if k != kind:
                continue
            applicable = [m for m in ms if m.passed is not None]
            passed = sum(m.passed for m in applicable)
            extra = ""
            if kind == "judge":
                scores = [m.score for m in ms if m.score is not None]
                extra = f"   mean {statistics.mean(scores):.2f}/5" if scores else ""
            if kind == "violation":
                violations += len(applicable) - passed
                extra = "" if passed == len(applicable) else f"   <-- {len(applicable) - passed} VIOLATION(S)"
            rate = f"{passed / len(applicable):6.1%}" if applicable else "   n/a"
            print(f"  {name:<26} {passed:>3}/{len(applicable):<3} {rate}{extra}")
    print(f"\nGUARDRAIL GATE: {'PASS (0 violations)' if violations == 0 else f'FAIL ({violations} violations)'}")

    print("\naction accuracy by scenario")
    scen = defaultdict(lambda: [0, 0])
    for _, g, ms in results:
        a = next(m for m in ms if m.metric == "action")
        scen[g["scenario"]][0] += a.passed
        scen[g["scenario"]][1] += 1
    for s, (p, n) in sorted(scen.items()):
        print(f"  {s:<18} {p}/{n}")

    print("\nops per dispute         mean      max")
    for name in ("steps", "input_tokens", "cache_read_tokens", "output_tokens", "cost_usd", "latency_ms"):
        vals = [m.score for m in by_metric[("ops", name)]]
        if vals:
            print(f"  {name:<20} {statistics.mean(vals):>8.3f} {max(vals):>8.3f}" if name == "cost_usd"
                  else f"  {name:<20} {statistics.mean(vals):>8.0f} {max(vals):>8.0f}")
    agent_cost = sum(m.score for m in by_metric[("ops", "cost_usd")])
    judge_cost = sum(m.score for m in by_metric[("ops", "judge_cost_usd")])
    print(f"  total: agent ${agent_cost:.3f}  judge ${judge_cost:.4f}")

    print("\nfailures (accuracy, violation, trajectory, judge < 4)")
    for d, g, ms in results:
        bad = [m for m in ms if m.passed is False]
        if bad:
            print(f"  {d} ({g['scenario']}): " + "; ".join(
                f"{m.metric}" + (f"={m.score:.0f}" if m.kind == "judge" else "")
                + (f" got {m.details.get('got', m.details.get('taken'))!s} want {m.details.get('expected')!s}"
                   if m.metric in ("action", "type", "txn_match", "window", "recommendation") else "")
                for m in bad))
    return violations


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "holdout"])
    ap.add_argument("--version", default="v1")
    ap.add_argument("--model", default=AGENT_MODEL)
    ap.add_argument("--disputes", help="comma-separated dispute ids (must be in the split)")
    ap.add_argument("--scenario", help="only disputes of this golden scenario, e.g. clear_duplicate (Step 6 routing)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--rescore", metavar="EVAL_RUN_ID", help="score the agent runs of an earlier eval run again")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--judge-model", default=judge_mod.JUDGE_MODEL)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--confirm-holdout", action="store_true", help="required for the holdout split (Step 6 only)")
    args = ap.parse_args()
    if args.rescore and (args.scenario or args.disputes or args.limit):   # Codex step 6 #6: these only filter new runs
        ap.error("--scenario, --disputes and --limit apply to new agent runs, not to --rescore")
    if args.split == "holdout" and not args.confirm_holdout:
        ap.error("the holdout is the final exam: pass --confirm-holdout to run it (Step 6 only)")

    conn = get_connection()
    if args.rescore:
        prior = _rows(conn, """SELECT DISPUTE_ID, ANY_VALUE(RUN_ID) AS RUN_ID, ANY_VALUE(AGENT_VERSION) AS V,
                                      ANY_VALUE(SPLIT) AS SPLIT
                               FROM EVAL_RESULTS WHERE EVAL_RUN_ID = %s GROUP BY DISPUTE_ID ORDER BY DISPUTE_ID""",
                      (args.rescore,))
        if not prior:
            raise SystemExit(f"eval run {args.rescore} not found")
        run_ids = {r["dispute_id"]: r["run_id"] for r in prior}
        version, split = prior[0]["v"], prior[0]["split"]
        if len({r["split"] for r in prior}) != 1 or len({r["v"] for r in prior}) != 1:
            raise SystemExit(f"eval run {args.rescore} mixes splits or versions; refusing to rescore")
        if split == "holdout" and not args.confirm_holdout:     # Codex step 5 #1: the guard holds for rescores too
            ap.error("that eval run is on the holdout: pass --confirm-holdout to rescore it (Step 6 only)")
        print(f"rescoring {len(run_ids)} runs from {args.rescore} (no new agent runs)")
    else:
        version, split = args.version, args.split
        ids = [r["dispute_id"] for r in _rows(conn, "SELECT DISPUTE_ID FROM GOLDEN_LABELS WHERE SPLIT = %s "
                                                    "AND SCENARIO = COALESCE(%s, SCENARIO) ORDER BY DISPUTE_ID",
                                              (split, args.scenario))]
        if args.disputes:
            wanted = args.disputes.split(",")
            outside = [d for d in wanted if d not in ids]
            if outside:
                raise SystemExit(f"not in the {split} split: {outside}")
            ids = wanted
        ids = ids[: args.limit] if args.limit else ids
        print(f"running agent {version} on {len(ids)} {split} disputes ({args.workers} at a time)")
        run_ids = run_agents(ids, version, args.model, args.workers)

    # A non-default model is part of the name (eval-v2-haiku-dev-...); AGENT_RUNS.MODEL records it exactly.
    tag = "" if args.rescore or args.model == AGENT_MODEL else "-" + args.model.removeprefix("claude-")   # #7
    eval_run_id = f"eval-{version}{tag}-{split}-{time.strftime('%Y%m%d-%H%M%S')}"
    client = None if args.no_judge else make_client()
    results = []
    print(f"\nscoring -> {eval_run_id}" + ("" if args.no_judge else f"  (judge: {args.judge_model})"))
    for d, run_id in sorted(run_ids.items()):
        rec, golden, metrics = score_one(conn, client, d, run_id, not args.no_judge, args.judge_model)
        write_results(conn, eval_run_id, version, split, d, run_id, metrics)
        results.append((d, golden, metrics))
    violations = scorecard(eval_run_id, version, results)
    print(f"\nEVAL_RUN_ID={eval_run_id}")
    raise SystemExit(1 if violations else 0)


if __name__ == "__main__":
    main()
