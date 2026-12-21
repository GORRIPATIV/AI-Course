"""Plain-Python checks. No LLM, so they cannot be talked out of a problem."""
from __future__ import annotations

import re
from datetime import date

MAX_QUOTE_AGE_DAYS = 5  # covers a long weekend


def check_quote(company: dict, quote: dict | None) -> list[dict]:
    t = company["ticker"]
    if not quote or not quote.get("price") or quote["price"] <= 0:
        return [{"level": "fail", "ticker": t, "text": f"{t}: no live price found."}]
    out = []

    def add(level, text):
        out.append({"level": level, "ticker": t, "text": f"{t}: {text}"})

    try:
        age = (date.today() - date.fromisoformat(str(quote.get("as_of"))[:10])).days
    except ValueError:
        add("warn", "the quote has no date, so it may be old.")
    else:
        if age > MAX_QUOTE_AGE_DAYS:
            add("warn", f"the quote is {age} days old.")
        elif age < -1:
            add("warn", "the quote is dated in the future.")
        else:
            add("ok", f"price is recent ({quote['as_of'][:10]}).")
    lo, hi = quote.get("week52_low"), quote.get("week52_high")
    if lo and hi:
        if lo * 0.97 <= quote["price"] <= hi * 1.03:
            add("ok", "price is inside its 52-week range.")
        else:
            add("warn", "price is outside its reported 52-week range, so one of them is wrong or stale.")
    else:
        add("warn", "no 52-week range found, so the price could not be cross-checked.")
    a, b = company.get("currency"), quote.get("currency")
    if a and b and a.upper() != b.upper():
        add("warn", f"currency mismatch ({a} expected, {b} quoted).")
    return out


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
SCALES = (1, 1e3, 1e6, 1e9, 1e12, 1e5, 1e7)  # K, M, B, T, lakh, crore


def ungrounded_numbers(report: str, evidence: str) -> list[str]:
    """Numbers in the report that do not appear in the research, allowing for
    rounding and for abbreviations such as 3,120,000,000,000 -> 3.12T."""

    def parse(s: str) -> float:
        return float(s.replace(",", ""))

    known = {parse(m) for m in NUMBER.findall(evidence)}
    text = re.sub(r"\[[\d,\s]+\]", " ", report)  # citations are not facts
    text = re.sub(r"^\s*\d+\.\s", " ", text, flags=re.M)  # nor are list numbers
    missing: list[str] = []
    for m in NUMBER.findall(text):
        raw = m.rstrip(",")
        x = parse(raw)
        if "." not in raw and (x <= 12 or 1990 <= x <= 2100):
            continue  # counts, months and years
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        half_step = 0.5 * 10**-decimals + 1e-9
        if raw not in missing and not any(abs(k / s - x) <= half_step for k in known for s in SCALES):
            missing.append(raw)
    return missing


ORDER = ["LOW", "MEDIUM", "HIGH"]


def cap_verdict(verdict: dict, checks: list[dict]) -> dict:
    """Code has the last word: no price means no verdict, and warnings limit confidence."""
    levels = {c["level"] for c in checks if c.get("ticker") in (None, verdict["ticker"])}
    if "fail" in levels:
        return {**verdict, "recommendation": "INSUFFICIENT_DATA", "confidence": "LOW"}
    limit = "MEDIUM" if "warn" in levels else "HIGH"
    return {**verdict, "confidence": min(verdict["confidence"], limit, key=ORDER.index)}
