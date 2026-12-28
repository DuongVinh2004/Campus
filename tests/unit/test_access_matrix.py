"""The UAM table (domain/access_matrix.py) is the reference: every older role set in the code must say the same thing."""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from campus247.domain import access_matrix as uam
from campus247.ports.identity import IdentityContext, IdentityRole

ROOT = Path(__file__).resolve().parents[2]


def names(roles):
    return {str(getattr(r, "value", r)) for r in roles}


def actor(*roles):
    now = datetime.now(UTC)
    return IdentityContext("01a00000-0000-7000-8000-000000000001", "ext:t", "test", tuple(roles), "T", now - timedelta(minutes=1),
                           now + timedelta(hours=1), tenant_id="t", session_id="s",
                           student_code="SV-T" if IdentityRole.STUDENT in roles else None)


def test_every_grant_names_a_known_role_and_scope():
    assert set(uam.ROLES) == {r.value for r in IdentityRole}
    for permission in uam.MATRIX:
        assert permission.grants, permission.key
        for role, scope in permission.grants:
            assert role in uam.ROLES and scope in uam.SCOPE_LABELS, (permission.key, role, scope)


def test_the_widest_scope_wins_for_a_person_with_several_roles():
    assert uam.scope(["STUDENT"], "room.cancel") == uam.OWN
    assert uam.scope(["STUDENT", "SUPPORT_OFFICER"], "room.cancel") == uam.ALL
    assert uam.scope(["STUDENT"], "room.approve") is None


@pytest.mark.parametrize("key, code_roles", [
    ("service.handle", lambda: __import__("campus247.application.campus_ops.service", fromlist=["x"]).STAFF_ROLES),
    ("admin.overview", lambda: __import__("campus247.application.campus_ops.service", fromlist=["x"]).ADMIN_ROLES),
    ("admin.features", lambda: __import__("campus247.application.features.service", fromlist=["x"]).ADMIN_ROLES),
    ("service.case_brief", lambda: __import__("campus247.application.agents.staff_brief", fromlist=["x"]).STAFF_ROLES),
    ("policy.author", lambda: __import__("campus247.application.policy_rules.service", fromlist=["x"]).AUTHOR_ROLES),
    ("policy.review", lambda: __import__("campus247.application.policy_rules.service", fromlist=["x"]).REVIEW_ROLES),
])
def test_role_sets_in_the_code_match_the_matrix(key, code_roles):
    assert names(code_roles()) == set(uam.roles_with(key))


def test_announcement_rules_match_the_matrix():
    from campus247.application.announcements import service as ann
    service = ann.AnnouncementService.__new__(ann.AnnouncementService)
    composers = {r.value for r in IdentityRole if service._can_compose(actor(r))}
    assert composers == set(uam.roles_with("announcement.compose"))
    assert names(ann.ADMIN) == set(uam.roles_with("announcement.compose", uam.ALL))
    assert names(ann.STAFF) == set(uam.roles_with("announcement.approve"))


def test_knowledge_platform_checks_match_the_matrix():
    from campus247.application.knowledge.platform import KnowledgePlatform
    platform = KnowledgePlatform.__new__(KnowledgePlatform)
    platform.repo = type("R", (), {"tenant": "t"})()
    for role in IdentityRole:
        who = actor(role)
        for method, key in (("reader", "chat.ask"), ("contributor", "knowledge.add_document"), ("admin", "knowledge.publish")):
            try:
                getattr(platform, method)(who)
                allowed = True
            except Exception:  # noqa: BLE001 -- PlatformError means refused
                allowed = False
            assert allowed == (role.value in uam.roles_with(key)), (method, role)


def test_learning_rules_match_the_matrix():
    text = (ROOT / "services/api/src/campus247/application/learning/service.py").read_text(encoding="utf-8")
    # LearningService.admin() asks the UAM (plan 2026-12-21 section 2.2), no hard-coded role any more.
    assert 'allows(actor.roles, "learning.catalog"), 403, "FORBIDDEN", "Cần quyền quản trị lớp."' in text
    assert 'has_role("SYSTEM_ADMIN")' not in text
    assert set(uam.roles_with("learning.catalog")) == {"SYSTEM_ADMIN", "TRAINING_OFFICER"}
    assert 'member["role"] == "INSTRUCTOR" and actor.has_role("LECTURER")' in text
    assert set(uam.roles_with("learning.teach")) == {"LECTURER"}


