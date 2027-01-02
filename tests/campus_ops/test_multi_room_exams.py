"""An exam held in several rooms is stored as one row with location "A, B"; each of those rooms is busy, no other."""
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.service import CampusOpsService
from campus247.application.training.reads import load_external_occupancy
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import ICT, CampusOpsStore, OpsError
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.ports.identity import IdentityContext, IdentityRole

DAY = (datetime.now(ICT) + timedelta(days=3)).date()


def person(role, name):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1))


def utc(hour):
    moment = datetime(DAY.year, DAY.month, DAY.day, hour, tzinfo=ICT).astimezone(timezone.utc)
    return moment.isoformat().replace("+00:00", "Z")


@pytest.fixture()
def svc(tmp_path):
    service = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"))
    service._room_closure = lambda day: None
    with service.store.tx() as c:
        for code in ("Z9-20", "Z9-201", "Z9-202"):
            c.execute("INSERT INTO ops_rooms(id,code,name,building,floor,capacity,kind,features,status,source) "
                      "VALUES(?,?,?,'Z9',2,60,'lecture','[]','ACTIVE','T')", ("room-" + code, code, code))
    return service


def add_exam(svc, location):
    with svc.store.tx() as c:
        for owner in ("SV1", "SV2"):  # one row per student: the room is still busy once
            c.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,
                         created_at,updated_at) VALUES(?,?,'EXAM','IT1','Thi',?,?,?,'x','','T','x','x')""",
                      ("exam-" + owner, owner, utc(9), utc(11), location))


def preview(svc, who, code):
    return svc.preview_booking(who, {"room_id": "room-" + code, "date": DAY.isoformat(), "start": "09:00", "end": "10:00",
                                     "purpose": "Dạy bù học phần", "attendees": 10})


def test_every_room_of_the_exam_is_busy_and_only_those(svc):
    add_exam(svc, "Z9-201, Z9-202")
    busy = {code: [b["type"] for b in svc.availability("room-" + code, DAY.isoformat())["busy"]] for code in ("Z9-20", "Z9-201", "Z9-202")}
    assert busy == {"Z9-20": [], "Z9-201": ["EXAM"], "Z9-202": ["EXAM"]}
    many = svc.availability_many(["room-Z9-20", "room-Z9-201", "room-Z9-202"], DAY.isoformat())["items"]
    assert {i["room"]["id"].removeprefix("room-"): [b["type"] for b in i["busy"]] for i in many} == busy


def test_a_request_for_an_exam_room_is_refused_at_preview_and_confirm(svc):
    lecturer = person(IdentityRole.LECTURER, "GV")
    early = preview(svc, lecturer, "Z9-202")
    assert early["can_confirm"]
    add_exam(svc, "Z9-201, Z9-202")
    assert not preview(svc, lecturer, "Z9-202")["can_confirm"]
    with pytest.raises(OpsError) as e:
        svc.confirm_booking(lecturer, early["preview_id"], "k1")
    assert e.value.code == "SLOT_TAKEN"
    assert preview(svc, lecturer, "Z9-20")["can_confirm"]


def test_a_pending_request_cannot_be_approved_over_a_later_exam(svc):
    lecturer, officer = person(IdentityRole.LECTURER, "GV"), person(IdentityRole.SUPPORT_OFFICER, "CB")
    booking = svc.confirm_booking(lecturer, preview(svc, lecturer, "Z9-201")["preview_id"], "k1")
    add_exam(svc, "Z9-201, Z9-202")
    with pytest.raises(OpsError) as e:
        svc.decide_room_request(officer, booking["id"], "APPROVE", "")
    assert e.value.code == "SLOT_TAKEN"


def test_the_timetable_sees_every_room_of_an_exam_it_did_not_publish(svc):
    ensure_training_schema(svc.store)
    add_exam(svc, "Z9-201, Z9-202")
    # The sample data of the store has exams on fixed days: on some days one of them is held at this hour too.
    held = [h for h in load_external_occupancy(svc.store, utc(8), utc(12)) if h["room_code"].startswith("Z9-")]
    assert sorted(h["room_code"] for h in held) == ["Z9-201", "Z9-202"]
    assert len({h["ref"] for h in held}) == 2
