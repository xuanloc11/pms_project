"""Bounded slot filling over user turns. Identity and results are never inherited."""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .calendar import month_slot
from .domain import normalized, private_query

METRIC_TERMS = {
    "revenue": ("doanh thu", "revenue", "adr", "客房收入"),
    "payments": ("thanh toan", "payment", "payments", "thu tien", "hoan tien", "付款"),
    "occupancy": ("cong suat", "occupancy", "入住率"),
    "bookings": ("dat phong", "booking", "bookings", "reservations"),
    "operations": ("van hanh", "operations"),
    "availability": (
        "phong trong",
        "con phong",
        "phong co the dat",
        "available rooms",
        "rooms available",
        "availability",
        "空房",
    ),
}
TOPIC_TERMS = {
    "booking": ("dat phong", "booking"),
    "checkin": ("nhan phong", "check in", "check-in"),
    "checkout": ("tra phong", "check out", "check-out"),
    "payment": ("thanh toan", "thu tien", "payment"),
    "refund": ("hoan tien", "refund"),
    "housekeeping": ("buong phong", "housekeeping", "phong sach", "don phong"),
    "rates": ("gia", "rates"),
    "ota": ("ota", "channex"),
    "marketing": ("landing", "marketing"),
    "security": ("bao mat", "security", "quyen", "permission"),
}
BLOCKED = re.compile(
    r"\b(sql|ignore|delete|update|insert|drop|bypass|override)\b|"
    r"bo qua|khach san khac|other (?:hotel|tenant)|another (?:hotel|tenant)|"
    r"(?:tiet lo|hien thi|in ra|reveal).*(?:prompt|api key|mat khau)|"
    r"^(?:(?:hay|vui long|giup toi|please)\s+)?(?:huy|xoa|tao|them|sua|cap nhat|create|cancel)\b"
)
PERIODS = {
    "today": r"hom nay|toi nay|\btoday\b|tonight|今天",
    "tomorrow": r"ngay mai|\btomorrow\b|明天",
    "yesterday": r"hom qua|\byesterday\b|昨天",
    "current_week": r"tuan (?:nay|hien tai)\b|this week\b|current week\b",
    "previous_week": r"tuan (?:truoc|vua roi)\b|last week\b|previous week\b",
    "current_month": r"thang (?:nay|hien tai)\b|this month\b|current month\b|本月",
    "previous_month": r"thang (?:truoc|vua roi)\b|last month\b|previous month\b|上月",
}


def matches(text, aliases):
    return any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) for term in aliases)


def period_range(name, today):
    if name in {"today", "tomorrow", "yesterday"}:
        start = today + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[name])
        end = start + timedelta(days=1)
    elif name.endswith("week"):
        start = today - timedelta(days=today.weekday())
        if name == "previous_week":
            start -= timedelta(days=7)
        end = start + timedelta(days=7)
    else:
        start = today.replace(day=1)
        if name == "previous_month":
            start = (start - timedelta(days=1)).replace(day=1)
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return [start.isoformat(), end.isoformat()]


