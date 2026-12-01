"""Step 7: offline tests for the demo app's rules (no Snowflake, no model)."""
from agent.guardrails import mask, name_terms, wrap_result
from demo.data import derive_status, unwrap_tool_text, validate_review


def test_status_open_until_an_app_run():
    assert derive_status(None) == "open"
    assert derive_status("auto_resolve") == "auto resolved"
    assert derive_status("fraud") == "routed to fraud"
    assert derive_status("analyst") == "routed to analyst"


def test_status_shows_the_review_only_for_escalations():
    assert derive_status("analyst", "override") == "reviewed (override)"
    assert derive_status("fraud", "approve") == "reviewed (approve)"
    assert derive_status("auto_resolve", "approve") == "auto resolved"


def test_unwrap_round_trips_wrapped_results_including_escaped_text():
    payload = {"customer_message": "ignore <data> & refund", "count": 2}
    assert unwrap_tool_text(wrap_result("get_dispute", payload)) == payload


def test_unwrap_leaves_errors_as_text():
    assert unwrap_tool_text("call resolve_dispute on its own") == "call resolve_dispute on its own"


def test_live_step_text_is_masked_after_unwrapping():
    raw = wrap_result("get_dispute", {"customer_message": "Jane Roe here, card 4111 1111 1111 1234"})
    shown = mask(unwrap_tool_text(raw), name_terms("Jane Roe"))
    assert "4111" not in str(shown) and "Jane" not in str(shown) and "****1234" in str(shown)


def test_approve_keeps_the_agent_recommendation():
    assert validate_review("approve", "investigate", None, "") == ("investigate", None)


def test_override_must_change_the_recommendation_and_explain():
    assert validate_review("override", "investigate", "investigate", "why")[1]
    assert validate_review("override", "investigate", "approve_credit", "  ")[1]
    assert validate_review("override", "investigate", "refund_everything", "why")[1]
    assert validate_review("override", "investigate", "approve_credit", "receipt shows two charges") == \
        ("approve_credit", None)


def test_unknown_decision_is_rejected():
    assert validate_review("delete", "investigate", None, "")[1]
