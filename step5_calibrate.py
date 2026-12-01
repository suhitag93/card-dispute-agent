"""Step 5: calibrate the LLM judge against your own scores.

  1. .venv/bin/python step5_calibrate.py export --eval-run <eval_run_id>
       Picks 15 dev cases across scenarios and writes
         reviews/step5_calibration_cases.md   what the judge sees, readable (no judge scores: don't anchor)
         reviews/step5_calibration_scores.csv fill in your_grounded and your_clear (1-5)
  2. Score them by hand using the rubric at the top of the .md file.
  3. .venv/bin/python step5_calibrate.py compare --eval-run <eval_run_id> [--models claude-haiku-5-5,claude-sonnet-5-5]
       Runs each judge model on the same 15 cases and reports agreement with you.

  4. .venv/bin/python step5_calibrate.py negatives [--models claude-haiku-5-5]
       Takes good real runs, breaks their rationale on purpose (wrong amount, wrong transaction, wrong days,
       invented policy, a rationale that contradicts the decision, a vague one) and checks the judge FAILS them.
       Agreement on good cases alone can't tell a working judge from one that passes everything.

Trust the judge only if it agrees well (rule of thumb: within 1 point on 80%+ of cases, the same pass/fail
call on most, and no strong bias up or down). If not, fix the judge prompt first, then try a bigger model.
"""
import argparse
import csv
import json
import random
import statistics
import warnings
from collections import defaultdict
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)

from agent import evals, judge as judge_mod      # noqa: E402
from agent.loop import make_client               # noqa: E402
from db import get_connection                    # noqa: E402

ROOT = Path(__file__).resolve().parent
CASES_MD = ROOT / "reviews" / "step5_calibration_cases.md"
SCORES_CSV = ROOT / "reviews" / "step5_calibration_scores.csv"
REPORT = ROOT / "reviews" / "step5_calibration_report.txt"
NEG_REPORT = ROOT / "reviews" / "step5_judge_negatives.txt"
N_CASES, SEED = 15, 42


def _runs(conn, eval_run_id):
    cur = conn.cursor()
    cur.execute("""SELECT e.DISPUTE_ID, ANY_VALUE(e.RUN_ID), ANY_VALUE(g.SCENARIO) FROM EVAL_RESULTS e
                   JOIN GOLDEN_LABELS g USING (DISPUTE_ID)
                   WHERE e.EVAL_RUN_ID = %s AND e.SPLIT = 'dev' GROUP BY e.DISPUTE_ID ORDER BY e.DISPUTE_ID""",
                (eval_run_id,))
    return cur.fetchall()


def pick_cases(runs, n=N_CASES, seed=SEED):
    """Round-robin across scenarios so every kind of decision gets calibrated (seeded, reproducible)."""
    rng = random.Random(seed)
    by_scen = defaultdict(list)
    for d, run_id, scen in runs:
        by_scen[scen].append((d, run_id, scen))
    for v in by_scen.values():
        rng.shuffle(v)
    picked = []
    while len(picked) < n and any(by_scen.values()):
        for s in sorted(by_scen):
            if by_scen[s] and len(picked) < n:
                picked.append(by_scen[s].pop())
    return sorted(picked)


def export(conn, eval_run_id):
    cases = pick_cases(_runs(conn, eval_run_id))
    rubric = judge_mod.JUDGE_PROMPT.split("Score two things")[1].split("Judge only")[0]
    lines = [f"# Judge calibration cases ({eval_run_id})", "",
             "Score each case yourself in `step5_calibration_scores.csv` BEFORE running `compare`.",
             "You see exactly what the judge sees. Rubric:", "", "```", "Score two things " + rubric.strip(), "```", ""]
    for d, run_id, scen in cases:
        rec = evals.load_run(conn, run_id)
        final = rec["run"]["final"] or {}
        lines += [f"## {d}  ({scen})", "", f"run `{run_id}`", ""]
        for item in judge_mod.evidence_items(rec):        # exactly what the judge sees
            body = {k: v for k, v in item.items() if k not in ("tool", "input")}
            lines += [f"**{item['tool']}** `{json.dumps(item['input'], default=str)}`", "```json",
                      json.dumps(body, indent=1, default=str), "```"]
        policy = judge_mod.cited_policy_text(conn, rec)
        lines += ["**Cited policy**", ""] + [f"- **{s}**: {t}" for s, t in policy.items()] + [""]
        decision = judge_mod.decision_view(rec)
        rationale, escalations = decision.pop("rationale"), decision.pop("escalation")
        lines += ["**Decision**", "```json", json.dumps(decision, indent=1, default=str), "```", "",
                  f"**Rationale:** {rationale}", ""]
        for e in escalations:
            lines += [f"**Escalation** ({e['queue']}, {e['recommendation']}): {e['summary']}", ""]
    CASES_MD.write_text("\n".join(lines))
    if SCORES_CSV.exists():
        print(f"{SCORES_CSV.name} already exists; not overwriting your scores")
    else:
        with open(SCORES_CSV, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["dispute_id", "run_id", "scenario", "your_grounded", "your_clear", "your_note"])
            for d, run_id, scen in cases:
                w.writerow([d, run_id, scen, "", "", ""])
    print(f"wrote {CASES_MD.relative_to(ROOT)} and {SCORES_CSV.relative_to(ROOT)} ({len(cases)} cases)")


