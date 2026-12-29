"""Reads that only read load what they use, without the tenant's write lock, and answer exactly what the whole-tenant
transaction answered. Built through the real API on SQLite; the PostgreSQL half is opt-in (CAMPUS247_LEARNING_PG_TEST=1).

Found 2026-12-22 on production: the four idea pages took 1.2-1.5 s because each one loaded the whole school's learning
data under the exclusive tenant lock.
"""
from datetime import UTC, datetime, timedelta

import pytest
from campus247.application.learning.service import READ_COLLECTIONS
from campus247.application.learning.study_class import ELSEWHERE_KIND
from campus247.domain.learning import LearningError
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

from test_practice_http import published_set, room  # noqa: F401
from test_practice_postgres import database, move_to_postgres, pytestmark as needs_postgres  # noqa: F401
from test_reader_state_postgres import RecordingPool, whole_tenant_reads
from test_session_revocation_boundary import call, confirmed, env  # noqa: F401


class WholeTenantOnly:
    """The store as the reads used it before: only the whole-tenant transaction."""

    def __init__(self, repository):
        self.transaction, self.tenant_id = repository.transaction, repository.tenant_id


def person(room, name, role):  # noqa: F811
    now = datetime.now(UTC)
    return IdentityContext(room.accounts[name]["subject_id"], name, "test", (role,), name, now, now + timedelta(hours=1),
                           tenant_id=room.service.tenant_id, session_id=generate_uuid7(),
                           student_code=name if role is IdentityRole.STUDENT else None,
                           faculty_code=name if role is IdentityRole.LECTURER else None)


