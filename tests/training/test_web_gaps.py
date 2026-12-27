"""Shapes the web screens need (apps/web/src/lib/training-api.ts): grid periods and findings, import-preview rows,
department heads reading approved years/terms with a default term, the lecturer's whole load, SPECIAL_SCHEDULE by
section code, free rooms for a week pattern, and the read-only days off of a term."""
import sqlite3
from datetime import date

import pytest
from campus247.ports.campus_ops import OpsError

KHMT_K72 = "doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8"


def test_grid_has_periods_and_findings_per_cell(world):
    w = world
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60, room="HT-A2")
    w.ml = w.section("608807", "ML-01", capacity=40, room="H3-202")
    grid = w.service.grid(w["qldt"], w.hk1, "room", 1)
    assert grid["period_set"] == "HUCE_15" and grid["periods"][0] == {"no": 1, "starts": "06:30", "ends": "07:20"}
    assert grid["periods"][3] == {"no": 4, "starts": "09:20", "ends": "10:10"}
    cells = [c for g in grid["groups"] for c in g["items"]] if "groups" in grid else [c for g in grid["rows"] for c in g["items"]]
    ai = next(c for c in cells if c["section_code"] == "AI-01")
    assert (ai["period_from"], ai["period_to"]) == (1, 3) and ai["meeting_id"]
    codes = {f["code"] for f in ai["findings"]}
    assert "SECTION_UNASSIGNED" in codes
    assert all({"code", "level", "message", "basis"} <= set(f) for f in ai["findings"])
    assert {f["ref"] for f in grid["findings"] if f["code"] == "SECTION_UNASSIGNED"} == {w.ai, w.ml}
    assert {f["code"] for f in grid["findings"]} >= {"SECTION_UNASSIGNED"}


def test_import_preview_returns_the_parsed_rows(world):
    w = world
    w.approved_year()
    preview = w.preview("qldt", "curriculum.import", catalog_id=KHMT_K72, program_code="KHMT", cohort="K72")
    rows = preview["view"]["rows"] if "view" in preview else preview["rows"]
    assert rows and {"semester_no", "course_code", "course_name", "credits", "source_page", "counts_toward_credits", "new_course"} <= set(rows[0])
    view = preview.get("view", preview)
    assert view["total_credits"] == sum(r["credits"] for r in rows if r["counts_toward_credits"])
    assert isinstance(view["semester_totals"], list) and view["total_credits"] > 0


def test_department_head_reads_approved_terms_and_default_term(world):
    w = world
    years = w.service.list_years(w["head_khmt"])
    assert years == []  # nothing approved yet
    w.approved_year()
    years = w.service.list_years(w["head_khmt"])
    assert [y["status"] for y in years] == ["APPROVED"]
    assert [t["code"] for t in w.service.list_terms(w["head_khmt"], w.year_id)][:2] == ["HK1", "HK2"]
    with pytest.raises(OpsError) as refused:
        w.service.preview(w["head_khmt"], "term.update", {"id": w.hk1, "name": "x"})
    assert refused.value.status == 403
    w.clock.set(2027, 7, 1, 9, 0)
    assert w.service.assignments(w["head_khmt"])["term_id"] == w.hk1  # next term
    w.clock.set(2027, 12, 31, 9, 0)
    assert w.service.assignments(w["head_khmt"])["term_id"] != w.hk1  # HK1 ended on 2027-12-05


