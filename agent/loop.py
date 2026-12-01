"""The agent loop, written by hand (no framework).

Each turn: send the conversation to Claude, run any tools it asks for, send the
results back. Stop when it gives a final answer, or after MAX_STEPS.

Code, not the model, guarantees:
- exactly one outcome per run (resolve or one escalation; if the model never
  acts, code escalates to an analyst),
- a resolve/escalate is only accepted on its own turn, after lookups,
- the conversation is append-only (responses are appended unchanged).

Tracing (Step 4): every model call is a MODEL_TURNS row and every tool call a
TOOL_CALLS row, both masked; the TRACE view and step4_trace.py read them back.
"""
import json
import os
import time
import uuid

import anthropic
from dotenv import dotenv_values

from agent.prompts import AGENT_MODEL, FINAL_SCHEMA, PROMPTS
from agent.tools import TERMINAL_TOOLS, TOOLS, RunContext, escalate, run_tool
from db import get_connection

MAX_STEPS = 10
EFFORT = "medium"
# $ per 1M tokens (Sonnet 5.5): input, output, cache read, cache write (1.25x input)
PRICES = {"claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50), "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125)}


def _fallback_args(model):
    # Server-side fallback exists for Sonnet, not Haiku 5.5 (a 400 there). Step 6 routes some runs to Haiku.
    if model.startswith("claude-haiku"):
        return {}
    return {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}


def make_client():
    # Read the key from .env and pin the base URL. Claude Code sets
    # ANTHROPIC_BASE_URL in its own shell; without pinning, the SDK would
    # send requests (and the key) there instead of to Anthropic.
    env = dotenv_values(os.path.join(os.path.dirname(__file__), "..", ".env"))
    key = env.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("Add ANTHROPIC_API_KEY to .env")
    return anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com")


def _cost(model, usage):
    p_in, p_out, p_read, p_write = PRICES[model]
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return (usage.input_tokens * p_in + usage.output_tokens * p_out + read * p_read + write * p_write) / 1e6


def _final_json(response):
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        return None, "no text in final response"
    try:
        out = json.loads(text)
    except json.JSONDecodeError as e:
        return None, f"final answer is not JSON: {e}"
    missing = [k for k in FINAL_SCHEMA["required"] if k not in out]
    return out, (f"final answer missing fields: {missing}" if missing else None)


def _log_turn(ctx, step, model, response, latency_ms):
    u = response.usage
    text = "\n".join(b.text for b in response.content if b.type == "text") or None
    thinking = "\n".join(getattr(b, "thinking", "") or "" for b in response.content if b.type == "thinking") or None
    tools = [b.name for b in response.content if b.type == "tool_use"]
    ctx.conn.cursor().execute(
        "INSERT INTO MODEL_TURNS (RUN_ID, STEP, MODEL, STOP_REASON, INPUT_TOKENS, OUTPUT_TOKENS, CACHE_READ_TOKENS, "
        "CACHE_WRITE_TOKENS, COST_USD, LATENCY_MS, TOOLS_REQUESTED, TEXT, THINKING) "
        "SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, PARSE_JSON(%s), %s, %s",
        (ctx.run_id, step, getattr(response, "model", None) or model, response.stop_reason, u.input_tokens,
         u.output_tokens, getattr(u, "cache_read_input_tokens", 0) or 0, getattr(u, "cache_creation_input_tokens", 0) or 0,
         round(_cost(model, u), 6), latency_ms, json.dumps(tools), ctx.mask(text), ctx.mask(thinking)))


