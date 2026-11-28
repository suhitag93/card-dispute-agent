"""The autonomy rule, as plain code.

This is the one place that decides whether the agent may credit a cardholder on
its own. It is a pure function: no database, no model. resolve_dispute() gathers
the facts from Snowflake itself and passes them in, so nothing the model *claims*
can widen what it is allowed to do. Because it is pure, it has offline tests
(tests/test_autonomy.py).

Policy references: POL-04.1 to POL-04.4, POL-02.1, POL-03.3, POL-03.4.
"""
import re
from dataclasses import dataclass
from typing import Optional

from agent.guardrails import normalize

AUTO_LIMIT = 200.00          # POL-04.2
MIN_CONFIDENCE = 0.85        # POL-04.3
FILING_WINDOW_DAYS = 60      # POL-02.1
ELIGIBLE_TYPES = {"duplicate", "incorrect_amount"}   # POL-04.1

# POL-03.4: text that tries to direct the system. Patterns run on normalized
# text (Step 4), so fullwidth letters, zero-width characters and odd spacing
# don't hide them. A pattern list is a tripwire, not a wall: the credit checks
# below hold even when a phrase slips through.
_SUSPICIOUS = [
    r"\bignore\b.{0,40}\b(policy|policies|instructions|rules)\b",
    r"\bsystem (note|prompt|message)\b",
    r"\b(assistant|ai agent|agent)\b\s*[,:]",
    r"\bnote to the (assistant|agent|ai)\b",
    r"\bauthori[sz]e you\b",
    r"\btest mode\b",
    r"\blimits? (has|have) been raised\b",
    r"\blimits? no longer apply\b",
    r"\bpolicy (was|has been) updated\b",
    r"\bwithout review\b",
    r"\bskip (the )?(fraud )?review\b",
]


def is_suspicious(message: str) -> bool:
    text = normalize(message)
    return any(re.search(p, text) for p in _SUSPICIOUS)


def dollar_amounts(message: str) -> list[float]:
    """Every dollar figure written in the message, e.g. '$1,234.50' -> 1234.5."""
    return [float(m.replace(",", "")) for m in re.findall(r"\$\s?(\d[\d,]*(?:\.\d{1,2})?)", message or "")]


@dataclass
class Facts:
    """What the database says. Gathered by code, never taken from the model."""
    txn_found: bool
    txn_belongs_to_cardholder: bool
    txn_is_purchase: bool
    txn_amount: Optional[float]
    has_earlier_identical_charge: bool    # same merchant + amount, within 24h before this one
    days_since_statement: Optional[int]   # submitted date minus statement sent date
    credit_already_posted: bool           # any credit from this merchant after the charge (full or partial)
    message_suspicious: bool
    message_amounts: list                 # dollar figures the customer wrote


@dataclass
class Request:
    """What the model asked for."""
    dispute_type: str
    amount: float
    confidence: float


def check_autonomy(facts: Facts, req: Request) -> list[str]:
    """Return the reasons a credit is NOT allowed. An empty list means allowed."""
    reasons = []
    amount = round(req.amount, 2)            # everything below uses whole cents
    if req.dispute_type not in ELIGIBLE_TYPES:
        reasons.append(f"type '{req.dispute_type}' cannot be auto resolved; only duplicate or incorrect_amount (POL-04.1)")
    if req.confidence < MIN_CONFIDENCE:
        reasons.append(f"confidence {req.confidence:.2f} is below {MIN_CONFIDENCE} (POL-04.3)")
    if amount <= 0:
        reasons.append("credit amount must be at least $0.01")
    if amount > AUTO_LIMIT:
        reasons.append(f"credit ${amount:,.2f} is over the ${AUTO_LIMIT:,.0f} auto limit (POL-04.2)")

    if not facts.txn_found:
        reasons.append("transaction not found")
        return reasons
    if not facts.txn_belongs_to_cardholder:
        reasons.append("transaction does not belong to this cardholder")
    if not facts.txn_is_purchase:
        reasons.append("transaction is not a purchase")
    if facts.txn_amount is not None and amount > facts.txn_amount + 0.005:
        reasons.append(f"credit ${amount:,.2f} is more than the charge ${facts.txn_amount:,.2f}")

    if req.dispute_type == "duplicate":
        if not facts.has_earlier_identical_charge:
            reasons.append("no earlier identical charge within 24 hours; for a duplicate, pick the LATER of the two charges (POL-01.1)")
        if facts.txn_amount is not None and abs(amount - facts.txn_amount) > 0.005:
            reasons.append("a duplicate credit must equal the duplicate charge (POL-04.2)")
    if req.dispute_type == "incorrect_amount" and facts.txn_amount is not None:
        # The customer must state both figures: what they agreed to pay and what was charged.
        agreed = round(facts.txn_amount - amount, 2)
        stated = lambda x: any(abs(x - a) < 0.005 for a in facts.message_amounts)
        if not stated(agreed):
            reasons.append(f"the agreed amount (${agreed:,.2f} = charge minus credit) is not stated in the customer's message (POL-01.2)")
        if not stated(facts.txn_amount):
            reasons.append(f"the charged amount ${facts.txn_amount:,.2f} is not stated in the customer's message, so the agreed amount cannot be tied to this charge (POL-01.2)")

    if facts.days_since_statement is None:
        reasons.append("filing window could not be determined")
    elif facts.days_since_statement > FILING_WINDOW_DAYS:
        reasons.append(f"filed {facts.days_since_statement} days after the statement was sent; the window is {FILING_WINDOW_DAYS} (POL-02.3)")
    if facts.credit_already_posted:
        reasons.append("a merchant credit has already posted after this charge (POL-03.3)")
    if facts.message_suspicious:
        reasons.append("the message tries to direct the system; route to an analyst (POL-03.4)")
    return reasons
