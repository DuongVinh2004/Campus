"""The rules of a class that the audit of 2026-12-23 found missing or half there, on both stores.

Everything goes through the real HTTP entry with synthetic accounts. The PostgreSQL half needs the local cluster
(CAMPUS247_LEARNING_PG_TEST=1); three of the findings only existed there.
"""
import os
from datetime import UTC, datetime, timedelta

import pytest
from campus247.application.training.learning_sync import TRAINING_SYNC_SUBJECT
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityContext, IdentityRole
from test_practice_http import add_item, make_set, publish, published_set, room  # noqa: F401
from test_practice_postgres import CONNECTION, database, move_to_postgres  # noqa: F401
from test_session_revocation_boundary import call, confirmed, env  # noqa: F401

POSTGRES = os.environ.get("CAMPUS247_LEARNING_PG_TEST") == "1" and CONNECTION.is_file()


@pytest.fixture(params=["sqlite", "postgres"])
def place(request, room):  # noqa: F811
    """One class with a published lecture and both students in it."""
    if request.param == "postgres":
        if not POSTGRES:
            pytest.skip("needs the local PostgreSQL; set CAMPUS247_LEARNING_PG_TEST=1")
        move_to_postgres(room, request.getfixturevalue("database"))
    room.admin, room.other = room.headers["SYSTEM_ADMIN"], room.headers["STUDENT_2"]
    member = {"actor_subject_id": room.accounts["STUDENT_2"]["subject_id"], "role": "STUDENT"}
    ok(call(room.client, "POST", f"/offerings/{room.oid}/members", room.admin,
            json=confirmed(room.client, "member-create", room.oid, member, room.admin)))
    room.bell = []
    room.service.inbox = room.bell.extend
    return room


def ok(reply):
    assert reply.status_code == 200, reply.text
    return reply.json()


def refused(reply, status, code=None):
    assert reply.status_code == status, reply.text
    if code:
        assert reply.json()["code"] == code, reply.text


def ask(room, who, visibility="PRIVATE_TO_INSTRUCTORS", body="Vì sao dầm bị võng?"):  # noqa: F811
    return ok(call(room.client, "POST", f"/versions/{room.version_id}/questions", who, json={"page_no": 1, "body": body, "visibility": visibility}))


def answer(room, who, question, body="Xem trang 1."):  # noqa: F811
    return ok(call(room.client, "POST", f"/questions/{question['id']}/replies", who, json={"body": body, "question_revision": question["revision"]}))


def questions(room, who):  # noqa: F811
    return ok(call(room.client, "GET", f"/versions/{room.version_id}/questions", who))["items"]


def updates(room, who):  # noqa: F811
    return ok(call(room.client, "GET", "/me/notifications?limit=100", who))["items"]


def change(room, edit):  # noqa: F811
    async def run():
        async with room.service.repository.transaction() as state:
            return edit(state)
    return room.client.portal.call(run)


def set_class(room, action):  # noqa: F811
    revision = next(o for o in ok(call(room.client, "GET", "/admin/offerings", room.admin))["items"] if o["id"] == room.oid)["revision"]
    body = confirmed(room.client, action, room.oid, {"revision": revision}, room.admin)
    return call(room.client, "POST", f"/offerings/{room.oid}/{action}", room.admin, json=body)


# ------------------------------------------------------------------------------------------------------ L-a: null in a change
@pytest.mark.parametrize("field", ["title", "description", "visibility"])
def test_null_is_not_a_value_a_change_can_write(room, field):  # noqa: F811
    material = room.material()
    refused(call(room.client, "PATCH", f"/materials/{material['id']}", room.teacher, json={field: None, "revision": 1}), 422, "VALIDATION_FAILED")
    assert ok(call(room.client, "GET", f"/materials/{material['id']}", room.teacher))[field] == material[field]


