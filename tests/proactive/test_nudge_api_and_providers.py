"""F6: real providers over the ops tables, the HTTP routes, and the hand-over from the old exam reminder."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "announcements"))
from ann_helpers import NOW, demo_accounts, draft, make_service, person, sid  # noqa: E402

from campus247.application.features.service import FeatureService  # noqa: E402
from campus247.application.proactive.engine import ProactiveEngine  # noqa: E402
from campus247.application.proactive.providers import AnnouncementProvider, TicketProvider  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402
from campus247.presentation.campus_ops import register_ops_errors  # noqa: E402
from campus247.presentation.nudges import create_nudges_router  # noqa: E402

OFFICER = person(sid(1000), IdentityRole.SUPPORT_OFFICER)


def setup(tmp_path):
    svc, store, clock = make_service(tmp_path)
    created = svc.create_draft(OFFICER, draft(requires_ack=True, ack_deadline=(NOW + timedelta(days=2)).isoformat(), priority="URGENT"))
    pv = svc.publish_preview(OFFICER, created["id"])
    svc.publish_confirm(OFFICER, pv["preview_id"], pv["confirmation_token"], "k")
    engine = ProactiveEngine(store, [AnnouncementProvider(store), TicketProvider(store)], clock=clock, subjects=lambda: [sid(n) for n in range(1, 41)])
    return svc, store, clock, engine, created["id"]


def test_announcement_signals_show_up_and_disappear_when_handled(tmp_path):
    svc, store, clock, engine, ann = setup(tmp_path)
    kinds = {i["kind"] for i in engine.today(sid(1))}
    assert kinds == {"ANNOUNCEMENT_ACK"}  # urgent-unread only counts after two hours
    clock.now = NOW + timedelta(hours=3)
    assert {i["kind"] for i in engine.today(sid(1))} == {"ANNOUNCEMENT_ACK", "ANNOUNCEMENT_URGENT_UNREAD"}
    svc.get(person(sid(1), IdentityRole.STUDENT), ann)
    svc.ack(person(sid(1), IdentityRole.STUDENT), ann)
    assert engine.today(sid(1)) == []  # read and acknowledged at the source: no longer a task
    assert engine.today(sid(2)) != []
    assert engine.run_once()["sent"] >= 1


def test_ticket_needing_information_becomes_a_task(tmp_path):
    svc, store, clock, engine, _ = setup(tmp_path)
    with store.tx() as c:
        c.execute("INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,created_at,updated_at,idempotency_key) "
                  "VALUES('t1','TK-1',?,'x','S1','GENERAL_SUPPORT','Xin giấy xác nhận','s','{}','NEED_INFO',?,?,'k')", (sid(3), NOW.isoformat(), NOW.isoformat()))
    assert any(i["kind"] == "TICKET_NEED_INFO" and i["key"] == "ticket:t1" for i in engine.today(sid(3)))
    assert not any(i["key"] == "ticket:t1" for i in engine.today(sid(4)))


def test_a_case_sent_back_again_and_an_exam_that_moves_are_reminded_about_again(tmp_path):
    from campus247.application.proactive.providers import ExamProvider
    _, store, clock, _, _ = setup(tmp_path)
    clock.now = NOW.replace(hour=3)  # 10:00 in Vietnam
    engine = ProactiveEngine(store, [TicketProvider(store), ExamProvider(store, lambda: lambda owner: sid(3))], clock=clock, subjects=lambda: [sid(3)])

    def asked(at, event):
        with store.tx() as c:
            c.execute("INSERT INTO ops_ticket_events(id,ticket_id,actor_subject_id,actor_role,actor_display,kind,body,visibility,created_at) "
                      "VALUES(?,'t1','o','SUPPORT_OFFICER','CB','STATUS_CHANGE','','PUBLIC',?)", (event, at.isoformat()))

    def keys():
        return [i["key"] for i in engine.today(sid(3))]

    with store.tx() as c:
        c.execute("INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,created_at,updated_at,idempotency_key) "
                  "VALUES('t1','TK-1',?,'x','S1','GENERAL_SUPPORT','Xin giấy xác nhận','s','{}','NEED_INFO',?,?,'k')", (sid(3), NOW.isoformat(), NOW.isoformat()))
    asked(clock.now, "e1")
    [first] = engine.today(sid(3))
    assert first["due_at"] is None and first["urgency"] == "HIGH"  # nothing closes the case: no deadline is made up
    engine.mark(sid(3), first["key"], "DONE")
    assert keys() == []
    clock.now += timedelta(days=2)
    asked(clock.now, "e2")  # answered, then sent back once more
    [second] = keys()
    assert second != first["key"] and engine.run_once()["sent"] == 1
    engine.mark(sid(3), second, "DONE")
    clock.now += timedelta(days=7)
    assert keys() == [second + ":w1"]
    engine.mark(sid(3), second + ":w1", "DONE")

    starts = clock.now + timedelta(hours=20)
    with store.tx() as c:
        c.execute("DELETE FROM ops_schedule")
        c.execute("INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at) "
                  "VALUES('x1','S1','EXAM','MATH','Toán',?,?,'A1','','','t',?,?)",
                  tuple(m.isoformat().replace("+00:00", "Z") for m in (starts, starts + timedelta(hours=2), clock.now, clock.now)))
    assert engine.run_once()["sent"] == 1
    engine.mark(sid(3), keys()[0], "DONE")
    with store.tx() as c:
        c.execute("UPDATE ops_schedule SET starts_at=? WHERE id='x1'", ((starts + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),))
    assert len(keys()) == 1 and engine.run_once()["sent"] == 1


def build_client(engine):
    app = FastAPI()
    register_ops_errors(app)
    app.include_router(create_nudges_router(engine))

    @app.middleware("http")
    async def who(request, call_next):
        name = request.headers.get("x-user")
        if name:
            request.state.identity = person(name, IdentityRole.STUDENT)
        return await call_next(request)

    return TestClient(app)


def test_routes_done_snooze_restore_preferences_and_ownership(tmp_path):
    _, _, _, engine, ann = setup(tmp_path)
    c, h = build_client(engine), {"x-user": sid(1)}
    key = c.get("/v1/nudges/today", headers=h).json()["items"][0]["key"]
    assert c.post(f"/v1/nudges/{key}/snooze", json={"hours": 5}, headers=h).status_code == 422
    assert c.post(f"/v1/nudges/{key}/snooze", json={"hours": 3}, headers=h).status_code == 200
    assert c.get("/v1/nudges/today", headers=h).json()["items"] == []
    assert c.post(f"/v1/nudges/{key}/restore", headers=h).status_code == 200
    assert c.post(f"/v1/nudges/{key}/done", headers=h).status_code == 200
    assert c.get("/v1/nudges/today", headers=h).json()["items"] == []
    assert c.post(f"/v1/nudges/{key}/done", headers={"x-user": sid(99)}).status_code == 404  # not their task
    assert c.put("/v1/nudges/preferences", json={"preferences": {"DIGEST": True, "PRACTICE_DUE": True}}, headers=h).json()["preferences"]["DIGEST"] is True
    assert c.put("/v1/nudges/preferences", json={"preferences": {"NOPE": True}}, headers=h).status_code == 422
    assert c.get("/v1/nudges/today").status_code == 401


def test_old_exam_reminder_stops_when_nudges_turn_on():
    off = FeatureService()
    assert off.job_enabled("exam_reminders")
    on = FeatureService(profile_values={"announcements.publish": False, "proactive.nudges": True})
    assert not on.job_enabled("exam_reminders") and on.job_enabled("proactive_nudges") is True
    assert not on.job_enabled("exit_ticket_reminders")  # the nudge for a closing exit ticket replaces it the same way
