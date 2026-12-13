| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [.mcp.json](/Users/suhitagoswami/Card%20Dispute%20agent/.mcp.json:4) | The command and script paths are relative. Starting the MCP client from another working directory can make it fail to find the project’s `.venv` or `policy_mcp_server.py`, despite the server resolving the key path against `ROOT`. | Use paths anchored to the project directory, or configure the client’s working directory explicitly. |
| 2 | low | [tests/test_policy_mcp_server.py](/Users/suhitagoswami/Card%20Dispute%20agent/tests/test_policy_mcp_server.py:14) | `FakeConn.closed` is a class attribute, so closing one fake connection marks every instance closed. The reconnect test checks that the stale connection closed, but cannot detect accidentally closing the replacement. The tests also don’t exercise concurrent calls or check that server startup and tool calls keep stdout clear for stdio. | Make `closed` an instance attribute; add focused checks for concurrent calls, stdout, and launch from a different working directory. |

### Looks good

- The server exposes only `search_policy`, marks it read-only, validates query length and `k`, and returns the expected result shape.
- `_search` serializes access to the shared connection and retries once after a Snowflake error on a reused connection.
- Tool errors sent to clients are generic; the tests check that injected user and path strings aren’t included.
- The dependency pin is `mcp==2.3.0`.
- The offline test file passes: **11 passed**. The default pytest capture mode couldn’t start because the read-only environment had no usable temporary directory; rerunning with capture disabled succeeded.

## Triage (Claude)

- **1 rejected:** relative paths are deliberate. An absolute path would commit the Mac username. The command works from the
  repo root, and the README gives an absolute-path command for use from other folders.
- **2 partly fixed:** `self.closed = True` sets an instance attribute, so the shared-state claim is wrong, but the test now
  also asserts the replacement connection stays open. Added tests for concurrent calls (confirmed to fail without the lock)
  and for clean stdout from a real process started in another folder.