def test_assignments_show_each_lecturers_load_across_departments(world):
    w = world
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60, room="HT-A2")
    w.web = w.section("478802", "WEB-01", weekday=2, room="H3-202")  # a CNPM course
    gv = w["gv_khmt"].subject_id
    w.do("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=gv)
    # Điều 8.3 refuses a head assigning outside the department, but imported data can hold such a section: the load
    # still counts it.
    with w.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=?, lecturer_name='GV_KHMT' WHERE id=?", (gv, w.web))
    view = w.service.assignments(w["head_khmt"], w.hk1)
    me = next(x for x in view["lecturers"] if x["subject_id"] == gv)
    assert me["sections"] == 2 and {b["department_code"] for b in me["busy"]} == {"KHMT", "CNPM"}
    assert {(b["section_code"], b["weekday"], b["period_from"], b["period_to"]) for b in me["busy"]} == {("AI-01", 0, 1, 3), ("WEB-01", 2, 1, 3)}
    # Periods 1-3 as printed in the handbook: 50 + 50 + 40 = 140 minutes = 2.8 class hours of 50 minutes a session;
    # 2/9 (Quốc khánh) is a Thursday, so both sections keep their 15 sessions: 30 x 2.8 = 84.
    assert me["teaching_hours"] == 84.0
    other = next(x for x in view["lecturers"] if x["subject_id"] == w["gv_khmt2"].subject_id)
    assert (other["sections"], other["teaching_hours"], other["busy"]) == (0, 0.0, [])


def test_special_schedule_by_section_code_and_free_rooms_for_weeks(world):
    w = world
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60, room="HT-A2", weeks=range(1, 8))
    done = w.do("bgh", "decision.create", kind="SPECIAL_SCHEDULE", section_code="AI-01", note="Lịch thực hành đặc thù có quyết định")
    assert done["decision"]["section_id"] == w.ai
    with pytest.raises(OpsError):
        w.preview("bgh", "decision.create", kind="SUMMER_TERM", section_code="AI-01", note="Không hợp lệ cho học kỳ phụ")
    all_weeks = {r["room_code"]: r for r in w.service.free_rooms(w["qldt"], w.hk1, 0, 1, 3, capacity=60)}
    later = {r["room_code"]: r for r in w.service.free_rooms(w["qldt"], w.hk1, 0, 1, 3, capacity=60, weeks=range(9, 16))}
    assert all_weeks["HT-A2"].get("free") is False and later["HT-A2"].get("free") is True
    with pytest.raises(OpsError):
        w.service.free_rooms(w["qldt"], w.hk1, 0, 1, 3, weeks=[40])


def test_days_off_inside_a_term_read_only(world):
    w = world
    w.approved_year()
    view = w.service.term_days_off(w["head_khmt"], w.hk1)
    assert {"date": "2027-09-02", "name": view["items"][0]["name"], "week": 5, "weekday": 3} in view["items"]
    assert all(view["starts_on"] <= d["date"] <= view["ends_on"] for d in view["items"])
    # the calendar holds 2027 only: a part of the term in 2028 has holidays nobody has entered, and the answer says so
    assert view["undeclared_years"] == [y for y in (2028,) if view["ends_on"] >= "2028"]
    w.service.days_off = {date(2028, 1, 1): "Tết Dương lịch"}  # New Year's Day alone is no calendar of a year
    assert w.service.term_days_off(w["qldt"], w.hk1)["undeclared_years"][0] == 2027
    with pytest.raises(OpsError) as refused:
        w.service.term_days_off(w["sv001"], w.hk1)
    assert refused.value.status == 403


def test_data_integrity_training_checks_on_a_finalized_term(world):
    from tests.training.test_phase5 import published

    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts/qa/audit_20261217/data_integrity.py"
    spec = importlib.util.spec_from_file_location("data_integrity_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    checks = []

    def check(name, bad, total=None, note=""):
        checks.append((name, list(bad), total))

    con = sqlite3.connect(f"file:{w.store.path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        module.check_training(con, check)
    finally:
        con.close()
    by_name = {name: (bad, total) for name, bad, total in checks}
    assert by_name["finalized terms found"] == ([], 1)
    for name in ("finalized timetable equals ops_schedule (owner, kind, course, start, end, room)",
                 "student timetable = lecturer timetable (same session, time, room)", "no room holds two sections at once (published rows)"):
        assert by_name[name][0] == [], name
    # The learning sync has not run in this test, so the link checks report what is missing.
    assert by_name["every section of a finalized term has its learning offering"][0] == ["AI-01", "ML-01"]
    assert by_name["no training outbox job failing"] == ([], 0)