def build(room):  # noqa: F811
    """One class with something behind every read, and a second class the students are not in."""
    service, admin = room.service, room.headers["SYSTEM_ADMIN"]
    for name in ("page_feedback_offerings", "version_change_offerings", "idea_card_offerings"):
        setattr(service, name, frozenset({room.oid}))
    service.study_storage = True
    member = {"actor_subject_id": room.accounts["STUDENT_2"]["subject_id"], "role": "STUDENT"}
    made = call(room.client, "POST", f"/offerings/{room.oid}/members", admin, json=confirmed(room.client, "member-create", room.oid, member, admin))
    assert made.status_code == 200, made.text
    room.set_id, item, _ = published_set(room)

    def ok(reply):
        assert reply.status_code == 200, reply.text
        return reply.json()

    ok(call(room.client, "POST", f"/practice-items/{item}/attempts", room.student, json={"choices": ["b"]}))
    source = {"version_id": room.version_id, "page_no": 1, "kind": "PAGE"}
    text = {"problem": "Vấn đề", "idea": "Ý tưởng", "verification": "Cách kiểm"}
    topic = ok(call(room.client, "POST", "/me/idea-topics", room.student, json={"title": "Đồ án"}))
    room.card = ok(call(room.client, "POST", "/me/idea-cards", room.student, json=text | {"source": source, "topic_id": topic["id"]}))["id"]
    share = {"revision": 1, "recipient_ids": [room.accounts["STUDENT_2"]["subject_id"]]}
    room.share = ok(call(room.client, "POST", f"/me/idea-cards/{room.card}/shares", room.student,
                         json=confirmed(room.client, "idea-share-create", room.card, share, room.student)))["id"]
    ok(call(room.client, "PUT", f"/sessions/{room.sid}/page-feedback-window", room.teacher,
            json=confirmed(room.client, "feedback-window-open", room.sid,
                           {"closes_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()}, room.teacher)))
    ok(call(room.client, "POST", f"/sessions/{room.sid}/page-explanations", room.teacher,
            json={"version_id": room.version_id, "page_no": 1, "body": "Xem lại định nghĩa.", "category": "RETEACH"}))
    room.people = [person(room, "LECTURER", IdentityRole.LECTURER), person(room, "STUDENT", IdentityRole.STUDENT),
                   person(room, "STUDENT_2", IdentityRole.STUDENT), person(room, "SYSTEM_ADMIN", IdentityRole.SYSTEM_ADMIN)]
    return room


@pytest.fixture
def world(room):  # noqa: F811
    return build(room)


@pytest.fixture
def postgres_world(room, database):  # noqa: F811
    """The same class made through the API on PostgreSQL (a published set cannot be copied in afterwards: the database refuses)."""
    move_to_postgres(room, database)
    return build(room)


def reads(room):  # noqa: F811
    missing = "00000000-0000-7000-8000-000000000000"
    targets = {
        "idea_topics": [None], "idea_cards": [None], "idea_shares": [None], "shared_ideas": [None],
        "idea_card": [room.card, missing], "idea_recipients": [room.card], "shared_idea": [room.share, missing],
        "practice_sets": [room.sid], "practice_set": [room.set_id, missing], "practice_session": [room.set_id], "practice_stats": [room.set_id],
        "concepts": [room.oid], "my_mastery": [room.oid], "mastery_map": [room.oid], "tutor_settings": [room.oid, missing],
        "study_insights": [room.version_id], "version_changes": [room.version_id, missing],
        "page_explanations": [room.sid], "page_feedback": [room.version_id], "feedback_window": [room.sid], "feedback_summary": [room.sid]}
    assert set(targets) == set(READ_COLLECTIONS) - {ELSEWHERE_KIND}, "a new read needs a case here"
    return [(kind, target, {"page_no": 1} if kind == "page_feedback" else {}) for kind, values in targets.items() for target in values]


def answers(room):  # noqa: F811
    async def every():
        found = {}
        for actor in room.people:
            for kind, target, params in reads(room):
                try:
                    found[actor.external_subject, kind, target] = await room.service.query(actor, kind, target, **params)
                except LearningError as error:
                    found[actor.external_subject, kind, target] = (error.status, error.code)
            # Not a page of its own: the other lectures the assistant may point this person to.
            async with room.service.read_state(actor, ELSEWHERE_KIND) as state:
                found[actor.external_subject, ELSEWHERE_KIND, room.oid] = room.service._study_others(state, actor, "none", room.oid)
        return found
    return room.client.portal.call(every)


def compare(room):  # noqa: F811
    narrow, repository = answers(room), room.service.repository
    room.service.repository = WholeTenantOnly(repository)
    whole = answers(room)
    room.service.repository = repository
    assert narrow == whole
    good = {kind for (_, kind, _), value in narrow.items() if not isinstance(value, tuple)}
    assert good == set(READ_COLLECTIONS), "every read must have succeeded for somebody"
    return narrow


def suspended(room):  # noqa: F811
    async def status():
        async with room.service.repository.transaction() as state:
            return [grant["status"] for grant in state["idea_grants"].values()]
    return room.client.portal.call(status)


def lose_membership(room):  # noqa: F811
    async def change():
        async with room.service.repository.transaction() as state:
            for row in state["members"].values():
                if row["actor_subject_id"] == room.accounts["STUDENT_2"]["subject_id"]:
                    row["revision"] += 2
    room.client.portal.call(change)


def check_a_lapsed_share_is_suspended_for_good(room):  # noqa: F811
    reader = room.people[2]
    assert len(room.client.portal.call(room.service.query, reader, "shared_ideas")) == 1 and suspended(room) == ["ACTIVE"]
    lose_membership(room)
    assert room.client.portal.call(room.service.query, reader, "shared_ideas") == []
    assert suspended(room) == ["SUSPENDED"]


def test_sqlite_answers_are_the_same(world):
    compare(world)


def test_sqlite_a_lapsed_share_is_suspended_for_good(world):
    check_a_lapsed_share_is_suspended_for_good(world)


def test_a_read_that_uses_an_undeclared_collection_fails_instead_of_seeing_nothing(world):
    async def use():
        async with world.service.repository.read_snapshot(world.people[0], ("offerings",)) as state:
            assert set(state) == {"offerings"}
            return [pytest.raises(KeyError, state.get, "members", {}), pytest.raises(KeyError, state.__getitem__, "members")]
    world.client.portal.call(use)


@needs_postgres
def test_postgres_answers_are_the_same_without_the_tenant_lock(postgres_world, database):  # noqa: F811
    world, repository = postgres_world, postgres_world.service.repository
    # This database stops at migration 0032: concepts, tutor settings and study insights have no table and read as empty.
    compare(world)
    repository.pool = RecordingPool(database)
    answers(world)
    sent = repository.pool.statements
    assert not [s for s in sent if "advisory" in s or "FOR UPDATE" in s or s.lstrip().startswith(("INSERT", "UPDATE"))]
    whole = {s.split("learning.")[1].split(" ")[0] for s in whole_tenant_reads(sent)}
    assert whole <= {"idea_topics", "idea_cards", "idea_shares", "idea_grants", "version_change_revisions"}


@needs_postgres
def test_postgres_a_lapsed_share_is_suspended_for_good(postgres_world):
    check_a_lapsed_share_is_suspended_for_good(postgres_world)