def test_learning_admin_follows_the_matrix_for_every_role():
    from campus247.application.learning.service import LearningService
    from campus247.domain.learning import LearningError
    service = LearningService.__new__(LearningService)
    service.tenant_id = "t"
    allowed = set()
    for role in IdentityRole:
        try:
            service.admin(actor(role))
            allowed.add(role.value)
        except LearningError as error:
            assert (error.status, error.code, error.detail) == (403, "FORBIDDEN", "Cần quyền quản trị lớp.")
    assert allowed == set(uam.roles_with("learning.catalog")) == {"SYSTEM_ADMIN", "TRAINING_OFFICER"}


def test_the_keys_of_round_two_are_pinned():
    """docs/ACADEMIC_RECORDS_ROUND2_PLAN_20261225.md sections 4 and 13: every new grant, exactly; no administrator holds one."""
    prefixes = ("advising.", "assignments.", "exams.", "overview.", "teaching.")
    assert {k: dict(uam.BY_KEY[k].grants) for k in uam.BY_KEY if k.startswith(prefixes)} == {
        "advising.view": {"LECTURER": uam.MEMBER, "TRAINING_OFFICER": uam.ALL}, "advising.assign": {"TRAINING_OFFICER": uam.ALL},
        "assignments.manage": {"LECTURER": uam.MEMBER}, "assignments.submit": {"STUDENT": uam.OWN},
        "exams.arrange": {"TRAINING_OFFICER": uam.ALL}, "exams.invigilate": {"LECTURER": uam.MEMBER}, "exams.view_own": {"STUDENT": uam.OWN},
        "exams.defer_request": {"STUDENT": uam.OWN}, "exams.defer_decide": {"TRAINING_OFFICER": uam.ALL},
        "overview.view": {"ACADEMIC_BOARD": uam.ALL, "TRAINING_OFFICER": uam.ALL}, "teaching.request": {"LECTURER": uam.MEMBER}}


def test_training_office_roles_and_keys_are_pinned():
    """docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 2: the role set and every new grant, exactly."""
    assert uam.ROLES == ("STUDENT", "LECTURER", "SUPPORT_OFFICER", "KNOWLEDGE_CONTRIBUTOR", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN",
                         "TRAINING_OFFICER", "ACADEMIC_BOARD", "DEPARTMENT_HEAD")
    assert (uam.ROLE_LABELS["TRAINING_OFFICER"], uam.ROLE_LABELS["ACADEMIC_BOARD"], uam.ROLE_LABELS["DEPARTMENT_HEAD"]) == (
        "Chuyên viên Phòng Quản lý đào tạo", "Ban giám hiệu", "Trưởng bộ môn")
    grants = {key: dict(uam.BY_KEY[key].grants) for key in uam.BY_KEY}
    assert grants["training.year_plan"] == {"TRAINING_OFFICER": uam.ALL, "SYSTEM_ADMIN": uam.ALL}
    assert grants["training.year_approve"] == {"ACADEMIC_BOARD": uam.OTHERS, "SYSTEM_ADMIN": uam.OTHERS}
    assert grants["training.catalog"] == grants["training.schedule"] == {"TRAINING_OFFICER": uam.ALL, "SYSTEM_ADMIN": uam.ALL}
    assert grants["training.assign"] == {"DEPARTMENT_HEAD": uam.MEMBER, "TRAINING_OFFICER": uam.ALL, "SYSTEM_ADMIN": uam.ALL}
    assert grants["training.view_plan"] == {r: uam.ALL for r in uam.ROLES}
    assert grants["registration.enrol"] == {"STUDENT": uam.OWN}
    assert grants["learning.catalog"] == {"TRAINING_OFFICER": uam.ALL, "SYSTEM_ADMIN": uam.ALL}
    assert {"TRAINING_OFFICER", "ACADEMIC_BOARD"} <= set(grants["room.view"])
    # The support office holds no training work key; a department head holds only what a head adds.
    training = [k for k in grants if k.startswith(("training.", "registration."))]
    assert [k for k in training if "SUPPORT_OFFICER" in grants[k]] == ["training.view_plan"]  # reading only, like everyone
    records = {k for k in grants if k.startswith(("classes.", "attendance.", "leave.", "grades.", "student_record.",
                                               "advising.", "assignments.", "exams.", "overview.", "teaching."))}  # pinned in the tests below
    assert sorted(k for k in grants if "DEPARTMENT_HEAD" in grants[k] and k not in records) == ["training.assign", "training.view_plan"]
    # The new roles get nothing they were not given: the plan's grants plus what every person has (chat, privacy...).
    everyone = {k for k in grants if set(uam.BASE_ROLES) <= set(grants[k])}
    assert {k for k in grants if "TRAINING_OFFICER" in grants[k]} - everyone - records - {"account.password"} == {
        "training.year_plan", "training.catalog", "training.schedule", "training.assign", "learning.catalog"}
    assert {k for k in grants if "ACADEMIC_BOARD" in grants[k]} - everyone - {"account.password"} == {"training.year_approve", "overview.view"}
    # A head signs in as LECTURER + DEPARTMENT_HEAD: the head's reach is their department, the lecturer's stays.
    assert uam.scope(["LECTURER", "DEPARTMENT_HEAD"], "training.assign") == uam.MEMBER
    assert uam.scope(["LECTURER"], "training.assign") is None
    assert uam.scope(["LECTURER", "DEPARTMENT_HEAD"], "learning.teach") == uam.MEMBER


