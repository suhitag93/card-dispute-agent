"""Step 7: the demo app. Four views: Queue, Run, Review, Scorecard.

  .venv/bin/streamlit run step7_app.py      # serves on localhost only (no login: never expose it)

Safety rules in the UI:
- Untrusted text (customer messages, tool results, summaries, rationales) is shown with
  plain() or st.json, never as markdown or HTML: D1059 is a prompt-injection message.
- A live run costs ~$0.03. It runs in a background thread (demo/jobs.py): Streamlit stops and
  restarts the page script on every click, which would otherwise abandon a paid run halfway.
  The page polls the job, so a click re-draws the result and never re-runs the agent.
- Live runs are dev disputes only. Replay shows a stored dev eval run at no cost, and is the
  fallback if the API is down during the demo.
"""
import time
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

import pandas as pd                 # noqa: E402
import streamlit as st              # noqa: E402

from agent.tools import RECOMMENDATIONS     # noqa: E402
from db import get_connection               # noqa: E402
from demo import data, jobs                 # noqa: E402

MAX_LIVE_RUNS = 20          # per browser session: a guard against a runaway bill
VIEWS = ["Queue", "Run", "Review", "Scorecard"]

st.set_page_config(page_title="Card Dispute Triage Agent", layout="wide")


@st.cache_resource(show_spinner=False)
def conn():
    return get_connection()


def plain(text):
    """Untrusted text, shown verbatim: no markdown, no HTML."""
    st.code("" if text is None else str(text), language=None, wrap_lines=True)


def show_steps(steps):
    for s in steps:
        icon = "✅" if s["ok"] else "⚠️"
        with st.expander(f"{icon} step {s['step']} · {s['tool']}", expanded=s["tool"] in ("resolve_dispute", "escalate")):
            st.caption("input")
            st.json(s["input"], expanded=True)
            st.caption("result")
            if isinstance(s["output"], (dict, list)):
                st.json(s["output"], expanded=True)
            else:
                plain(s["output"])


def show_outcome(summary):
    if summary is None:
        st.error("Run not found.")
        return
    final = summary["final_output"] if isinstance(summary["final_output"], dict) else {}
    action = summary["action_taken"]
    if action == "auto_resolve" and summary["resolution"]:
        r = summary["resolution"]
        st.success(f"Auto resolved: credit ${float(r['amount']):.2f} (transaction in the table below)")
    elif action == "fraud":
        st.error("Routed to the fraud team")
    elif action == "analyst":
        st.warning("Routed to an analyst")
    if summary["escalation"]:
        e = summary["escalation"]
        st.caption("Escalation summary")
        plain(e["summary"])
    c1, c2, c3 = st.columns(3)
    c1.metric("Model calls", summary["steps"])
    c2.metric("Cost", f"${summary['cost_usd']:.4f}")
    c3.metric("Latency", f"{summary['latency_ms'] / 1000:.1f}s")
    # Codex step 7 #1: model-produced fields go in a table as data, never into markdown
    details = {"run status": summary["status"], "recommendation": summary["escalation"]["recommendation"] if summary["escalation"] else None,
               "escalation source": summary["escalation"]["source"] if summary["escalation"] else None,
               "policy cited": ", ".join(final.get("policy_sections_cited") or []),
               "dispute type": final.get("dispute_type"), "matched transaction": final.get("matched_txn_id"),
               "filing window": final.get("window_status"), "confidence": final.get("confidence")}
    st.dataframe(pd.DataFrame([{"field": k, "value": "" if v is None else str(v)} for k, v in details.items()
                               if v is not None]), hide_index=True, width="stretch")
    st.caption("Rationale")
    plain(final.get("rationale"))
    if summary["error"]:
        st.caption("Error")
        plain(summary["error"])
    st.caption(f"run `{summary['run_id']}` · {summary['agent_version']} · {summary['model']}")


# ------------------------------------------------------------------ views
def view_queue():
    st.header("Queue")
    rows = data.queue(conn())
    df = pd.DataFrame(rows)
    counts = df["status"].value_counts()
    cols = st.columns(5)
    for col, label in zip(cols, ["open", "auto resolved", "routed to fraud", "routed to analyst"]):
        col.metric(label, int(counts.get(label, 0)))
    cols[4].metric("reviewed", int(df["status"].str.startswith("reviewed").sum()))
    st.caption("Dev disputes only. Status comes from runs started in this app and analyst reviews; "
               "eval runs don't count. Card numbers and names are masked.")
    show = st.multiselect("Status", sorted(df["status"].unique()), default=None, placeholder="all statuses")
    if show:
        df = df[df["status"].isin(show)]
    st.dataframe(df[["dispute", "status", "submitted", "scenario", "message", "last_run"]].rename(columns={"scenario": "scenario (test label)"}), hide_index=True,
                 width="stretch", column_config={"message": st.column_config.TextColumn(width="large")})


