"""F3.5: 20 injected fact conflicts are all found, 20 look-alike pairs produce no false positive."""
from __future__ import annotations

import json
from pathlib import Path

from campus247.domain.policy_impact.conflicts import find_fact_conflicts

ROOT = Path(__file__).resolve().parents[2]


def fact(i, kind="tuition", subject="Học phí", value="580.500 đồng", unit="u", scope=None, quote="q"):
    return {"fact_id": f"f{i}", "kind": kind, "subject": subject, "value": value, "unit_id": unit, "quote": quote, "scope": scope or {}}


def test_twenty_conflicts_found_and_twenty_decoys_ignored():
    conflicts, decoys = [], []
    for i in range(20):
        base = fact(f"{i}a", subject=f"Học phí ngành {i}", value="500.000 đồng", unit=f"ua{i}", scope={"cohorts": ["66"]})
        clash = fact(f"{i}b", subject=f"học phí  NGÀNH {i}", value="600.000 đồng", unit=f"ub{i}", scope={"cohorts": ["66"]})
        conflicts += [base, clash]
        kind = i % 4
        d1 = fact(f"{i}c", subject=f"Lệ phí {i}", value="10.000 đồng", unit=f"uc{i}", scope={"cohorts": ["65"]})
        d2 = fact(f"{i}d", subject=f"Lệ phí {i}", value="20.000 đồng", unit=f"ud{i}", scope={"cohorts": ["66"]})  # other cohort
        if kind == 1:
            d2 = fact(f"{i}d", subject=f"Lệ phí {i}", value="10 000 đồng", unit=f"ud{i}", scope={"cohorts": ["65"]})  # same value, other spacing
        elif kind == 2:
            d2 = fact(f"{i}d", subject=f"Lệ phí {i}", value="20.000 đồng", unit=f"uc{i}", scope={"cohorts": ["65"]})  # same unit
        elif kind == 3:
            d2 = fact(f"{i}d", kind="deadline", subject=f"Lệ phí {i}", value="20.000 đồng", unit=f"ud{i}", scope={"cohorts": ["65"]})  # other kind
        decoys += [d1, d2]
    found = find_fact_conflicts(conflicts + decoys)
    assert len(found) == 20
    assert {c["subject"] for c in found} == {f"hoc phi nganh {i}" for i in range(20)}


def test_one_amount_written_in_several_ways_is_no_conflict():
    same = ["30.000 đồng", "30.000đ", "30 000 VNĐ", "30,000 VND", "30 nghìn đồng", "30000 đồng Việt Nam", "0,03 triệu đồng"]
    assert find_fact_conflicts([fact(str(i), value=v, unit=f"u{i}") for i, v in enumerate(same)]) == []
    for other in ("300.000 đồng", "30.500đ", "30 triệu đồng", "30.000"):
        assert len(find_fact_conflicts([fact("a", value="30.000đ", unit="ua"), fact("b", value=other, unit="ub")])) == 1, other
    assert find_fact_conflicts([fact("a", value="1,5 triệu đồng", unit="ua"), fact("b", value="1.500.000 đồng/tháng".removesuffix("/tháng"), unit="ub")]) == []


def contact(i, value, unit, sort="phone", office="Phòng Đào tạo", subject=None):
    return fact(i, kind="contact", subject=subject or office, value=value, unit=unit) | {
        "attributes": {"contact_type": sort} | ({"organization": office} if office else {})}


def test_contacts_disagree_only_when_each_source_gives_one_value_of_the_same_type():
    assert find_fact_conflicts([contact(1, "024 1", "ua"), contact(2, "pdt@huce.edu.vn", "ub", "email")]) == []
    assert find_fact_conflicts([contact(1, "Phòng Đào tạo", "ua", "organization"), contact(2, "024 1", "ub")]) == []
    book = [contact(i, f"024 {i}", f"u{i}", office="", subject="Sổ tay sinh viên") for i in range(5)]  # no office named: a directory
    assert find_fact_conflicts(book) == []
    assert find_fact_conflicts([contact(1, "024 1", "ua"), contact(2, "024 2", "ua"), contact(3, "024 1", "ub")]) == []  # two lines, one also given alone
    found = find_fact_conflicts([contact(1, "024 1", "ua"), contact(2, "024 9", "ub")])
    assert [(c["name"], c["a"]["value"], c["b"]["value"]) for c in found] == [("Phòng Đào tạo", "024 1", "024 9")]


def test_two_sources_that_give_the_same_period_do_not_disagree():
    def period(unit, last, i):
        return [fact(i, kind="deadline", subject="Thời gian nộp", value="29/9/2026", unit=unit), fact(i + 1, kind="deadline", subject="Thời gian nộp", value=last, unit=unit)]
    assert find_fact_conflicts(period("ua", "20/10/2026", 1) + period("ub", "20/10/2026", 3)) == []
    found = find_fact_conflicts(period("ua", "20/10/2026", 1) + period("ub", "25/10/2026", 3))
    assert [(c["a"]["value"], c["b"]["value"]) for c in found] == [("20/10/2026", "25/10/2026")]


def test_validity_windows_must_overlap():
    a, b = fact(1, unit="ua", value="1"), fact(2, unit="ub", value="2")
    assert len(find_fact_conflicts([a, b], {"ua": {"from": "2024-01-01", "until": "2025-01-01"}, "ub": {"from": "2025-01-01", "until": None}})) == 0
    assert len(find_fact_conflicts([a, b], {"ua": {"from": "2024-01-01", "until": "2025-06-01"}, "ub": {"from": "2025-01-01", "until": None}})) == 1


def test_real_facts_are_scanned_quickly_and_each_hit_cites_both_quotes():
    facts = [json.loads(l) for l in (ROOT / "data" / "rag_v2_index" / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    found = find_fact_conflicts(facts)
    assert all(c["a"]["quote"] and c["b"]["quote"] and c["a"]["unit_id"] != c["b"]["unit_id"] for c in found)