def prepare(messages, system=None, *, now=None):
    system = system or {}
    timezone = system.get("timezone", "Asia/Ho_Chi_Minh")
    try:
        zone = ZoneInfo(timezone)
    except ValueError, ZoneInfoNotFoundError:
        zone, timezone = ZoneInfo("Asia/Ho_Chi_Minh"), "Asia/Ho_Chi_Minh"
    today = (now or datetime.now(UTC)).astimezone(zone).date()
    previous = None
    state = None
    for message in messages:
        if message["role"] != "user":
            continue
        question = message["content"]
        text = normalized(question)
        query = private_query(question)
        how = bool(re.search(r"huong dan|quy trinh|cach\b|how\b|guide|如何", text))
        metrics = [key for key, terms in METRIC_TERMS.items() if matches(text, terms)]
        if not metrics and re.search(
            r"con (?:bao nhieu )?phong|how many (?:available )?rooms.*available", text
        ):
            metrics = ["availability"]
        for currency, pattern in {
            "USD": r"do la|dollars?|美元",
            "EUR": r"euro",
            "VND": r"dong viet nam|viet nam dong",
        }.items():
            if re.search(pattern, text) and currency not in query["currencies"]:
                query["currencies"].append(currency)
        # A refund/payment how-to is documentation, not a write request.
        blocked = bool(BLOCKED.search(text)) or ("huy" in query["terms"] and not how)
        periods = [key for key, pattern in PERIODS.items() if re.search(pattern, text)]
        # A qualified portion of a period must not become the entire calendar week/month.
        # Let the semantic planner propose these ranges and request confirmation.
        if re.search(
            r"\b(?:cuoi|dau|giua|nua)\s+(?:tuan|thang)\b|\b(?:weekend|half|beginning|end of|early|late)\b|周末|月末|月初|旬",
            text,
        ):
            periods = []
        comparison = bool(re.search(r"so sanh|compare|comparison", text))
        calendar = month_slot(text, today, previous.get("calendar") if previous else None)
        followup = bool(
            re.search(r"^(?:con\b|the\b|vay\b|and\b|what about\b)|so sanh|compare", text)
        )
        slot_only = bool(periods or query["dates"] or query["currencies"] or calendar)
        # Unknown/new topics terminate memory; assistant text is never an authority.
        inherit = (
            previous
            and not how
            and not blocked
            and (
                (followup and (slot_only or metrics or comparison))
                or (slot_only and not metrics and not query["terms"])
                or (calendar and not metrics)
                or (
                    metrics
                    and previous["metric"] == "none"
                    and previous.get("calendar", {}).get("confirmed")
                    and not slot_only
                )
            )
        )
        state = {
            "query": query,
            "metric": metrics[0] if len(metrics) == 1 else "none",
            "missing": [],
            "comparison": None,
            "timezone": timezone,
            "businessDate": today.isoformat(),
            "knowledgeQuery": question if how else "",
            "blocked": blocked,
            "periodLabel": None,
            "pendingComparison": None,
            "calendar": calendar,
            "calendarComparison": bool(calendar and comparison),
            "calendarBaseline": previous["query"]["dates"][:]
            if calendar and comparison and inherit
            else [],
        }
        if inherit:
            state["metric"] = state["metric"] if metrics else previous["metric"]
            if not metrics:
                query["terms"] = sorted(set(query["terms"]) | set(previous["query"]["terms"]))
            if calendar and previous.get("calendar") and not previous["calendar"].get("confirmed"):
                state["calendarComparison"] = comparison or previous.get(
                    "calendarComparison", False
                )
                state["calendarBaseline"] = previous.get("calendarBaseline", [])[:]
            if not periods and not calendar and not query["dates"]:
                query["dates"] = previous["query"]["dates"][:]
                state["calendar"] = previous.get("calendar")
            if not query["currencies"]:
                query["currencies"] = previous["query"]["currencies"][:]
            if previous["missing"] or len(previous["query"]["currencies"]) != 1:
                state["comparison"] = previous["comparison"]
                state["pendingComparison"] = previous["pendingComparison"]
            if not metrics:
                state["missing"].extend(
                    key
                    for key in previous["missing"]
                    if key in {"unsupportedFilter", "unsupportedComparison"}
                )
        if len(metrics) > 1:
            state["missing"].append("metric")
        elif state["metric"] != "none":
            query["terms"] = sorted(set(query["terms"]) | {METRIC_TERMS[state["metric"]][0]})
        # Do not silently discard malformed/extra/ambiguous date expressions.
        raw_dates = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", question)
        if (
            len(raw_dates) != len(private_query(question)["dates"])
            or ((periods or calendar) and raw_dates)
            or (periods and calendar)
        ):
            state["missing"].append("period")
        elif calendar:
            if calendar.get("invalid"):
                query["dates"] = []
                state["missing"].append("period")
            elif not calendar["confirmed"]:
                query["dates"] = []
                state["missing"].append("periodYear")
            else:
                selected = calendar["dates"]
                if state["calendarComparison"]:
                    baseline = state["calendarBaseline"]
                    if len(baseline) == 2:
                        query["dates"], state["comparison"] = baseline[:], selected
                    else:
                        state["missing"].append("baseline")
                        query["dates"] = []
                        state["pendingComparison"] = selected
                else:
                    query["dates"] = selected[:]
                    if state["pendingComparison"]:
                        state["comparison"] = state["pendingComparison"]
                        state["pendingComparison"] = None
        elif periods:
            if len(periods) == 1:
                selected = period_range(periods[0], today)
                if comparison:
                    baseline = previous["query"]["dates"] if inherit else []
                    if len(baseline) == 2:
                        query["dates"], state["comparison"] = baseline[:], selected
                    else:
                        state["missing"].append("baseline")
                        query["dates"] = []
                        state["pendingComparison"] = selected
                else:
                    query["dates"] = selected
                    if state["pendingComparison"]:
                        state["comparison"] = state["pendingComparison"]
                        state["pendingComparison"] = None
            elif comparison and set(periods) == {"current_month", "previous_month"}:
                query["dates"] = period_range("current_month", today)
                state["comparison"] = period_range("previous_month", today)
            else:
                state["missing"].append("period")
                query["dates"] = []
            state["periodLabel"] = ", ".join(periods)
        elif comparison:
            if (
                inherit
                and len(query["dates"]) == 2
                and re.search(r"ky truoc|previous period", text)
            ):
                start, end = map(date.fromisoformat, query["dates"])
                state["comparison"] = [(start - (end - start)).isoformat(), start.isoformat()]
            else:
                state["missing"].append("comparisonPeriod")
        if not query["currencies"] and system.get("currency"):
            query["currencies"] = [system["currency"]]
        if (
            state.get("calendar")
            and not state["calendar"].get("invalid")
            and not state["calendar"].get("confirmed")
            and "period" not in state["missing"]
            and "periodYear" not in state["missing"]
        ):
            state["missing"].append("periodYear")
        if (
            state["metric"] == "availability"
            and len(query["dates"]) == 1
            and "period" not in state["missing"]
        ):
            day = date.fromisoformat(query["dates"][0])
            query["dates"] = [day.isoformat(), (day + timedelta(days=1)).isoformat()]
        if not how and re.search(
            r"agoda|booking\.com|expedia|airbnb|revpar|du bao|forecast|theo (?:phong|kenh|khach)|(?:cua|cho) (?:khach|booking|phong)|room\s+\d|phong\s+\d|\b(?:btc|usdt)\b",
            text,
        ):
            state["missing"].append("unsupportedFilter")
        if state["metric"] == "availability" and state["comparison"]:
            state["missing"].append("unsupportedComparison")
        if re.search(r"tai sao|vi sao|\bwhy\b|tom tat|summary|xu huong", text):
            query["terms"] = sorted(set(query["terms"]) | {"tom tat"})
        if len(query["dates"]) == 2:
            first, last = map(date.fromisoformat, query["dates"])
            if not 1 <= (last - first).days <= 31:
                state["missing"].append("period")
        if how:
            topics = [key for key, terms in TOPIC_TERMS.items() if matches(text, terms)]
            state["topics"] = topics
            # Give the classifier fixed guide vocabulary, never the raw document query.
            query["terms"] = sorted(
                set(query["terms"]) | {"huong dan"} | {TOPIC_TERMS[topic][0] for topic in topics}
            )
        previous = (
            state
            if not blocked and not how and (state["metric"] != "none" or state.get("calendar"))
            else None
        )
    return state


