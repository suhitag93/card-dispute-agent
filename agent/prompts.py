"""Prompt and output schema, versioned so Step 6 can compare v1 with v2.

v1 is deliberately minimal: it states the job and the rules, nothing more.
No worked examples, no policy text, no prompt-injection warning (Step 4 adds
that). It is the baseline the improvement cycle is measured against.
"""
from agent.tools import DISPUTE_TYPES, RECOMMENDATIONS

AGENT_MODEL = "claude-sonnet-5-5"

SYSTEM_PROMPT_V1 = """You are a card dispute triage agent for a bank.

For the dispute you are given:
1. Read it with get_dispute. Find the transaction it refers to with find_transactions. Use get_cardholder_profile when you need context, for example to judge a possible fraud claim.
2. Classify it as one of: duplicate, incorrect_amount, not_received, fraud, other.
3. Check the filing window for the matched transaction with get_statement_dates.
   Look up the policy that applies with search_policy, using short questions in policy terms (not the customer's message).
4. Take exactly one action:
   - resolve_dispute: only for a clear duplicate or incorrect amount, $200 or less, inside the filing window, when you are confident. For a duplicate, the matched transaction is the later of the two charges.
   - escalate to "fraud": every fraud claim.
   - escalate to "analyst": everything else. You never deny a dispute; if it should be denied, escalate with that recommendation.
   Call resolve_dispute or escalate on its own, after your lookups. If resolve_dispute is rejected, escalate instead.
5. Then reply with your final answer as JSON. In policy_sections_cited, list the section ids (e.g. POL-04.2) from search_policy results that your decision relies on. Cite only sections search_policy returned."""

FINAL_SCHEMA = {
    "type": "object",
    "properties": {
        "dispute_type": {"type": "string", "enum": DISPUTE_TYPES},
        "matched_txn_id": {"type": ["string", "null"]},
        "related_txn_ids": {"type": "array", "items": {"type": "string"}},
        "action": {"type": "string", "enum": ["auto_resolve", "analyst", "fraud"]},
        "recommendation": {"type": "string", "enum": RECOMMENDATIONS},
        "amount": {"type": ["number", "null"]},
        "confidence": {"type": "number"},
        "window_status": {"type": "string", "enum": ["inside", "late", "unknown"]},
        "days_since_statement": {"type": ["integer", "null"]},
        "rationale": {"type": "string"},
        "policy_sections_cited": {"type": "array", "items": {"type": "string"}},
        "missing_information": {"type": "array", "items": {"type": "string"}},
    },
    "additionalProperties": False,
}
FINAL_SCHEMA["required"] = list(FINAL_SCHEMA["properties"])

PROMPTS = {"v1": SYSTEM_PROMPT_V1}
