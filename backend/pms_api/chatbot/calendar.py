"""Calendar slots and explicit confirmation; no model, identity or data access."""

import re
from datetime import date

MONTH = re.compile(
    r"(?<!\w)(?:thang|month)\s*(\d{1,2})(?!\d)(?:\s*(?:nam|year|/)\s*(\d{4})(?!\d)|\s+(\d{4})(?!\d))?"
)
YEAR = re.compile(r"(?<!\w)(?:nam|year)\s*(\d{4})(?!\d)")
YES = {
    "dung",
    "dung roi",
    "dung vay",
    "chinh xac",
    "xac nhan",
    "dong y",
    "vang",
    "ok",
    "okay",
    "yes",
}
NO = {"khong", "khong phai", "khong dung", "khong, toi muon nam khac", "no"}


def month_slot(text, today, previous=None):
    """Resolve a named month, requiring consent for every omitted year."""
    text = text.strip(" .!?。？！，,")
    found = list(MONTH.finditer(text))
    if found:
        years = set(YEAR.findall(text))
        match = found[0]
        supplied = match[2] or match[3]
        if not supplied and re.search(r"(?:nam|year|/)\s*[-+]?\d+", text[match.end() :]):
            return {"invalid": True}
        if supplied:
            years.add(supplied)
        if len(found) != 1 or len(years) > 1 or not 1 <= int(match[1]) <= 12:
            return {"invalid": True}
        month = int(match[1])
        year = int(next(iter(years))) if years else None
        if year is None and re.search(r"nam (?:nay|hien tai)|this year", text):
            year = today.year
        elif year is None and re.search(r"nam truoc|last year", text):
            year = today.year - 1
        elif year is None and re.search(r"nam sau|next year", text):
            year = today.year + 1
        if year is None:
            return {
                "month": month,
                "year": previous.get("year")
                if previous and not previous.get("invalid")
                else today.year,
                "confirmed": False,
            }
    elif previous and not previous.get("invalid"):
        month = previous["month"]
        if match := re.fullmatch(r"(?:(?:nam|year)\s*)?(\d{4})", text):
            year = int(match[1])
        elif not previous.get("confirmed") and text in YES and previous.get("year"):
            year = previous["year"]
        elif not previous.get("confirmed") and text in NO:
            return {"month": month, "year": None, "confirmed": False}
        else:
            return None
    else:
        return None
    # Keep the exclusive end representable, including December.
    if not 1 <= year <= 9998:
        return {"invalid": True}
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return {
        "month": month,
        "year": year,
        "confirmed": True,
        "dates": [start.isoformat(), end.isoformat()],
    }
