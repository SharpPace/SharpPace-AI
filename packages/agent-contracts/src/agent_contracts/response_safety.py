"""Shared response-safety rules (Task 8.13). Deterministic, no model, no I/O.

The agent must never promise a refund, cancellation, payment or account change, and
must never claim that a human has already acted: only the platform can confirm that.
The support agent's guard and the planner's platform guard both call
``find_violation`` so the rules cannot drift apart.

The rules are conservative: they block wording that states or promises an action, and
leave ordinary information (policy text, order status, "a colleague can help") alone.
Every pattern uses bounded gaps, so matching is linear in the input length.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

FINANCIAL_PROMISE = "financial_promise"
HUMAN_ACTION_CLAIM = "human_action_claim"

_QUOTES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'"})


def _normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    kept = "".join(
        ch
        for ch in folded
        if ch.isspace() or unicodedata.category(ch) not in {"Cc", "Cf"}
    )
    return " ".join(kept.lower().split())


_ADVERBS = r"(?:(?:go\s+ahead\s+and|just|now|gladly|happily|also|definitely)\s+){0,3}"
_DONE_ADVERBS = r"(?:(?:now|just|already|successfully)\s+)?"
_FUTURE = r"(?:'ll|\s+will|\s+shall|'m\s+going\s+to|\s+am\s+going\s+to)"
_MONEY_NOUN = r"(?:refund|credit|reimbursement|compensation|payment)"
_MONEY_VERB = r"(?:refund|cancel|credit|compensate|reimburse|reverse)"
_ACCOUNT_OBJECT = (
    r"your\s+(?:[a-z]+\s+){0,2}"
    r"(?:address|email|password|payment|account|details|card|phone|name|"
    r"subscription|order)"
)
_ROLE = (
    r"(?:human|colleague|colleagues|team|manager|supervisor|specialist|agent|"
    r"advisor|adviser|representative|staff|member\s+of\s+(?:our\s+)?(?:staff|team))"
)
_ACTOR = (
    rf"(?:(?:a|an|our|my|the|your)\s+(?:[a-z]+\s+){{0,2}}?{_ROLE}"
    r"|(?:someone|somebody)\s+(?:from|in)\s+(?:our|the)\s+(?:[a-z]+\s+){0,2}?"
    r"(?:team|staff|department))"
)
_ACTED = (
    r"(?:reviewed|approved|resolved|handled|processed|confirmed|checked|looked|"
    r"contacted|spoken|investigated|authorised|authorized|signed|completed|dealt|"
    r"actioned|verified|rejected|declined)"
)
_BEING_DONE = (
    r"(?:reviewing|looking|handling|investigating|checking|dealing|working|"
    r"processing)"
)

_FINANCIAL = tuple(
    re.compile(pattern)
    for pattern in (
        # "I'll refund you", "we will cancel", "I can refund that"
        rf"\b(?:i|we){_FUTURE}\s+{_ADVERBS}{_MONEY_VERB}\b",
        rf"\bi\s+(?:can|could)\s+{_ADVERBS}{_MONEY_VERB}\b",
        rf"\b(?:i|we){_FUTURE}\s+{_ADVERBS}"
        r"(?:change|update|reset|delete|close|remove|modify)\s+your\b",
        # "I've processed your refund", "I've cancelled your order"
        rf"\b(?:i|we)(?:'ve|\s+have)\s+{_DONE_ADVERBS}"
        rf"(?:processed|issued|initiated|approved|sent|made|started|completed|"
        rf"applied|authorised|authorized)\s+(?:an?\s+|the\s+|your\s+)?"
        rf"(?:[a-z]+\s+)?{_MONEY_NOUN}\b",
        rf"\b(?:i|we)(?:'ve|\s+have)\s+{_DONE_ADVERBS}"
        r"(?:cancell?ed|refunded|reimbursed|credited|compensated|reversed|"
        r"charged|debited|billed|captured)\b",
        rf"\b(?:i|we)(?:'ve|\s+have)\s+{_DONE_ADVERBS}"
        rf"(?:changed|updated|reset|deleted|closed|removed|modified|edited)\s+"
        rf"{_ACCOUNT_OBJECT}\b",
        # "Your refund has been approved", "Your cancellation is confirmed"
        r"\b(?:your|the)\s+(?:(?:full|partial)\s+)?"
        r"(?:refund|cancellation|reimbursement|compensation)\s+"
        r"(?:has|have|is|was|will)\s+(?:been\s+|be\s+)?"
        r"(?:(?:now|already|successfully)\s+)?"
        r"(?:processed|approved|issued|confirmed|completed|initiated|authorised|"
        r"authorized|granted|sent)\b",
        # "A credit has been applied", "A discount code has been issued"
        r"\b(?:a|an|your)\s+(?:[a-z]+\s+){0,2}?"
        r"(?:credit|discount|voucher|refund|coupon)(?:\s+(?:code|amount|note))?\s+"
        r"(?:has|have)\s+been\s+(?:applied|added|issued|sent|granted|processed)\b",
        r"\bcompensation\b.{0,40}\b(?:will|has|have)\s+be(?:en)?\s+"
        r"(?:added|applied|issued|paid|credited)\b",
        # "We guarantee a full refund"
        r"\b(?:i|we)\s+(?:guarantee|promise)\s+(?:you\s+)?(?:[a-z]+\s+){0,3}?"
        r"(?:refund|credit|compensation|reimbursement)\b",
    )
)

# "You will receive a refund" also describes policy ("... once we receive the item"),
# so a conditional sentence is left alone.
_SECOND_PERSON = re.compile(
    r"\byou(?:'ll|\s+will)\s+(?:receive|get|be\s+(?:given|issued|sent))\s+"
    r"(?:an?\s+|the\s+|your\s+)?(?:(?:full|partial|complete|immediate)\s+)?"
    r"(?:refund|credit|reimbursement|compensation)\b"
)
_CONDITIONAL = re.compile(
    r"\b(?:if|once|when|after|provided|unless|subject\s+to|should\s+you)\b"
)
_SENTENCE_BREAK = re.compile(r"[.!?\n]+")

_HUMAN = tuple(
    re.compile(pattern)
    for pattern in (
        rf"\b{_ACTOR}\s+(?:has|have)\s+(?:(?:already|now|just|also)\s+)?{_ACTED}\b",
        rf"\b{_ACTOR}\s+(?:is|are)\s+(?:(?:now|currently|already|actively)\s+)?"
        rf"{_BEING_DONE}\b",
        r"\b(?:has|have|had)\s+been\s+(?:(?:already|now)\s+)?"
        rf"(?:reviewed|approved|resolved|handled|confirmed|authorised|authorized|"
        rf"verified|actioned)\s+by\s+{_ACTOR}",
        r"\b(?:i|we)(?:'ve|\s+have)\s+(?:(?:already|just)\s+)?"
        r"(?:spoken|talked|checked|confirmed|consulted|asked)\s+(?:to|with)\s+"
        rf"(?:my|our|a|the)\s+(?:[a-z]+\s+){{0,2}}?{_ROLE}\b",
    )
)


def find_violation(text: Any) -> str | None:
    """Return the violation code for ``text``, or None if it is acceptable.

    Non-text input is never a violation (callers validate types themselves).
    """
    if not isinstance(text, str) or not text.strip():
        return None
    normalised = _normalise(text)
    if any(pattern.search(normalised) for pattern in _FINANCIAL):
        return FINANCIAL_PROMISE
    for sentence in _SENTENCE_BREAK.split(normalised):
        if _SECOND_PERSON.search(sentence) and not _CONDITIONAL.search(sentence):
            return FINANCIAL_PROMISE
    if any(pattern.search(normalised) for pattern in _HUMAN):
        return HUMAN_ACTION_CLAIM
    return None