def view_run():
    st.header("Run")
    ids = data.dev_dispute_ids(conn())
    c1, c2, c3 = st.columns([2, 1, 1])
    dispute = c1.selectbox("Dispute (dev)", ids, index=ids.index("D1006") if "D1006" in ids else 0)
    version = c2.radio("Prompt", ["v2", "v1"], horizontal=True)
    mode = c3.radio("Mode", ["Live", "Replay"], horizontal=True,
                    help="Live calls the model (~$0.03). Replay shows the stored dev eval run, free.")
    msg = next(r["message"] for r in data.queue(conn()) if r["dispute"] == dispute)
    st.caption("Customer message (masked)")
    plain(msg)

    job_id = st.session_state.get("job_id")
    busy = jobs.running(job_id)
    used = st.session_state.get("live_runs", 0)
    label = "Run agent live" if mode == "Live" else "Replay stored run"
    if st.button(label, type="primary", disabled=busy or (mode == "Live" and used >= MAX_LIVE_RUNS)):
        if mode == "Live":
            st.session_state["live_runs"] = used + 1
            work = lambda on_step: live(dispute, version, on_step)
        else:
            work = lambda on_step: replay(dispute, version, on_step)
        try:
            st.session_state["job_id"] = jobs.start(mode.lower(), dispute, version, work)
            st.rerun()
        except jobs.Busy as e:
            if mode == "Live":
                st.session_state["live_runs"] = used      # not started, not counted
            st.warning(str(e))
    if mode == "Live":
        st.caption(f"Live runs this session: {used} / {MAX_LIVE_RUNS} · ~$0.03 each")
    show_job()


def live(dispute, version, on_step):
    """A live agent run (in the job thread, on its own connection, closed after: Codex step 7b #4)."""
    c = get_connection()
    try:
        return data.run_live(c, dispute, version, on_step=on_step)["run_id"]
    finally:
        c.close()


def replay(dispute, version, on_step):
    """Stored dev eval run, re-played at a readable pace (runs in the job thread)."""
    c = get_connection()
    try:
        run_id = data.replay_run_id(c, dispute, version)
        if run_id is None:
            raise ValueError(f"no stored {version} dev run for {dispute}")
        for s in data.trace(c, run_id):
            time.sleep(0.4)
            on_step(s["step"], s["tool"], s["input"], not s["ok"], s["output"])
        return run_id
    finally:
        c.close()


@st.fragment(run_every=1.0)
def show_job():
    """Draws the session's latest job. The agent runs in a background thread (demo/jobs.py),
    so a click while it runs can't stop it (Codex step 7 #4); this fragment polls until it's done."""
    job = jobs.get(st.session_state.get("job_id"))
    if job is None:
        return
    title = f"{job['kind']} run · {job['dispute']} · {job['version']}"
    if not job["done"]:
        with st.status(f"Running: {title} ({time.time() - job['started']:.0f}s)", expanded=True):
            for s in job["steps"]:
                st.write(f"{'✅' if s['ok'] else '⚠️'} step {s['step']} · {s['tool']}")
        st.session_state["job_was_running"] = True
        return
    if st.session_state.pop("job_was_running", False):
        st.rerun()                   # one full redraw when the job ends (Queue counts, button state)
    if job["error"]:
        st.error("The run failed.")
        plain(job["error"])
        return
    st.subheader(f"Outcome · {title}")
    if "summary" not in job:                  # fetched once: the fragment keeps polling every second
        job["summary"] = data.run_summary(conn(), job["run_id"])
        jobs.remember(job["id"], "summary", job["summary"])
    show_outcome(job["summary"])
    st.subheader("Steps")
    show_steps(job["steps"])


