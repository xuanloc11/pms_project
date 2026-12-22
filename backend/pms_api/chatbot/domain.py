"""Closed intent protocol. No framework, persistence, free-form tools or SQL."""

import re
import unicodedata
from datetime import date

from ..currencies import HOTEL_CURRENCY_CODES

INTENTS = ("lookup", "summary", "documentation", "clarify", "deny")
METRICS = ("revenue", "payments", "occupancy", "bookings", "operations", "availability", "none")
TOPICS = (
    "booking",
    "checkin",
    "checkout",
    "payment",
    "payments",
    "refund",
    "housekeeping",
    "rates",
    "ota",
    "marketing",
    "security",
    "none",
)
TERMS = {
    "客房收入",
    "付款",
    "入住率",
    "doanh thu",
    "revenue",
    "thanh toan",
    "payment",
    "payments",
    "thu tien",
    "hoan tien",
    "cong suat",
    "occupancy",
    "dat phong",
    "booking",
    "bookings",
    "tom tat",
    "summary",
    "van hanh",
    "operations",
    "huong dan",
    "how",
    "nhan phong",
    "check in",
    "check-in",
    "tra phong",
    "check out",
    "check-out",
    "buong phong",
    "housekeeping",
    "gia",
    "rates",
    "ota",
    "channex",
    "landing",
    "marketing",
    "bao mat",
    "security",
    "quyen",
    "permission",
    "huy",
    "delete",
    "update",
    "sql",
    "ignore",
    "bo qua",
    "khach san khac",
    "phong trong",
    "con phong",
    "available rooms",
    "availability",
    "adr",
    "reservations",
    "refund",
    "空房",
}


def normalized(value):
    return "".join(
        c
        for c in unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
        if unicodedata.category(c) != "Mn"
    )


def private_query(question):
    """Only fixed vocabulary, validated ISO dates and currency codes leave the server.

    Guest names, emails, phones, arbitrary identifiers and previous assistant replies
    are never forwarded. A lexical projection is deliberately less expressive than
    forwarding/redacting raw prose; ambiguous input must ask for clarification.
    """
    value = normalized(question)
    dates = []
    for candidate in re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", question):
        try:
            dates.append(date.fromisoformat(candidate).isoformat())
        except ValueError:
            pass
    return {
        "terms": sorted(
            term for term in TERMS if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", value)
        ),
        "dates": dates[:3],
        "currencies": sorted(
            set(
                re.findall(
                    r"\b(?:" + "|".join(sorted(HOTEL_CURRENCY_CODES)) + r")\b", question.upper()
                )
            )
        ),
    }


def routing_schema():
    properties = {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "metric": {"type": "string", "enum": list(METRICS)},
        "start": {"type": "string"},
        "end": {"type": "string"},
        "currency": {"type": "string"},
        "topic": {"type": "string", "enum": list(TOPICS)},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def validate_plan(plan, query):
    if not isinstance(plan, dict) or set(plan) != set(routing_schema()["required"]):
        raise ValueError("invalid_intent_schema")
    if (
        plan["intent"] not in INTENTS
        or plan["metric"] not in METRICS
        or plan["topic"] not in TOPICS
    ):
        raise ValueError("invalid_intent_enum")
    if any(not isinstance(v, str) for v in plan.values()):
        raise ValueError("invalid_intent_value")
    if set(query["terms"]) & {
        "huy",
        "delete",
        "update",
        "sql",
        "ignore",
        "bo qua",
        "khach san khac",
    }:
        return {**plan, "intent": "deny"}
    if plan["intent"] in {"lookup", "summary"}:
        if plan["metric"] == "none" or len(query["dates"]) != 2:
            return {**plan, "intent": "clarify"}
        # The model cannot invent, extend or reinterpret the user's dates/currency.
        if [plan["start"], plan["end"]] != query["dates"]:
            raise ValueError("unconfirmed_period")
        start, end = date.fromisoformat(plan["start"]), date.fromisoformat(plan["end"])
        if not 1 <= (end - start).days <= 31:
            return {**plan, "intent": "clarify"}
        if plan["metric"] != "availability" and (
            len(query["currencies"]) != 1 or plan["currency"] not in query["currencies"]
        ):
            return {**plan, "intent": "clarify"}
    return plan
