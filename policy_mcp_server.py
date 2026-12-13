"""MCP server: policy search, usable by any MCP client (Claude Code, Claude Desktop, an IDE).

One read-only tool, search_policy, over stdio: the client starts this file as a
child process and talks to it on stdin/stdout, so there is no port and no login.

It calls the same retrieval.search the agent uses, so ranking can't drift. The
agent itself doesn't go through MCP: in-process is simpler, and its evals stay
comparable. The tools that read accounts or move money are deliberately not
exposed here: their safety checks depend on a single dispute run (RunContext).

Calls are not logged to TOOL_CALLS, which records agent runs only.
Never print() here: stdout carries the protocol. Logs go to stderr.
"""
import logging
import os
import threading
from pathlib import Path
from typing import Annotated, TypedDict

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, StringConstraints

# Never download the embedding model from inside a server: use the local cache or fail clearly.
# Must be set before fastembed is imported (retrieval imports it lazily).
os.environ["HF_HUB_OFFLINE"] = "1"

import snowflake.connector.errors as sf_errors  # noqa: E402

from agent import retrieval  # noqa: E402
from db import get_connection  # noqa: E402  (also loads .env)

ROOT = Path(__file__).resolve().parent
log = logging.getLogger("policy_mcp_server")

# The client decides which folder we start in, so a relative key path must not depend on it.
_key = os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE")
if _key:
    os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"] = str(ROOT / Path(_key).expanduser())

mcp = MCPServer(
    "dispute-policy",
    instructions="Search a card dispute policy. It is a simplified learning project inspired by "
                 "Regulation Z, not legal guidance. Cite the section ids in your answer.",
)


class PolicySection(TypedDict):
    section_id: Annotated[str, Field(description="Id to cite, e.g. POL-04.2")]
    title: str
    text: str
    score: Annotated[float, Field(description="Relevance, for ranking only. Low scores can still be returned.")]


class PolicyResults(TypedDict):
    sections: list[PolicySection]


_conn = None
_lock = threading.Lock()     # tools run in worker threads; one query at a time on one connection


def _search(query: str, k: int) -> list[dict]:
    """Search on a connection opened at first use, reconnecting once if it has gone stale."""
    global _conn
    with _lock:
        for attempt in (1, 2):
            fresh = _conn is None
            try:
                if fresh:
                    _conn = get_connection()
                return retrieval.search(_conn, query, k=k)
            except sf_errors.Error:
                stale, _conn = _conn, None
                if stale is not None:
                    try:
                        stale.close()
                    except Exception:
                        log.warning("could not close the old Snowflake connection")
                if fresh or attempt == 2:      # a brand-new connection failed: retrying won't help
                    raise


@mcp.tool(title="Search dispute policy",
          annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def search_policy(
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
                     Field(description="A short question in policy terms")],
    k: Annotated[int, Field(ge=1, le=retrieval.MAX_K, description="Number of sections to return")] = 3,
) -> PolicyResults:
    """Search the card dispute policy. Ask a short question in policy terms (for example 'duplicate charge
    auto resolution limit' or 'dispute filed after the window'), not a customer's message. Returns the best
    matching policy sections with their ids (e.g. POL-04.2) for citing. It always returns the closest
    sections, so check that they really answer the question."""
    try:
        rows = _search(query, k)
    except Exception as e:
        # Details (account, user, paths) stay in the local log; the client gets a generic message.
        log.exception("policy search failed")
        where = "Snowflake" if isinstance(e, (sf_errors.Error, RuntimeError)) else "the local embedding model"
        raise ToolError(f"Policy search is unavailable: problem with {where}. "
                        "The server's stderr log has the details.") from None
    return {"sections": [{"section_id": r["section_id"], "title": r["title"], "text": r["body"],
                          "score": r["score"]} for r in rows]}


if __name__ == "__main__":
    mcp.run()          # stdio
