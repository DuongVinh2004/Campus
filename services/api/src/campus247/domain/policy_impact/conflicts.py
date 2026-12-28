"""Deterministic fact-value conflicts (F3.5): same kind + subject, different value, overlapping scope and validity."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from itertools import combinations


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).casefold()).replace("đ", "d")
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").split())


_MONEY = re.compile(r"(\d{1,3}(?:[ .,]\d{3})+|\d+(?:[.,]\d+)?)\s*(nghin|ngan|trieu|ty)?\s*(?:dong|vnd|d)\b(?:\s+viet nam\b)?")
_TIMES = {"nghin": 1_000, "ngan": 1_000, "trieu": 1_000_000, "ty": 1_000_000_000}


def _amount(m: re.Match[str]) -> str:
    grouped = re.fullmatch(r"\d{1,3}(?:[ .,]\d{3})+", m[1])
    number = Decimal(re.sub(r"[ .,]", "", m[1]) if grouped else m[1].replace(",", "."))
    return f"{(number * _TIMES.get(m[2], 1)).normalize():f} vnd"


def _value(text: str) -> str:
    """"30.000 đồng", "30.000đ", "30.000 VNĐ" and "30 nghìn đồng" are the same amount."""
    return re.sub(r"[\s.,;:]+", "", _MONEY.sub(_amount, _fold(text)))


def _overlap(a: list, b: list) -> bool:
    """An empty axis means 'all', so it overlaps everything."""
    return not a or not b or bool(set(a) & set(b))


def scopes_overlap(a: dict, b: dict) -> bool:
    return all(_overlap(a.get(k) or [], b.get(k) or []) for k in ("cohorts", "programs", "academic_years"))


def _interval_overlap(a: dict, b: dict) -> bool:
    af, au, bf, bu = a.get("from"), a.get("until"), b.get("from"), b.get("until")
    return (au is None or bf is None or bf < au) and (bu is None or af is None or af < bu)


def _stated_by(fact: dict) -> tuple:
    """The key of what one source says about one subject."""
    return fact["kind"], _fold(fact["subject"]), fact["unit_id"], (fact.get("attributes") or {}).get("contact_type")


def _same_question(a: dict, b: dict, given: dict) -> bool:
    """A source can give several values for one subject (the first and the last day of a period): what the other source gives as
    well is agreement. Contacts are lists, not single values: an office has a phone and an email, and a handbook names many offices. Two of them
    disagree only when each source gives one value of the same type for the same named office."""
    if _value(a["value"]) in given[_stated_by(b)] or _value(b["value"]) in given[_stated_by(a)]:
        return False
    if a["kind"] != "contact":
        return True
    of_a, of_b = a.get("attributes") or {}, b.get("attributes") or {}
    sort = of_a.get("contact_type")
    if sort != of_b.get("contact_type") or sort == "organization" or not (of_a.get("organization") and of_b.get("organization")):
        return False
    return all(len(given[_stated_by(f)]) == 1 for f in (a, b))


def find_fact_conflicts(facts: list[dict], validity: dict | None = None) -> list[dict]:
    """facts: {fact_id, kind, subject, value, unit_id, quote, scope}. validity: unit_id -> {from, until}."""
    validity = validity or {}
    groups: dict[tuple, list[dict]] = {}
    given: dict[tuple, set[str]] = {}
    for f in facts:
        groups.setdefault((f["kind"], _fold(f["subject"])), []).append(f)
        given.setdefault(_stated_by(f), set()).add(_value(f["value"]))
    out = []
    for (kind, subject), members in sorted(groups.items()):
        for a, b in combinations(members, 2):
            if a["unit_id"] == b["unit_id"] or _value(a["value"]) == _value(b["value"]):
                continue
            if not _same_question(a, b, given):
                continue
            if not scopes_overlap(a.get("scope") or {}, b.get("scope") or {}):
                continue
            if not _interval_overlap(validity.get(a["unit_id"], {}), validity.get(b["unit_id"], {})):
                continue
            out.append({"code": "FACT_VALUE_CONFLICT", "kind": kind, "subject": subject, "name": a["subject"],
                        "a": {"fact_id": a["fact_id"], "unit_id": a["unit_id"], "value": a["value"], "quote": a["quote"]},
                        "b": {"fact_id": b["fact_id"], "unit_id": b["unit_id"], "value": b["value"], "quote": b["quote"]}})
    return out
