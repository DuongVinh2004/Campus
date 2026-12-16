"""The staging load seed adds each missing class membership once, with its audit entry, and nothing twice."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts"), str(ROOT / "scripts" / "qa")]
import seed_load_accounts  # noqa: E402


def test_missing_memberships_are_added_once_with_an_audit_entry():
    state = {"offerings": {"o1": {"id": "o1", "section_code": "A", "status": "ACTIVE"},
                           "o2": {"id": "o2", "section_code": "A", "status": "ARCHIVED"},
                           "o3": {"id": "o3", "section_code": "B", "status": "ACTIVE"}},
             "members": {"m0": {"offering_id": "o1", "actor_subject_id": "s1"}}, "audit": {}}
    people = [{"subject_id": "s1", "class_code": "A"}, {"subject_id": "s2", "class_code": "A"},
              {"subject_id": "s3", "class_code": "B"}, {"subject_id": "s4", "class_code": "Z"}]
    added = seed_load_accounts.add_memberships(state, people, {"s2": "Hai"}, "admin")
    assert added == 2
    pairs = sorted((m["offering_id"], m["actor_subject_id"]) for m in state["members"].values())
    assert pairs == [("o1", "s1"), ("o1", "s2"), ("o3", "s3")]
    assert all(a["action"] == "member-create" and a["actor_id"] == "admin" for a in state["audit"].values())
    assert len(state["audit"]) == 2
    assert seed_load_accounts.add_memberships(state, people, {}, "admin") == 0