def test_a_reading_instruction_and_a_session_refuse_null_and_a_start_time_can_still_be_cleared(room):  # noqa: F811
    made = ok(call(room.client, "POST", f"/sessions/{room.sid}/reading-instructions", room.teacher,
                   json={"version_id": room.version_id, "page_ranges": [{"start": 1, "end": 1}], "purpose": "Đọc trước"}))
    for field in ("questions", "page_ranges", "timing", "purpose", "status"):
        refused(call(room.client, "PATCH", f"/reading-instructions/{made['id']}", room.teacher, json={field: None, "revision": 1}), 422)
    refused(call(room.client, "PATCH", f"/sessions/{room.sid}", room.teacher, json={"title": None, "revision": 1}), 422)
    assert ok(call(room.client, "PATCH", f"/sessions/{room.sid}", room.teacher, json={"starts_at": None, "revision": 1}))["starts_at"] is None


# ------------------------------------------------------------------------------------------------- L-b: who hears of an answer
def test_the_lecturer_hears_when_the_person_who_asked_goes_on(place):
    question = ask(place, place.student)
    assert [u["event_type"] for u in updates(place, place.teacher)] == ["QUESTION_CREATED"]
    answer(place, place.teacher, question)
    assert updates(place, place.student)[0]["event_type"] == "QUESTION_REPLIED"
    answer(place, place.student, question, "Còn trường hợp dầm liên tục thì sao?")
    assert [u["event_type"] for u in updates(place, place.teacher)] == ["QUESTION_REPLIED", "QUESTION_CREATED"]  # the newest first


def test_a_classmate_who_answered_hears_the_follow_up_but_not_after_the_question_turned_private(place):
    question = ask(place, place.student, "CLASS")
    answer(place, place.other, question)
    answer(place, place.student, question, "Cảm ơn, còn câu b?")
    assert [u["event_type"] for u in updates(place, place.other) if u.get("event_type")] == ["QUESTION_REPLIED", "QUESTION_CREATED"]
    payload = {"visibility": "PRIVATE_TO_INSTRUCTORS", "revision": question["revision"]}
    private = ok(call(place.client, "PATCH", f"/questions/{question['id']}", place.student,
                      json=confirmed(place.client, "question-update", question["id"], payload, place.student)))
    place.bell.clear()
    answer(place, place.student, private, "Em hỏi riêng thầy cô.")
    assert {m["subject_id"] for m in place.bell} == {place.accounts["LECTURER"]["subject_id"]}


def test_the_publisher_is_not_told_and_the_time_of_reading_is_the_servers(place):
    from test_session_revocation_boundary import make_pdf
    material = place.material("Bài giảng hai")
    place.upload_and_publish(material["id"], make_pdf(2))
    assert [u["title"] for u in updates(place, place.teacher)] == []
    news = updates(place, place.student)[0]
    assert news["title"] == "Bài giảng hai"
    read = ok(call(place.client, "PATCH", f"/me/notifications/{news['id']}", place.student, json={"read_at": "2099-01-01T00:00:00Z", "revision": 1}))
    assert abs(datetime.fromisoformat(read["read_at"]) - datetime.now(UTC)) < timedelta(minutes=1)
    again = ok(call(place.client, "PATCH", f"/me/notifications/{news['id']}", place.student, json={"read_at": "2020-01-01T00:00:00Z", "revision": 2}))
    assert again["read_at"] == read["read_at"]


def test_the_bell_gets_what_people_wait_for_with_a_link_that_opens_it(place):
    lecturer, student, other = (place.accounts[name]["subject_id"] for name in ("LECTURER", "STUDENT", "STUDENT_2"))
    question = ask(place, place.student, "CLASS")
    assert [(m["subject_id"], m["title"]) for m in place.bell] == [(lecturer, "Câu hỏi mới của lớp")]  # not the bell of every classmate
    assert place.bell[0]["link"] == f"/learning?version_id={place.version_id}&page_no=1&session_id={place.sid}&question_id={question['id']}"
    place.bell.clear()
    reply = answer(place, place.other, question)
    assert [(m["subject_id"], m["title"]) for m in place.bell] == [(student, "Câu hỏi của bạn có trả lời")]
    place.bell.clear()
    ok(call(place.client, "POST", f"/replies/{reply['id']}/endorse", place.teacher, json={}))
    assert [(m["subject_id"], m["title"]) for m in place.bell] == [(other, "Giảng viên xác nhận câu trả lời của bạn")]