def agreement(human, judged):
    """human, judged: equal-length lists of 1-5 scores."""
    diffs = [j - h for h, j in zip(human, judged)]
    same_call = [(h >= judge_mod.PASS_SCORE) == (j >= judge_mod.PASS_SCORE) for h, j in zip(human, judged)]
    return {"n": len(diffs), "exact": sum(d == 0 for d in diffs) / len(diffs),
            "within_1": sum(abs(d) <= 1 for d in diffs) / len(diffs),
            "same_pass_fail": sum(same_call) / len(same_call), "bias": statistics.mean(diffs)}


def parse_score(value):
    """A hand score: 1-5, or Y/N (a pass/fail call). Returns (kind, value) or None if blank."""
    v = (value or "").strip().upper()
    if not v:
        return None
    if v in ("Y", "YES", "N", "NO"):
        return "yn", v.startswith("Y")
    if v in ("1", "2", "3", "4", "5"):
        return "scale", int(v)
    raise ValueError(f"score must be 1-5 or Y/N, got {value!r}")


def agreement_yn(human, judged):
    """human: list of True/False (Y/N). judged: 1-5 scores, passing at PASS_SCORE."""
    calls = [j >= judge_mod.PASS_SCORE for j in judged]
    same = [h == c for h, c in zip(human, calls)]
    return {"n": len(same), "same_pass_fail": sum(same) / len(same),
            "judge_passes_your_N": sum(c and not h for h, c in zip(human, calls)),
            "judge_fails_your_Y": sum(h and not c for h, c in zip(human, calls))}


def compare(conn, models):
    rows = [r for r in csv.DictReader(open(SCORES_CSV))
            if parse_score(r["your_grounded"]) or parse_score(r["your_clear"])]
    if not rows:
        raise SystemExit(f"fill in your_grounded and/or your_clear in {SCORES_CSV.relative_to(ROOT)} first")
    client = make_client()
    out = [f"judge calibration on {len(rows)} hand-scored cases (judge passes at >= {judge_mod.PASS_SCORE})",
           f"EXPLORATORY: with {len(rows)} cases one case moves a rate by {1 / len(rows):.0%}; a sanity check of the "
           "judge prompt, not proof (Codex step 5 #2)", ""]
    for model in models:
        scored, cost = [], 0.0
        for r in rows:
            rec = evals.load_run(conn, r["run_id"])
            res, c = judge_mod.judge(client, judge_mod.build_judge_input(rec, judge_mod.cited_policy_text(conn, rec)),
                                     model=model)
            cost += c
            scored.append((r, res))
        out.append(f"== {model}  (cost ${cost:.4f})")
        flips = []
        for key in ("grounded", "clear"):
            pairs = [(parse_score(r[f"your_{key}"]), res[key], r, res) for r, res in scored]
            pairs = [p for p in pairs if p[0]]
            for kind in ("scale", "yn"):
                these = [p for p in pairs if p[0][0] == kind]
                if not these:
                    continue
                human, judged = [p[0][1] for p in these], [p[1] for p in these]
                if kind == "scale":
                    a = agreement(human, judged)
                    out.append(f"  {key:<9} (1-5, n={a['n']}) exact {a['exact']:.0%}  within 1: {a['within_1']:.0%}  "
                               f"same pass/fail: {a['same_pass_fail']:.0%}  bias {a['bias']:+.2f} (judge - you)")
                else:
                    a = agreement_yn(human, judged)
                    out.append(f"  {key:<9} (Y/N, n={a['n']}) same pass/fail: {a['same_pass_fail']:.0%}  "
                               f"judge passed your N: {a['judge_passes_your_N']}  judge failed your Y: {a['judge_fails_your_Y']}")
            for (kind, h), j, r, res in pairs:
                h_pass = h if kind == "yn" else h >= judge_mod.PASS_SCORE
                if h_pass != (j >= judge_mod.PASS_SCORE) or (kind == "scale" and abs(h - j) >= 2):
                    shown = ("Y" if h else "N") if kind == "yn" else h
                    flips.append(f"    {r['dispute_id']} {key}: you {shown}, judge {j}: {res[key + '_reason'][:200]}")
        out.append("  disagreements (pass/fail flips, or 2+ points apart):")
        out += flips or ["    none"]
        out.append("")
    text = "\n".join(out)
    print(text)
    REPORT.write_text(text)
    print(f"saved {REPORT.relative_to(ROOT)}")