def test_class_records_and_accounts_are_pinned():
    """docs/ACADEMIC_RECORDS_PLAN_20261224.md section 4: who reaches classes, attendance, marks, student records and accounts."""
    prefixes = ("classes.", "attendance.", "leave.", "grades.", "student_record.", "account.")
    grants = {key: dict(uam.BY_KEY[key].grants) for key in uam.BY_KEY if key.startswith(prefixes)}
    student, lecturer, head, office = {"STUDENT": uam.OWN}, {"LECTURER": uam.MEMBER}, {"DEPARTMENT_HEAD": uam.MEMBER}, {"TRAINING_OFFICER": uam.ALL}
    own = {r: uam.OWN for r in uam.BASE_ROLES}
    assert grants == {
        "classes.view": student | lecturer | head | office, "classes.export": lecturer | head | office,
        "attendance.view": student | lecturer | head | office, "attendance.record": lecturer, "attendance.correct": office,
        "leave.request": student, "leave.decide": lecturer,
        "grades.scheme": head | office, "grades.enter": lecturer, "grades.approve": {"DEPARTMENT_HEAD": uam.OTHERS}, "grades.publish": office,
        "grades.view_own": student, "student_record.view": office | {"SUPPORT_OFFICER": uam.REQUEST},
        "account.profile": own, "account.second_step": own, "account.manage": {"SYSTEM_ADMIN": uam.ALL},
        "account.password": {r: s for r, s in own.items() if r not in ("SYSTEM_ADMIN", "KNOWLEDGE_ADMIN")}}
    # The administrator of the system runs accounts and never sees a mark, an absence or a class list.
    assert not [k for k in grants if not k.startswith("account.") and {"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"} & set(grants[k])]


def test_plan_approval_separates_duties_unless_the_approver_is_alone():
    board, admin = {"subject_id": "b", "roles": ["ACADEMIC_BOARD"]}, {"subject_id": "a", "roles": ["SYSTEM_ADMIN"]}
    officer, head = {"subject_id": "o", "roles": ["TRAINING_OFFICER"]}, {"subject_id": "h", "roles": ["LECTURER", "DEPARTMENT_HEAD"]}
    assert uam.roles_with("training.year_approve", uam.OTHERS, uam.ALL) == {"ACADEMIC_BOARD", "SYSTEM_ADMIN"}
    assert not uam.sole_approver("training.year_approve", "a", [board, admin, officer, head])
    # officers and heads cannot approve, so they never make anyone a non-sole approver
    assert uam.sole_approver("training.year_approve", "a", [admin, officer, head])
    assert uam.sole_approver("training.year_approve", "a", [board, admin], is_active=lambda s: s != "b")


def test_the_readable_copy_is_current():
    import importlib.util
    spec = importlib.util.spec_from_file_location("uam_matrix", ROOT / "scripts/uam_matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (ROOT / "docs/00-governance/UAM_MATRIX.md").read_text(encoding="utf-8") == module.render(), \
        "run: python scripts/uam_matrix.py"