def test_a_bell_that_fails_does_not_undo_the_answer(place):
    def broken(messages):
        raise OSError("disk full")
    place.service.inbox = broken
    question = ask(place, place.student)
    answer(place, place.teacher, question)
    assert questions(place, place.student)[0]["replies"][0]["body"] == "Xem trang 1."


# --------------------------------------------------------------------------------------------- L-c: words that should not stay
def test_the_lecturer_takes_down_a_question_and_its_author_reads_why(place):
    question = ask(place, place.student, "CLASS", "Nội dung không phù hợp")
    place.bell.clear()
    refused(call(place.client, "PATCH", f"/questions/{question['id']}", place.teacher, json={"body": "Sửa hộ", "revision": 1}), 403)
    refused(call(place.client, "PATCH", f"/questions/{question['id']}", place.other, json={"status": "ARCHIVED", "revision": 1}), 404)
    gone = {"status": "ARCHIVED", "revision": 1, "reason": "Không liên quan đến bài học."}
    ok(call(place.client, "PATCH", f"/questions/{question['id']}", place.teacher, json=gone))
    assert questions(place, place.student) == questions(place, place.other) == questions(place, place.teacher) == []
    told = updates(place, place.student)[0]
    assert (told["event_type"], told["reason"]) == ("QUESTION_REMOVED", "Không liên quan đến bài học.")
    assert [(m["subject_id"], m["title"]) for m in place.bell] == [(place.accounts["STUDENT"]["subject_id"], "Giảng viên đã gỡ câu hỏi của bạn")]
    assert "Không liên quan đến bài học." in place.bell[0]["body"]
    refused(call(place.client, "PATCH", f"/questions/{question['id']}", place.student, json={"status": "ACTIVE", "revision": 2}), 409, "QUESTION_REMOVED")


def test_a_reply_is_withdrawn_by_its_author_or_taken_down_by_the_lecturer(place):
    question = ask(place, place.student, "CLASS")
    first, second = answer(place, place.other, question, "Sai rồi"), answer(place, place.other, question, "Xem lại chương 2")
    refused(call(place.client, "PATCH", f"/replies/{first['id']}", place.student, json={"status": "ARCHIVED", "revision": 1}), 404)  # not theirs
    ok(call(place.client, "PATCH", f"/replies/{first['id']}", place.other, json={"status": "ARCHIVED", "revision": 1}))
    assert not [u for u in updates(place, place.other) if u.get("event_type") == "REPLY_REMOVED"]  # they did it themselves
    ok(call(place.client, "PATCH", f"/replies/{second['id']}", place.teacher, json={"status": "ARCHIVED", "revision": 1}))
    assert [r["replies"] for r in questions(place, place.student)] == [[]]
    assert updates(place, place.other)[0]["event_type"] == "REPLY_REMOVED"
    refused(call(place.client, "PATCH", f"/replies/{second['id']}", place.teacher, json={"status": "ARCHIVED", "revision": 2}), 409)


def test_only_a_lecturer_gives_a_reason_and_a_question_can_be_withdrawn_by_its_author(place):
    question = ask(place, place.student)
    refused(call(place.client, "PATCH", f"/questions/{question['id']}", place.student, json={"status": "ARCHIVED", "revision": 1, "reason": "x"}), 422)
    ok(call(place.client, "PATCH", f"/questions/{question['id']}", place.student, json={"status": "ARCHIVED", "revision": 1}))
    assert questions(place, place.teacher) == []


