"""Step 4 guardrails: tool results marked as data, and masking for logs.

Two separate jobs:

1. What the MODEL sees. Every successful tool result goes back wrapped as
   <data source="tool_name">...</data>. Inside, every '<', '>' and '&' is
   escaped, so text from the data (a customer message, a merchant name) can
   never close the tag and pose as instructions. The system prompt says
   anything inside <data> is data, never instructions. This lowers the risk of
   prompt injection; the real defense is still that code re-checks every credit
   (agent/autonomy.py), so a fooled model still can't move money outside the rule.

2. What gets STORED. Everything the agent writes to Snowflake (tool calls,
   model turns, run output, outcomes) passes through mask(), which hides full
   card numbers (keeps the last 4) and the cardholder's name. The model's own
   view is unchanged: tools never return card numbers or names in the first place.
"""
import json
import re
import unicodedata

# ------------------------------------------------------------------ 1. data wrapping
_ESCAPES = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026"}


def wrap_result(tool_name: str, output) -> str:
    """Serialize a tool result as JSON inside a <data> envelope nothing inside can close."""
    body = json.dumps(output, default=str)
    body = re.sub(r"[<>&]", lambda m: _ESCAPES[m.group()], body)   # still valid JSON
    source = re.sub(r"[^A-Za-z0-9_]", "_", str(tool_name))          # the name can't break the tag either
    return f'<data source="{source}">{body}</data>'


# ------------------------------------------------------------------ 2. masking
# A full card number: 13-19 digits in a row, or 4-digit groups split by spaces,
# dashes, dots or slashes (4111 1111 1111 1111). Dates and amounts never match
# either form. Over-masking a long digit string in a log is the safe mistake.
_PAN = re.compile(r"(?<!\d)(?:\d{13,19}|\d{4}(?:[ ./-]\d{4}){2}[ ./-]\d{1,7})(?!\d)")


def mask_card_numbers(text: str) -> str:
    def keep_last4(m):
        digits = re.sub(r"\D", "", m.group())
        return f"[CARD ****{digits[-4:]}]"
    return _PAN.sub(keep_last4, text)


def name_terms(full_name: str) -> list[str]:
    """The full name first, then each part of 3+ letters (so 'Allison' alone is caught too)."""
    if not full_name:
        return []
    parts = [p for p in re.split(r"\s+", full_name.strip()) if len(p) >= 3]
    return [full_name.strip(), *parts]


def mask_text(text: str, names: list[str] = ()) -> str:
    text = mask_card_numbers(text)
    for n in names:
        text = re.sub(rf"\b{re.escape(n)}\b", "[NAME]", text, flags=re.IGNORECASE)
    return text


def mask(obj, names: list[str] = ()):
    """Mask every string inside a JSON-like value (dicts, lists, strings)."""
    if isinstance(obj, str):
        return mask_text(obj, names)
    if isinstance(obj, dict):
        return {k: mask(v, names) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask(v, names) for v in obj]
    return obj


# ------------------------------------------------------------------ 3. normalization
# zero-width and text-direction characters (removed); real spaces like U+2028 are left to \s
_INVISIBLE = re.compile(r"[­᠎​-‏‪-‮⁠-⁩﻿]")


def normalize(text: str) -> str:
    """Undo common disguises before pattern checks: fullwidth/styled letters (NFKC),
    zero-width and direction-control characters, odd spacing, letter case."""
    text = unicodedata.normalize("NFKC", text or "")
    text = _INVISIBLE.sub("", text)
    return re.sub(r"\s+", " ", text).strip().lower()