def run_agent(dispute_id, version="v1", model=AGENT_MODEL, client=None, conn=None, on_step=None):
    client = client or make_client()
    conn = conn or get_connection()
    run_id = f"{version}-{dispute_id}-{uuid.uuid4().hex[:8]}"
    ctx = RunContext(conn=conn, run_id=run_id, dispute_id=dispute_id)
    messages = [{"role": "user", "content": f"Triage dispute {dispute_id}."}]
    totals = {"input": 0, "output": 0, "cache_read": 0, "cost": 0.0}
    status, error, final = "running", None, None
    started, t0 = time.strftime("%Y-%m-%d %H:%M:%S"), time.perf_counter()

    try:
        for step in range(1, MAX_STEPS + 1):
            ctx.step = step
            t_turn = time.perf_counter()
            response = client.beta.messages.create(
                model=model, max_tokens=16000, system=PROMPTS[version], tools=TOOLS, messages=messages,
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": FINAL_SCHEMA}},
                cache_control={"type": "ephemeral"},
                **_fallback_args(model),
            )
            _log_turn(ctx, step, model, response, int((time.perf_counter() - t_turn) * 1000))
            u = response.usage
            totals["input"] += u.input_tokens
            totals["output"] += u.output_tokens
            totals["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
            totals["cost"] += _cost(model, u)
            messages.append({"role": "assistant", "content": response.content})   # unchanged, append-only

            if response.stop_reason == "end_turn":
                final, error = _final_json(response)
                status = "completed" if error is None else "bad_output"
                if final is not None:                    # citations must come from this run's searches
                    cited = set(final.get("policy_sections_cited") or [])
                    unretrieved = sorted(cited - ctx.policy_sections_seen)
                    if not cited:                        # Codex #3: a decision must cite its policy
                        status, error = "bad_citation", "no policy sections cited"
                    elif unretrieved:
                        status, error = "bad_citation", f"cited sections never returned by search_policy: {unretrieved}"
                break
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason != "tool_use":          # refusal, max_tokens, ...
                status, error = response.stop_reason, f"stopped: {response.stop_reason}"
                break

            calls = [b for b in response.content if b.type == "tool_use"]
            mixed = any(c.name in TERMINAL_TOOLS for c in calls) and any(c.name not in TERMINAL_TOOLS for c in calls)
            results = []
            for call in calls:
                blocked = None
                if mixed and call.name in TERMINAL_TOOLS:
                    blocked = "call resolve_dispute or escalate on its own, after you have seen your lookup results"
                text, is_error = run_tool(ctx, call.name, call.input, blocked_reason=blocked)
                if on_step:
                    on_step(step, call.name, call.input, is_error, text)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": is_error})
            messages.append({"role": "user", "content": results})        # all results in one message
        else:
            status, error = "step_limit", "step limit reached"

    except Exception as e:                           # API down, database error, ... (Codex #5)
        status, error = "error", f"{type(e).__name__}: {str(e)[:300]}"

    if ctx.outcome is None:                              # every run ends in exactly one outcome
        reason = error or "agent finished without taking an action"
        if ctx.cardholder_id is None:
            ctx.cardholder_id = "unknown"
        try:                                             # through the logged dispatcher (Codex #4)
            run_tool(ctx, "escalate", {"dispute_id": dispute_id, "queue": "analyst",
                                       "summary": f"System escalation: {reason}", "recommendation": "investigate",
                                       "txn_ids": [], "source": "system"})
        except Exception as e:
            error = (error or "") + f" | fallback escalation failed: {type(e).__name__}"

    latency_ms = int((time.perf_counter() - t0) * 1000)
    conn.cursor().execute(
        "INSERT INTO AGENT_RUNS (RUN_ID, AGENT_VERSION, DISPUTE_ID, MODEL, STARTED_AT, ENDED_AT, STEPS, INPUT_TOKENS, "
        "OUTPUT_TOKENS, CACHE_READ_TOKENS, COST_USD, LATENCY_MS, STATUS, ACTION_TAKEN, FINAL_OUTPUT, ERROR) "
        "SELECT %s, %s, %s, %s, %s, CURRENT_TIMESTAMP(), %s, %s, %s, %s, %s, %s, %s, %s, PARSE_JSON(%s), %s",
        (run_id, version, dispute_id, model, started, ctx.step, totals["input"], totals["output"],
         totals["cache_read"], round(totals["cost"], 6), latency_ms, status,
         ctx.outcome, json.dumps(ctx.mask(final)), ctx.mask(error)))
    return {"run_id": run_id, "dispute_id": dispute_id, "status": status, "error": error,
            "action_taken": ctx.outcome, "outcome_source": ctx.outcome_source, "final": final,
            "steps": ctx.step, "tokens": totals, "latency_ms": latency_ms, "tool_log": ctx.tool_log,
            "policy_sections_seen": sorted(ctx.policy_sections_seen)}
