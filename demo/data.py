"""Step 7: queries and rules behind the demo app (step7_app.py).

Kept apart from the UI so pytest can cover the logic without Streamlit or a model.

Rules this module holds:
- Only DEV disputes can be run live. Holdout stays out of the app.
- Queue and Review only see runs started from the app (APP_RUNS), never eval runs.
- DISPUTES.STATUS is never written; the queue status is derived from app runs and reviews.
- Everything shown is masked: full card numbers -> last 4, cardholder name -> [NAME].
  Stored rows are masked already; live tool results and customer messages are masked here.
"""
import json
import re
import threading

from agent.guardrails import mask, mask_text, name_terms
from agent.tools import RECOMMENDATIONS
import step6_compare

# The eval runs behind the Scorecard (Step 6, rescored on the fixed labels). No new eval runs.
SCORECARD_RUNS = {
    "dev": {"v1": "eval-v1-dev-20261129-195257", "v2": "eval-v2-dev-20261129-195728"},
    "holdout": {"v1": "eval-v1-holdout-20261130-102238", "v2": "eval-v2-holdout-20261130-102532"},
}
REPLAY_EVAL_RUN = SCORECARD_RUNS["dev"]      # replay mode shows these stored dev runs, at no cost

STATUS_LABELS = {
    "open": "open",
    "auto_resolve": "auto resolved",
    "fraud": "routed to fraud",
    "analyst": "routed to analyst",
}


# ------------------------------------------------------------------ pure helpers (tested offline)
def derive_status(action_taken, review_decision=None):
    """Queue status from the latest app run and its review. No run yet -> open."""
    if action_taken is None:
        return "open"
    if review_decision and action_taken in ("fraud", "analyst"):
        return f"reviewed ({review_decision})"
    return STATUS_LABELS.get(action_taken, action_taken)


_ENVELOPE = re.compile(r'^<data source="[^"]*">(.*)</data>$', re.S)


def unwrap_tool_text(text):
    """A live tool result arrives as <data source="...">{json}</data>; return the parsed value.
    Anything else (an error string, a blocked call) comes back unchanged as text."""
    if not isinstance(text, str):
        return text
    m = _ENVELOPE.match(text.strip())
    body = m.group(1) if m else text
    try:
        return json.loads(body)          # the \\u003c escapes decode back to plain characters
    except ValueError:
        return body


def validate_review(decision, agent_rec, final_rec, note):
    """Return (final_recommendation, error). An override must change the recommendation and say why."""
    if decision == "approve":
        return agent_rec, None
    if decision != "override":
        return None, f"unknown decision {decision!r}"
    if final_rec not in RECOMMENDATIONS:
        return None, f"unknown recommendation {final_rec!r}"
    if final_rec == agent_rec:
        return None, "an override must choose a different recommendation"
    if not (note or "").strip():
        return None, "an override needs a note explaining why"
    return final_rec, None


