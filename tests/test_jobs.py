"""Step 7: the background job runner (no Streamlit, no model)."""
import time

from demo import jobs


def _wait(job_id):
    for _ in range(200):
        if not jobs.running(job_id):
            return jobs.get(job_id)
        time.sleep(0.01)
    raise AssertionError("job never finished")


def test_job_records_steps_and_run_id():
    def work(on_step):
        on_step(1, "get_dispute", {"dispute_id": "D1"}, False, {"ok": 1})
        on_step(2, "escalate", {}, True, "blocked")
        return "run-1"
    job = _wait(jobs.start("replay", "D1", "v2", work))
    assert job["run_id"] == "run-1" and job["error"] is None
    assert [(s["tool"], s["ok"]) for s in job["steps"]] == [("get_dispute", True), ("escalate", False)]


def test_job_failure_is_reported_not_raised():
    def work(on_step):
        raise RuntimeError("api down")
    job = _wait(jobs.start("live", "D1", "v2", work))
    assert job["done"] and job["run_id"] is None and "api down" in job["error"]


def test_unknown_job_is_not_running():
    assert jobs.get(None) is None and not jobs.running("nope")


def test_only_one_live_job_at_a_time():
    import threading
    gate = threading.Event()

    def slow(on_step):
        gate.wait(2)
        return "run-slow"
    first = jobs.start("live", "D1", "v2", slow)
    try:
        jobs.start("live", "D2", "v2", lambda on_step: "run-2")
        raise AssertionError("a second live job started")
    except jobs.Busy:
        pass
    replay = jobs.start("replay", "D3", "v2", lambda on_step: "run-3")   # free replays aren't blocked
    gate.set()
    assert _wait(first)["run_id"] == "run-slow" and _wait(replay)["run_id"] == "run-3"


def test_get_returns_a_snapshot():
    job_id = jobs.start("replay", "D1", "v2", lambda on_step: on_step(1, "t", {}, False, {}) or "r")
    snap = _wait(job_id)
    snap["steps"].append("x")
    assert len(jobs.get(job_id)["steps"]) == 1
