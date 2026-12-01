"""Step 7: agent runs for the app, in a background thread.

Why a thread: Streamlit stops the page script on every click and starts a new one
(fast reruns). If the agent ran inside the page script, a click mid-run would abandon
a paid run halfway (no outcome stored, no APP_RUNS row). Here the run belongs to a
thread the page can't stop. The page only polls the job and draws its steps.

One job per browser session at a time (the page keeps the job id in session state),
so a double click can't start two paid runs. No Streamlit code in this module.
"""
import threading
import time
import uuid

_JOBS = {}
_LOCK = threading.Lock()


class Busy(Exception):
    """A live (paid) run is already in progress somewhere in this app."""


def start(kind, dispute_id, version, work):
    """Start work(on_step) in a thread. work returns a run_id. Returns the job id.
    Only one live job at a time across every browser tab (Codex step 7b #1): the check and the
    reservation happen under one lock, so two quick clicks or two tabs can't both start a paid run."""
    job_id = uuid.uuid4().hex
    job = {"id": job_id, "kind": kind, "dispute": dispute_id, "version": version, "steps": [],
           "done": False, "run_id": None, "error": None, "started": time.time()}

    def on_step(step, tool, tool_input, is_error, output):
        with _LOCK:
            job["steps"].append({"step": step, "tool": tool, "ok": not is_error, "input": tool_input, "output": output})

    def target():
        try:
            run_id, error = work(on_step), None
        except Exception as e:                       # shown on the page; the agent run itself logs its own errors
            run_id, error = None, f"{type(e).__name__}: {str(e)[:300]}"
        with _LOCK:
            job["run_id"], job["error"], job["done"] = run_id, error, True

    with _LOCK:
        if kind == "live" and any(j["kind"] == "live" and not j["done"] for j in _JOBS.values()):
            raise Busy("a live run is already in progress; wait for it to finish")
        _JOBS[job_id] = job
    threading.Thread(target=target, daemon=True, name=f"agent-{dispute_id}").start()
    return job_id


def get(job_id):
    """A snapshot for drawing (Codex step 7b #3): the thread keeps appending to the live job."""
    with _LOCK:
        job = _JOBS.get(job_id) if job_id else None
        return {**job, "steps": list(job["steps"])} if job else None


def remember(job_id, key, value):
    """Cache a value on the stored job (the page's outcome summary, fetched once)."""
    with _LOCK:
        if job_id in _JOBS:
            _JOBS[job_id][key] = value


def running(job_id):
    job = get(job_id)
    return job is not None and not job["done"]