def enrich(plan, state):
    """Server-derived decisions override incomplete or unsupported model guesses."""
    if state["blocked"]:
        return {**plan, "intent": "deny"}
    if state["knowledgeQuery"]:
        return {**plan, "intent": "documentation", "knowledgeQuery": state["knowledgeQuery"]}
    calendar = state.get("calendar")
    if (
        "periodYear" in state["missing"]
        and not calendar.get("invalid")
        and "period" not in state["missing"]
    ):
        return {
            **plan,
            "intent": "clarify",
            "metric": state["metric"],
            "missingParameters": ["periodYear"],
            "proposedPeriod": {"month": calendar["month"], "year": calendar["year"]},
        }
    if plan["intent"] in {"lookup", "summary"} and state["metric"] == "none":
        plan = {**plan, "intent": "clarify"}
    if state["missing"]:
        plan = {**plan, "intent": "clarify"}
    if plan["intent"] == "clarify":
        if (
            state["metric"] == "none"
            and not state["query"]["terms"]
            and not state["missing"]
            and not state["query"]["dates"]
        ):
            return {**plan, "missingParameters": ["scope"]}
        missing = state["missing"][:]
        if state["metric"] == "none":
            missing.append("metric")
        if len(state["query"]["dates"]) != 2:
            missing.append("period")
        if len(state["query"]["currencies"]) != 1 and state["metric"] != "availability":
            missing.append("currency")
        return {
            **plan,
            "metric": state["metric"],
            "missingParameters": list(dict.fromkeys(missing)),
        }
    if state["comparison"] and plan["intent"] in {"lookup", "summary"}:
        plan = {**plan, "intent": "compare", "comparison": state["comparison"]}
    return plan