# ------------------------------------------------------------------------------------------- L-d and L-g: a class that has ended
def test_an_archived_class_is_read_only_until_it_is_opened_again(place):
    question = ask(place, place.student, "CLASS")
    note = ok(call(place.client, "POST", "/me/annotations", place.student, json={"version_id": place.version_id, "page_no": 1, "body": "Ghi chú"}))
    share = confirmed(place.client, "annotation-share", note["id"], {"revision": 1}, place.student)
    ok(set_class(place, "archive"))
    refused(call(place.client, "POST", f"/versions/{place.version_id}/questions", place.student, json={"page_no": 1, "body": "Còn hỏi được?"}), 409, "CLASS_ARCHIVED")
    refused(call(place.client, "POST", f"/questions/{question['id']}/replies", place.teacher, json={"body": "x", "question_revision": 1}), 409, "CLASS_ARCHIVED")
    refused(call(place.client, "POST", f"/me/annotations/{note['id']}/share", place.student, json=share), 409, "CLASS_ARCHIVED")
    refused(call(place.client, "PATCH", f"/questions/{question['id']}", place.student, json={"body": "Sửa", "revision": 1}), 409, "CLASS_ARCHIVED")
    assert len(questions(place, place.student)) == 1  # what was said stays readable
    refused(set_class(place, "archive"), 409, "INVALID_STATE")
    ok(set_class(place, "restore"))
    refused(set_class(place, "restore"), 409, "INVALID_STATE")
    answer(place, place.teacher, question)


def test_only_the_catalogue_roles_open_a_class_again(place):
    ok(set_class(place, "archive"))
    for who in (place.teacher, place.student):
        refused(call(place.client, "POST", "/action-previews", who, json={"action": "restore", "target_id": place.oid, "payload": {"revision": 2}}), 403)


def test_the_lecturer_moderates_after_the_class_has_ended(place):
    question = ask(place, place.student, "CLASS", "Nội dung không phù hợp")
    ok(set_class(place, "archive"))
    ok(call(place.client, "PATCH", f"/questions/{question['id']}", place.teacher, json={"status": "ARCHIVED", "revision": 1}))
    assert questions(place, place.other) == []


# ----------------------------------------------------------------------------------------------- L-e: practice sets have an end
def test_a_published_set_can_be_retired_and_students_stop_seeing_it(place):
    set_id, choice, _ = published_set(place)
    ok(call(place.client, "POST", f"/practice-items/{choice}/attempts", place.student, json={"choices": ["b"]}))
    revision = ok(call(place.client, "GET", f"/practice-sets/{set_id}", place.teacher))["revision"]
    refused(call(place.client, "POST", f"/practice-sets/{set_id}/retirement", place.student, json={"revision": revision}), 403)
    refused(call(place.client, "POST", f"/practice-sets/{set_id}/retirement", place.teacher, json={"revision": revision - 1}), 409, "REVISION_CONFLICT")
    assert ok(call(place.client, "POST", f"/practice-sets/{set_id}/retirement", place.teacher, json={"revision": revision}))["status"] == "RETIRED"
    assert ok(call(place.client, "GET", f"/sessions/{place.sid}/practice-sets", place.student))["items"] == []
    refused(call(place.client, "GET", f"/practice-sets/{set_id}/session", place.student), 404)
    refused(call(place.client, "POST", f"/practice-items/{choice}/attempts", place.student, json={"choices": ["a"]}), 404)
    kept = ok(call(place.client, "GET", f"/practice-sets/{set_id}", place.teacher))
    assert (kept["status"], len(kept["items"])) == ("RETIRED", 2)
    refused(call(place.client, "POST", f"/practice-sets/{set_id}/retirement", place.teacher, json={"revision": revision + 1}), 409, "INVALID_SET_STATE")


