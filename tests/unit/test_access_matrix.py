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
    assert 'actor.has_role("SYSTEM_ADMIN"), 403, "FORBIDDEN", "Cần quyền quản trị lớp."' in text
    assert set(uam.roles_with("learning.catalog")) == {"SYSTEM_ADMIN"}
    assert 'member["role"] == "INSTRUCTOR" and actor.has_role("LECTURER")' in text
    assert set(uam.roles_with("learning.teach")) == {"LECTURER"}


def test_the_readable_copy_is_current():
    import importlib.util
    spec = importlib.util.spec_from_file_location("uam_matrix", ROOT / "scripts/uam_matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (ROOT / "docs/00-governance/UAM_MATRIX.md").read_text(encoding="utf-8") == module.render(), \
        "run: python scripts/uam_matrix.py"
