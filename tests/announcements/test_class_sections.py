"""A lecturer writes to the class sections they teach: who teaches and who studies come from the training office's tables."""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pytest
from campus247.application.announcements.service import (
    AnnouncementError,
    AnnouncementService,
)
from campus247.infrastructure.identity.directory_recipients import (
    LocalRecipientDirectory,
)
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.infrastructure.training.class_sections import ClassSections
from campus247.ports.identity import IdentityRole

sys.path.insert(0, str(Path(__file__).parent))
from ann_helpers import NOW, Clock, draft, person, sid

LECTURER = person(sid(3000), IdentityRole.LECTURER)
STAMP = NOW.isoformat()


def account(n, code):
    return {"subject_id": sid(n), "display_name": f"Sinh viên {n}", "roles": ["STUDENT"], "student_code": code, "class_code": "66IT1"}


@pytest.fixture
def world(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    ensure_training_schema(store)
    accounts = [account(1, "SV1"), account(2, "SV2"), account(3, "SV3"),
                {"subject_id": sid(3000), "display_name": "Nguyễn Văn An", "roles": ["LECTURER", "DEPARTMENT_HEAD"]}]
    kept = ("created_at,updated_at,source", (STAMP, STAMP, "TRAINING_OFFICE"))

    def add(c, table, **row):
        names = ",".join([*row, kept[0]])
        c.execute(f"INSERT INTO {table}({names}) VALUES({','.join('?' * (len(row) + 3))})", (*row.values(), *kept[1]))

    with store.tx() as c:
        add(c, "trn_years", id="y", code="2026-2027", name="2026-2027", starts_on="2026-09-07", week1_monday="2026-09-07", status="APPROVED")
        for term, starts, status in (("now", "2026-09-07", "FINALIZED"), ("plan", "2027-02-01", "PLANNING"), ("old", "2025-09-01", "FINALIZED")):
            add(c, "trn_terms", id=term, year_id="y", code={"now": "HK1", "plan": "HK2", "old": "HK3"}[term], name=f"Học kỳ {term}", kind="MAIN",
                starts_on=starts, teaching_weeks=15, exam_weeks=2, period_set="{}", status=status)
        add(c, "trn_courses", id="k", code="CT101", name="Cấu trúc dữ liệu", credits=3)
        for section, term, lecturer, status in (("a", "now", sid(3000), "OPEN"), ("b", "now", sid(3001), "OPEN"), ("c", "plan", sid(3000), "OPEN"),
                                                ("d", "old", sid(3000), "OPEN"), ("e", "now", sid(3000), "CANCELLED")):
            add(c, "trn_sections", id=section, term_id=term, course_id="k", section_code=f"CT101.{section}", capacity=40, lecturer_subject_id=lecturer, status=status)
        for i, (section, code, status) in enumerate((("a", "SV1", "ACTIVE"), ("a", "SV2", "WITHDRAWN"), ("a", "SV9", "ACTIVE"), ("b", "SV3", "ACTIVE"))):
            add(c, "trn_enrolments", id=f"e{i}", section_id=section, term_id="now", course_code="CT101", student_code=code, enrol_source="CLASS_IMPORT", status=status)
    clock = Clock()
    sections = ClassSections(store, lambda: {a["student_code"]: a["subject_id"] for a in accounts if a.get("student_code")}, clock=clock)
    service = AnnouncementService(store, LocalRecipientDirectory(lambda: accounts, sections=sections), enabled=lambda key: key != "announcements.second_approval", clock=clock)
    return service, store, clock


def refused(call):
    with pytest.raises(AnnouncementError) as caught:
        call()
    return caught.value.code


def test_a_lecturer_is_offered_only_their_open_sections_with_the_students_who_can_be_reached(world):
    service, _, clock = world
    assert service.sections(LECTURER)["items"] == [{"id": "a", "label": "Cấu trúc dữ liệu (CT101.a)", "term": "Học kỳ now", "students": 1}]
    assert refused(lambda: service.sections(person(sid(1), IdentityRole.STUDENT))) == "FORBIDDEN"
    clock.now = NOW + timedelta(days=120)  # term over for more than a month
    assert service.sections(LECTURER)["items"] == []


def test_the_notice_reaches_the_class_and_nobody_else_and_is_signed_by_the_lecturer(world):
    service, _, _ = world
    written = service.create_draft(LECTURER, draft(audience={"groups": [{"offering_ids": ["a"]}]}, issuer_unit="Phòng Đào tạo"))
    preview = service.publish_preview(LECTURER, written["id"])
    assert preview["summary"]["total"] == 1
    service.publish_confirm(LECTURER, preview["preview_id"], preview["confirmation_token"], "k")
    student = service.mine(person(sid(1), IdentityRole.STUDENT))["items"]
    assert [n["issuer_unit"] for n in student] == [f"Giảng viên {LECTURER.display_name}"]  # never another office's name
    assert service.mine(person(sid(2), IdentityRole.STUDENT))["items"] == [] == service.mine(person(sid(3), IdentityRole.STUDENT))["items"]
    assert service.authored(LECTURER)["items"][0]["section_labels"] == {"a": "Cấu trúc dữ liệu (CT101.a)"}


@pytest.mark.parametrize("section", ["b", "c", "d", "e", "nope"])
def test_someone_elses_planned_old_or_cancelled_section_is_refused(world, section):
    service, _, _ = world
    assert refused(lambda: service.create_draft(LECTURER, draft(audience={"groups": [{"offering_ids": [section]}]}))) == "ANNOUNCEMENT_FORBIDDEN_AUDIENCE"


def test_without_the_training_office_a_lecturer_simply_has_no_sections(tmp_path):
    sections = ClassSections(CampusOpsStore(tmp_path / "campus-ops.sqlite3"), dict)
    assert sections.taught_by(sid(3000)) == [] and sections.lecturers("a") == set() and sections.members("a") == set() and sections.labels(["a"]) == {}