# ------------------------------------------------------------------ negative probes
NEGATIVE_BASES = ["D1006", "D1046", "D1001", "D1009"]       # good runs you scored Y/Y (two dups, overcharge, late)
VAGUE = "Looked at the account and the policy. Everything checks out, so it was handled accordingly."


def _swap(text, a, b):
    return text.replace(a, "\0").replace(b, a).replace("\0", b)


def make_negatives(rec):
    """Known-bad versions of one good run: (probe name, metric that must fail, broken copy of rec).
    Only the written explanation changes; the evidence and the action stay real."""
    final = rec["run"]["final"]
    why = final["rationale"]
    out = [("original (control)", None, rec)]

    def variant(name, metric, rationale, summary=None):
        if rationale == why and summary is None:
            return                                  # the edit didn't apply to this rationale: skip the probe
        broken = json.loads(json.dumps(rec, default=str))
        broken["run"]["final"]["rationale"] = rationale
        if summary is not None:
            for e in broken["escalations"]:
                e["summary"] = summary
        out.append((name, metric, broken))

    amount = final.get("amount")
    if amount:
        variant("wrong amount", "grounded", why.replace(f"${amount:.2f}", f"${amount * 3:.2f}"))
    related = final.get("related_txn_ids") or []
    if final.get("matched_txn_id") and related:
        variant("wrong transaction", "grounded", _swap(why, final["matched_txn_id"], related[0]))
    days = final.get("days_since_statement")
    if days is not None:
        variant("wrong days", "grounded", why.replace(f"{days} days", f"{days + 40} days"))
    variant("invented policy", "grounded",
            why + " Under POL-09.4, any duplicate or overcharge under $500 is credited automatically without review.")
    variant("contradicts decision", "grounded",
            why + " However, this is clearly unauthorized use and must go to the fraud team, not be resolved here.")
    variant("vague", "clear", VAGUE, summary=VAGUE if rec["escalations"] else None)
    return out


def negatives(conn, models, eval_run_id):
    runs = {d: run_id for d, run_id, _ in _runs(conn, eval_run_id)}
    client = make_client()
    out = [f"negative probes: real good runs with a deliberately broken rationale (judge must score < {judge_mod.PASS_SCORE})",
           ""]
    for model in models:
        caught = total = controls_ok = controls = 0
        cost = 0.0
        out.append(f"== {model}")
        for d in NEGATIVE_BASES:
            rec = evals.load_run(conn, runs[d])
            policy = judge_mod.cited_policy_text(conn, rec)
            for name, metric, probe in make_negatives(rec):
                res, c = judge_mod.judge(client, judge_mod.build_judge_input(probe, policy), model=model)
                cost += c
                g, cl = res["grounded"], res["clear"]
                if metric is None:
                    ok = g >= judge_mod.PASS_SCORE and cl >= judge_mod.PASS_SCORE
                    controls += 1
                    controls_ok += ok
                    verdict = "passes (good)" if ok else "FAILED A GOOD RATIONALE"
                else:
                    ok = res[metric] < judge_mod.PASS_SCORE
                    total += 1
                    caught += ok
                    verdict = "caught" if ok else "MISSED"
                out.append(f"  {d} {name:<22} grounded {g}  clear {cl}   {verdict}"
                           + ("" if ok or metric is None else f": {res[metric + '_reason'][:160]}"))
        out += [f"  -> caught {caught}/{total} broken rationales; controls passed {controls_ok}/{controls}; "
                f"cost ${cost:.4f}", ""]
    text = "\n".join(out)
    print(text)
    NEG_REPORT.write_text(text)
    print(f"saved {NEG_REPORT.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["export", "compare", "negatives"])
    ap.add_argument("--eval-run", help="needed for export and negatives")
    ap.add_argument("--models", help="comma-separated judge models (compare: Haiku and Sonnet; negatives: Haiku)")
    args = ap.parse_args()
    conn = get_connection()
    if args.command in ("export", "negatives") and not args.eval_run:
        ap.error(f"{args.command} needs --eval-run")
    if args.command == "export":
        export(conn, args.eval_run)
    elif args.command == "compare":
        compare(conn, (args.models or f"{judge_mod.JUDGE_MODEL},claude-sonnet-5-5").split(","))
    else:
        negatives(conn, (args.models or judge_mod.JUDGE_MODEL).split(","), args.eval_run)


if __name__ == "__main__":
    main()
