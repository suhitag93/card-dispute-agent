"""Offline tests for the MCP server, through a real in-memory MCP client (no Snowflake, no model)."""
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
import snowflake.connector.errors as sf_errors
from mcp import Client

import policy_mcp_server as server

ROW = {"section_id": "POL-04.2", "doc_id": "POL-04", "title": "Limit", "body": "Up to $200.",
       "vector_score": 0.7, "keyword_score": 0.5, "score": 0.775}


class FakeConn:
    closed = False

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(server, "_conn", None)
    monkeypatch.setattr(server, "get_connection", FakeConn)


def with_search(monkeypatch, fn):
    calls = []

    def search(conn, query, k):
        calls.append((conn, query, k))
        return fn(len(calls))
    monkeypatch.setattr(server.retrieval, "search", search)
    return calls


def call(**args):
    async def go():
        async with Client(server.mcp, raise_exceptions=True) as c:
            return await c.call_tool("search_policy", args)
    return asyncio.run(go())


def test_only_one_read_only_tool_is_exposed():
    async def go():
        async with Client(server.mcp, raise_exceptions=True) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(go())
    assert [t.name for t in tools] == ["search_policy"]
    assert tools[0].annotations.read_only_hint is True
    assert tools[0].output_schema


def test_result_shape_and_default_k(monkeypatch):
    calls = with_search(monkeypatch, lambda n: [ROW])
    r = call(query="  credit limit  ")
    assert not r.is_error
    assert r.structured_content == {"sections": [{"section_id": "POL-04.2", "title": "Limit",
                                                  "text": "Up to $200.", "score": 0.775}]}
    assert calls[0][1:] == ("credit limit", 3)


@pytest.mark.parametrize("args", [{"query": ""}, {"query": "   "}, {"query": "x" * 501}, {},
                                  {"query": "ok", "k": 0}, {"query": "ok", "k": 9}])
def test_bad_input_never_reaches_search(monkeypatch, args):
    calls = with_search(monkeypatch, lambda n: [ROW])
    assert call(**args).is_error
    assert calls == []


def test_connection_is_reused_then_replaced_when_stale(monkeypatch):
    def fn(n):
        if n == 3:
            raise sf_errors.ProgrammingError("session expired")
        return [ROW]
    calls = with_search(monkeypatch, fn)
    assert not any(call(query="q").is_error for _ in range(3))
    conns = [c[0] for c in calls]                     # call 3 fails, call 4 is its retry
    assert conns[0] is conns[1] is conns[2] and conns[3] is not conns[2]
    assert conns[2].closed and not conns[3].closed


@pytest.mark.parametrize("error, where", [(sf_errors.DatabaseError("SECRET_USER at /secret/key.p8"), "Snowflake"),
                                          (ValueError("SECRET_USER at /secret/key.p8"), "embedding model")])
def test_failures_are_clear_but_leak_nothing(monkeypatch, error, where):
    def boom(n):
        raise error
    calls = with_search(monkeypatch, boom)
    r = call(query="q")
    assert r.is_error and where in r.content[0].text
    assert "secret" not in str(r).lower()
    assert len(calls) == 1                            # a brand-new connection that fails isn't retried


def test_concurrent_calls_take_turns_on_the_connection(monkeypatch):
    active, peak = 0, 0

    def slow(n):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        time.sleep(0.05)
        active -= 1
        return [ROW]
    calls = with_search(monkeypatch, slow)

    async def go():
        async with Client(server.mcp, raise_exceptions=True) as c:
            return await asyncio.gather(*(c.call_tool("search_policy", {"query": "q"}) for _ in range(4)))
    assert not any(r.is_error for r in asyncio.run(go()))
    assert peak == 1 and len({id(c[0]) for c in calls}) == 1


def test_real_process_speaks_clean_stdio_from_another_folder(tmp_path):
    """Raw stdout, not just a working client: every line the server prints must be protocol JSON."""
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    proc = subprocess.Popen([sys.executable, str(Path(server.__file__).resolve())], cwd=tmp_path, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        replies = []
        for m in msgs:
            proc.stdin.write(json.dumps(m) + "\n")
            proc.stdin.flush()
            if "id" in m:
                replies.append(json.loads(proc.stdout.readline()))
        rest, _ = proc.communicate(timeout=20)
    finally:
        proc.kill()
    assert [r["id"] for r in replies] == [1, 2]
    assert [t["name"] for t in replies[1]["result"]["tools"]] == ["search_policy"]
    assert rest == ""