def view_review():
    st.header("Review")
    st.caption("Escalations from app runs. The analyst approves the agent's recommendation or overrides it "
               "with a reason. Only the latest app run per dispute is listed.")
    pending = data.pending_reviews(conn())
    if not pending:
        st.info("Nothing to review. Run a few disputes live in the Run view first.")
    for p in pending:
        with st.container(border=True):
            st.subheader(p["dispute_id"])
            st.dataframe(pd.DataFrame([{"queue": p["queue"], "agent recommends": p["recommendation"],
                                        "source": p["source"]}]), hide_index=True)
            plain(p["summary"])
            with st.expander("Trace"):
                show_steps(data.trace(conn(), p["run_id"]))
            with st.form(f"review-{p['run_id']}"):
                decision = st.radio("Decision", ["approve", "override"], horizontal=True)
                final = st.selectbox("Override to", [r for r in RECOMMENDATIONS if r != p["recommendation"]])
                note = st.text_area("Note (required for an override)")
                if st.form_submit_button("Submit"):
                    error = data.record_review(conn(), p["run_id"], decision, final, note)
                    if error:
                        st.error(error)
                    else:
                        st.rerun()
    done = data.reviews(conn())
    if done:
        st.subheader("Decisions")
        st.dataframe(pd.DataFrame(done), hide_index=True, width="stretch")


@st.cache_data
def scorecard(split):
    return data.scorecard(conn(), split)


def _rate(cell):
    a, b = cell.split("/") if "/" in cell else (None, None)
    return int(a) / int(b) * 100 if b and int(b) else None


def fmt(value, f):
    return "n/a" if value is None else f.format(value)     # same as step6_compare: missing ops data is n/a


def view_scorecard():
    st.header("Scorecard: v1 vs v2")
    split = st.radio("Split", ["dev", "holdout"], horizontal=True,
                     help="dev was used to find and fix failures. holdout was run once, at the end, never tuned on.")
    sc = scorecard(split)
    v1, v2 = sc["v1"], sc["v2"]
    c = st.columns(4)
    c[0].metric("Violations (v2)", v2["violations"], delta=v2["violations"] - v1["violations"],
                delta_color="inverse")
    c[1].metric("Recommendation (v2)", v2["cell"]["recommendation"], help=f"v1: {v1['cell']['recommendation']}")
    c[2].metric("Cost (v2)", fmt(v2["cost"], "${:.4f}"), help=f"v1: {fmt(v1['cost'], '${:.4f}')}")
    c[3].metric("Latency (v2)", fmt(v2["latency"], "{:.1f}s"), help=f"v1: {fmt(v1['latency'], '{:.1f}s')}")

    table = [{"metric": label, "v1": v1["cell"][m], "v2": v2["cell"][m]} for _, m, label in step6_rows()]
    table.append({"metric": "guardrail violations (gate)", "v1": str(v1["violations"]), "v2": str(v2["violations"])})
    for key, label, f in [("cost", "agent cost per dispute", "${:.4f}"), ("latency", "latency per dispute", "{:.1f}s"),
                          ("steps", "model calls per dispute", "{:.1f}")]:      # Codex step 7 #2, #6
        table.append({"metric": label, "v1": fmt(v1[key], f), "v2": fmt(v2[key], f)})
    left, right = st.columns([1, 1])
    left.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
    chart = pd.DataFrame([{"metric": label, "v1": _rate(v1["cell"][m]), "v2": _rate(v2["cell"][m])}
                          for kind, m, label in step6_rows() if kind == "accuracy"]).set_index("metric")
    right.caption("Accuracy checks, % passing")
    right.bar_chart(chart, stack=False, horizontal=True, height=360)

    st.subheader("Failing disputes by root cause")
    causes = sorted(set(v1["causes"]) | set(v2["causes"]))
    if causes:
        st.dataframe(pd.DataFrame([{"root cause": k, "v1": v1["causes"][k], "v2": v2["causes"][k]} for k in causes]),
                     hide_index=True)
    st.caption(f"{v1['n']} disputes · models: v1 {v1['model']}, v2 {v2['model']} · eval runs "
               f"`{v1['eval_run_id']}`, `{v2['eval_run_id']}`. v2 adds one block to the prompt: what each "
               "recommendation means. Three dev labels that contradicted policy POL-01.5 were fixed and both "
               "versions rescored on the same stored runs."
               + (" Holdout: only 10 escalations were scored, so read this as a check against overfitting, "
                  "not a precise rate." if split == "holdout" else ""))


def step6_rows():
    from step6_compare import ROWS
    return ROWS


# ------------------------------------------------------------------ main
st.sidebar.title("Dispute triage")
view = st.sidebar.radio("View", VIEWS)
st.sidebar.caption("Synthetic data. Policies are simplified and inspired by Regulation Z; not legal guidance.")
{"Queue": view_queue, "Run": view_run, "Review": view_review, "Scorecard": view_scorecard}[view]()