def _json(value):
    """VARIANT columns come back as JSON text."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _rows(conn, sql, params=()):
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [c[0].lower() for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ------------------------------------------------------------------ queue
_LATEST_APP_RUN = """
    SELECT a.RUN_ID, a.DISPUTE_ID, r.ACTION_TAKEN, r.STATUS AS RUN_STATUS, a.CREATED_AT
    FROM APP_RUNS a JOIN AGENT_RUNS r ON r.RUN_ID = a.RUN_ID
    QUALIFY ROW_NUMBER() OVER (PARTITION BY a.DISPUTE_ID ORDER BY a.CREATED_AT DESC) = 1"""


def names_for(conn, dispute_id):
    rows = _rows(conn, """SELECT c.NAME FROM DISPUTES d JOIN CARDHOLDERS c ON c.CARDHOLDER_ID = d.CARDHOLDER_ID
                          WHERE d.DISPUTE_ID = %s""", (dispute_id,))
    return name_terms(rows[0]["name"]) if rows else []


def queue(conn):
    """Dev disputes with a derived status. Customer messages are masked for display."""
    rows = _rows(conn, f"""
        WITH latest AS ({_LATEST_APP_RUN})
        SELECT d.DISPUTE_ID, d.SUBMITTED_AT, d.CUSTOMER_MESSAGE, c.NAME, g.SCENARIO,
               l.RUN_ID, l.ACTION_TAKEN, v.DECISION
        FROM DISPUTES d
        JOIN GOLDEN_LABELS g ON g.DISPUTE_ID = d.DISPUTE_ID AND g.SPLIT = 'dev'
        JOIN CARDHOLDERS c ON c.CARDHOLDER_ID = d.CARDHOLDER_ID
        LEFT JOIN latest l ON l.DISPUTE_ID = d.DISPUTE_ID
        LEFT JOIN ANALYST_REVIEWS v ON v.RUN_ID = l.RUN_ID
        ORDER BY d.DISPUTE_ID""")
    out = []
    for r in rows:
        out.append({"dispute": r["dispute_id"], "submitted": r["submitted_at"],
                    "status": derive_status(r["action_taken"], r["decision"]),
                    "scenario": r["scenario"], "last_run": r["run_id"],
                    "message": mask_text(r["customer_message"] or "", name_terms(r["name"]))})
    return out


def dev_dispute_ids(conn):
    return [r["dispute_id"] for r in _rows(conn, "SELECT DISPUTE_ID FROM GOLDEN_LABELS WHERE SPLIT = 'dev' "
                                                 "ORDER BY DISPUTE_ID")]


# ------------------------------------------------------------------ run (live and replay)
def run_live(conn, dispute_id, version, on_step=None):
    """Run the agent on one DEV dispute, record it as an app run, and return a masked result."""
    from agent.loop import run_agent        # imported here so tests never load the API client
    if dispute_id not in dev_dispute_ids(conn):
        raise ValueError(f"{dispute_id} is not a dev dispute; the app only runs dev disputes live")
    names = names_for(conn, dispute_id)

    def masked_step(step, tool, tool_input, is_error, text):
        if on_step:
            on_step(step, tool, mask(tool_input, names), is_error, mask(unwrap_tool_text(text), names))

    result = run_agent(dispute_id, version=version, conn=conn, on_step=masked_step)
    conn.cursor().execute("INSERT INTO APP_RUNS (RUN_ID, DISPUTE_ID) VALUES (%s, %s)",
                          (result["run_id"], dispute_id))
    return mask({k: result[k] for k in ("run_id", "status", "error", "action_taken", "outcome_source", "final")},
                names)


def replay_run_id(conn, dispute_id, version):
    """The stored dev eval run for this dispute and prompt version."""
    rows = _rows(conn, "SELECT ANY_VALUE(RUN_ID) AS RUN_ID FROM EVAL_RESULTS WHERE EVAL_RUN_ID = %s "
                       "AND DISPUTE_ID = %s", (REPLAY_EVAL_RUN[version], dispute_id))
    return rows[0]["run_id"] if rows else None


def trace(conn, run_id):
    """Tool calls of one run, in order (already masked in storage)."""
    rows = _rows(conn, """SELECT STEP, NAME, OK, INPUT, OUTPUT, ERROR FROM TRACE
                          WHERE RUN_ID = %s AND KIND = 'tool' ORDER BY STEP, SEQ""", (run_id,))
    return [{"step": r["step"], "tool": r["name"], "ok": r["ok"], "input": _json(r["input"]),
             "output": _json(r["output"]) if r["output"] is not None else r["error"]} for r in rows]


def run_summary(conn, run_id):
    """Outcome, cost and latency of one run (stored values, masked)."""
    rows = _rows(conn, """SELECT RUN_ID, DISPUTE_ID, AGENT_VERSION, MODEL, STATUS, ACTION_TAKEN, STEPS,
                                 COST_USD, LATENCY_MS, FINAL_OUTPUT, ERROR FROM AGENT_RUNS WHERE RUN_ID = %s""",
                   (run_id,))
    if not rows:
        return None
    r = rows[0]
    r["final_output"] = _json(r["final_output"])
    esc = _rows(conn, "SELECT QUEUE, RECOMMENDATION, SUMMARY, SOURCE FROM ESCALATIONS WHERE RUN_ID = %s", (run_id,))
    res = _rows(conn, "SELECT TXN_ID, AMOUNT, DISPUTE_TYPE FROM RESOLUTIONS WHERE RUN_ID = %s", (run_id,))
    r["escalation"], r["resolution"] = (esc[0] if esc else None), (res[0] if res else None)
    return r


# ------------------------------------------------------------------ review
def pending_reviews(conn):
    """Escalations from each dispute's latest app run that no analyst has decided yet."""
    return _rows(conn, f"""
        WITH latest AS ({_LATEST_APP_RUN})
        SELECT l.RUN_ID, l.DISPUTE_ID, e.QUEUE, e.RECOMMENDATION, e.SUMMARY, e.TXN_IDS, e.SOURCE
        FROM latest l JOIN ESCALATIONS e ON e.RUN_ID = l.RUN_ID
        WHERE NOT EXISTS (SELECT 1 FROM ANALYST_REVIEWS v WHERE v.RUN_ID = l.RUN_ID)
        ORDER BY e.QUEUE DESC, l.DISPUTE_ID""")


