"""Rules the 16/12 audit of the remaining features added to the learning entry: times outside any real year are a 422 (they
crashed the request before), and a page-feedback window, which cannot be edited once open, closes within one term."""
from datetime import UTC, datetime, timedelta

import pytest

from test_session_revocation_boundary import Class, call, env, make_pdf  # noqa: F401


@pytest.fixture
def room(env):
    room = Class(env[0])
    material = room.material()
    room.version_id = room.upload_and_publish(material["id"], make_pdf(2))
    room.service.page_feedback_offerings = frozenset({room.oid})
    return room


def preview(room, action, target, payload):
    return call(room.client, "POST", "/action-previews", room.teacher, json={"action": action, "target_id": target, "payload": payload})


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+07:00", "9999-12-31T23:59:00-05:00", "1900-01-01T00:00:00Z"])
def test_a_time_outside_any_real_year_is_refused_not_a_crash(room, value):
    for action, target, payload in (("feedback-window-open", room.sid, {"closes_at": value}),
                                    ("session-update", room.sid, {"starts_at": value, "revision": 1})):
        reply = preview(room, action, target, payload)
        assert reply.status_code == 422, (action, reply.status_code, reply.text)
    put = call(room.client, "PUT", f"/sessions/{room.sid}/page-feedback-window", room.teacher, json={"closes_at": value})
    assert put.status_code == 422, put.text


def test_a_feedback_window_closes_within_one_term(room):
    far = (datetime.now(UTC) + timedelta(days=400)).isoformat()
    from test_session_revocation_boundary import confirmed
    near = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    refused = call(room.client, "PUT", f"/sessions/{room.sid}/page-feedback-window", room.teacher,
                   json=confirmed(room.client, "feedback-window-open", room.sid, {"closes_at": far}, room.teacher))
    assert refused.status_code == 422 and refused.json()["code"] == "FEEDBACK_INVALID_CUTOFF"
    opened = call(room.client, "PUT", f"/sessions/{room.sid}/page-feedback-window", room.teacher,
                  json=confirmed(room.client, "feedback-window-open", room.sid, {"closes_at": near}, room.teacher))
    assert opened.status_code == 200, opened.text


def test_the_mastery_map_export_never_starts_a_cell_with_a_formula():
    from campus247.presentation.learning_tutor import map_csv
    text = map_csv({"concepts": [{"label": '=HYPERLINK("http://x","bấm")', "students": 7, "bands": {"MASTERED": 3}, "needs_review_rate": 0.2},
                                 {"label": "Khóa chính", "students": 7, "bands": {}, "needs_review_rate": None}]})
    rows = text.splitlines()
    assert rows[1].startswith("\"'=HYPERLINK") or rows[1].startswith("'=HYPERLINK")
    assert rows[2].startswith("Khóa chính,")


def test_a_page_marked_twice_has_one_mark_and_it_can_be_taken_off(room):
    def mark(**over):
        return call(room.client, "POST", "/me/bookmarks", room.teacher, json={"version_id": room.version_id, "page_no": 1, "label": "Trang 1", **over})

    def marks():
        return call(room.client, "GET", f"/me/bookmarks?version_id={room.version_id}", room.teacher).json()["items"]

    first = mark()
    assert first.status_code in (200, 201) and mark().json()["id"] == first.json()["id"] and len(marks()) == 1
    mark(label="Định nghĩa")
    mark(page_no=2)
    assert len(marks()) == 3
    off = call(room.client, "PATCH", f"/me/bookmarks/{first.json()['id']}", room.teacher, json={"status": "ARCHIVED", "revision": 1})
    assert off.status_code == 200 and len(marks()) == 2
    assert mark().json()["id"] != first.json()["id"] and len(marks()) == 3