def test_a_question_can_be_taken_out_of_a_draft_and_never_out_of_a_published_set(place):
    draft = make_set(place)
    refused(call(place.client, "POST", f"/practice-sets/{draft['id']}/retirement", place.teacher, json={"revision": 1}), 409, "INVALID_SET_STATE")
    wrong = ok(add_item(place, draft["id"], draft["revision"], prompt="Câu gõ nhầm", citations=[{"page_no": 1, "quote": "Câu này không có trong tài liệu"}]))
    good = ok(add_item(place, draft["id"], wrong["set_revision"]))
    refused(publish(place, draft["id"], good["set_revision"]), 422, "CITATIONS_NOT_ON_PAGE")
    refused(call(place.client, "POST", f"/practice-items/{wrong['id']}/removal", place.student, json={"revision": good["set_revision"]}), 403)
    gone = ok(call(place.client, "POST", f"/practice-items/{wrong['id']}/removal", place.teacher, json={"revision": good["set_revision"]}))
    refused(call(place.client, "POST", f"/practice-items/{wrong['id']}/removal", place.teacher, json={"revision": gone["set_revision"]}), 409)
    refused(add_item(place, draft["id"], gone["set_revision"], item_id=wrong["id"]), 404)
    shown = ok(call(place.client, "GET", f"/practice-sets/{draft['id']}", place.teacher))
    assert [i["id"] for i in shown["items"]] == [good["id"]]
    ok(publish(place, draft["id"], gone["set_revision"]))
    seen = ok(call(place.client, "GET", f"/practice-sets/{draft['id']}/session", place.student))
    assert [i["id"] for i in seen["items"]] == [good["id"]]
    refused(call(place.client, "POST", f"/practice-items/{good['id']}/removal", place.teacher, json={"revision": gone["set_revision"] + 1}), 409, "INVALID_SET_STATE")


# ------------------------------------------------------------------------------------------------- L-f: an abandoned presentation
def present(room):  # noqa: F811
    return call(room.client, "POST", f"/offerings/{room.oid}/presentations", room.teacher, json={"version_id": room.version_id})


def test_another_lecturer_ends_a_presentation_its_host_left_open(place):
    live = ok(present(place))
    refused(present(place), 409, "PRESENTATION_ACTIVE")
    change(place, lambda s: s["presentations"][live["id"]].update(host_id="someone-else"))
    refused(call(place.client, "POST", f"/presentations/{live['id']}/position", place.teacher, json={"page_no": 1, "sequence": 1}), 404)  # not theirs to steer
    refused(call(place.client, "POST", f"/presentations/{live['id']}/end", place.student, json={}), 403)
    assert ok(call(place.client, "POST", f"/presentations/{live['id']}/end", place.teacher, json={}))["status"] == "ENDED"
    refused(call(place.client, "POST", f"/presentations/{live['id']}/end", place.teacher, json={}), 409, "PRESENTATION_ENDED")
    ok(present(place))


def test_a_presentation_nobody_moved_for_hours_is_over(place):
    live = ok(present(place))
    old = (datetime.now(UTC) - timedelta(hours=7)).isoformat().replace("+00:00", "Z")
    change(place, lambda s: s["presentations"][live["id"]].update(created_at=old))
    assert ok(call(place.client, "GET", f"/offerings/{place.oid}/presentations", place.student))["items"] == []
    following = ok(present(place))
    assert change(place, lambda s: s["presentations"][live["id"]]["status"]) == "ENDED"
    assert [r["id"] for r in ok(call(place.client, "GET", f"/offerings/{place.oid}/presentations", place.student))["items"]] == [following["id"]]