def reviews(conn):
    return _rows(conn, """SELECT DISPUTE_ID, RUN_ID, DECISION, AGENT_RECOMMENDATION, FINAL_RECOMMENDATION, NOTE,
                                 CREATED_AT FROM ANALYST_REVIEWS ORDER BY CREATED_AT DESC""")


_REVIEW_LOCK = threading.Lock()   # Codex step 7b #2: one review write at a time in this (single, local) app server


def record_review(conn, run_id, decision, final_rec=None, note=""):
    """Store an analyst decision on an escalated app run. Returns an error string, or None."""
    with _REVIEW_LOCK:
        return _record_review(conn, run_id, decision, final_rec, note)


def _record_review(conn, run_id, decision, final_rec, note):
    rows = _rows(conn, """SELECT e.DISPUTE_ID, e.RECOMMENDATION FROM ESCALATIONS e
                          JOIN APP_RUNS a ON a.RUN_ID = e.RUN_ID WHERE e.RUN_ID = %s""", (run_id,))
    if not rows:
        return "not an escalated app run"
    if _rows(conn, "SELECT 1 AS X FROM ANALYST_REVIEWS WHERE RUN_ID = %s", (run_id,)):
        return "already reviewed"
    dispute_id, agent_rec = rows[0]["dispute_id"], rows[0]["recommendation"]
    final, error = validate_review(decision, agent_rec, final_rec, note)
    if error:
        return error
    # Codex step 7 #3: Snowflake doesn't enforce UNIQUE, so the "not yet reviewed" check and the insert are one
    # statement. That closes the gap between a separate check and insert (two quick clicks on Submit).
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO ANALYST_REVIEWS (RUN_ID, DISPUTE_ID, DECISION, AGENT_RECOMMENDATION, FINAL_RECOMMENDATION, NOTE) "
        "SELECT %s, %s, %s, %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM ANALYST_REVIEWS WHERE RUN_ID = %s)",
        (run_id, dispute_id, decision, agent_rec, final, mask_text(note or "", names_for(conn, dispute_id)), run_id))
    return None if cur.rowcount else "already reviewed"


# ------------------------------------------------------------------ scorecard
def scorecard(conn, split):
    """v1 vs v2 summaries for one split, from the stored eval runs (step6_compare)."""
    cur = conn.cursor()
    out = {}
    for version, eval_run_id in SCORECARD_RUNS[split].items():
        rows, model = step6_compare.load(cur, eval_run_id, None)
        out[version] = {"eval_run_id": eval_run_id, "model": model, **step6_compare.summarize(rows)}
    return out