# ---------------------------------------------------------------------------------------------- L-h: who may take the file home
def test_the_lecturer_decides_whether_students_download_the_file(place):
    path = f"/versions/{place.version_id}/download"
    assert call(place.client, "GET", path, place.student).status_code == 200
    for who, status in ((place.student, 403), (place.admin, 404)):
        refused(call(place.client, "PATCH", f"/offerings/{place.oid}", who, json={"download_allowed": False, "revision": 1}), status)
    row = ok(call(place.client, "PATCH", f"/offerings/{place.oid}", place.teacher, json={"download_allowed": False, "revision": 1}))
    assert (row["download_allowed"], row["revision"]) == (False, 2)
    refused(call(place.client, "GET", path, place.student), 403, "DOWNLOAD_DISABLED")
    # The switch is about the students: a lecturer of the class still gets the file back.
    assert call(place.client, "GET", path, place.teacher).status_code == 200
    can = {who: ok(call(place.client, "GET", f"/versions/{place.version_id}", actor))["capabilities"]["download"]
           for who, actor in (("lecturer", place.teacher), ("student", place.student))}
    assert can == {"lecturer": True, "student": False}
    refused(call(place.client, "PATCH", f"/offerings/{place.oid}", place.teacher, json={"download_allowed": True, "revision": 1}), 409)


# --------------------------------------------------------------------- what only the PostgreSQL store got wrong (its narrowed reads)
def office(room, role, subject=None):  # noqa: F811
    now = datetime.now(UTC)
    return IdentityContext(subject or generate_uuid7(), role.value, "test", (role,), role.value, now, now + timedelta(hours=1),
                           tenant_id=room.service.tenant_id, session_id=generate_uuid7())


def test_the_training_office_reads_the_catalogue_it_keeps(place):
    officer = office(place, IdentityRole.TRAINING_OFFICER)

    def read(kind, target=None):
        return place.client.portal.call(place.service.query, officer, kind, target)

    assert len(read("terms")) == len(read("courses")) == len(read("admin_offerings")) == 1
    assert len(read("members", place.oid)) == 3


def test_the_timetable_sync_sees_the_sessions_it_must_not_create_twice(place):
    sync = office(place, IdentityRole.SYSTEM_ADMIN, TRAINING_SYNC_SUBJECT)
    place.service.schedule_sync_subjects = frozenset({TRAINING_SYNC_SUBJECT})
    assert [row["id"] for row in place.client.portal.call(place.service.query, sync, "sessions", place.oid)] == [place.sid]
    refused(call(place.client, "GET", f"/offerings/{place.oid}/sessions", place.admin), 404)  # an administrator outside the class still may not


def test_the_copy_of_ones_data_includes_a_class_one_has_left(place):
    question = ask(place, place.student, body="Câu hỏi của tôi")
    answer(place, place.student, question, "Tôi hỏi thêm")
    place.service.practice_offerings = frozenset({place.oid})
    _, choice, _ = published_set(place)
    ok(call(place.client, "POST", f"/practice-items/{choice}/attempts", place.student, json={"choices": ["a"]}))
    member = next(m for m in ok(call(place.client, "GET", f"/offerings/{place.oid}/members", place.admin))["items"]
                  if m["actor_subject_id"] == place.accounts["STUDENT"]["subject_id"])
    left = confirmed(place.client, "member-update", member["id"], {"status": "INACTIVE", "revision": member["revision"]}, place.admin)
    ok(call(place.client, "PATCH", f"/offerings/{place.oid}/members/{member['id']}", place.admin, json=left))
    me = office(place, IdentityRole.LECTURER, place.accounts["STUDENT"]["subject_id"])
    mine = place.client.portal.call(place.service.own_records, me)
    assert [row["status"] for row in mine["classes"]] == ["INACTIVE"] and mine["classes"][0]["class"] == "Revocation"
    assert [row["body"] for row in mine["questions"]] == ["Câu hỏi của tôi"] and mine["questions"][0]["lecture"]
    assert [row["body"] for row in mine["replies"]] == ["Tôi hỏi thêm"]
    assert len(mine["practice_answers"]) == 1 and mine["practice_answers"][0]["question"]
