"""Publishing into ops_schedule: stable ids on rerun, rows that already started never change, PERSONAL never touched,
dropped sessions soft-deleted and restorable, new rows only from now on."""
import json
from datetime import UTC, datetime

import pytest
from campus247.application.training.materializer import compare, materialize
from campus247.infrastructure.repositories import training_demo_import as importer
from campus247.infrastructure.repositories.sqlite_training import SqliteTimetableSource

NOW = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)  # mid HK1: weeks 1-8 are past
CUT = "2026-11-01T00:00:00+00:00"


def clock():
    return NOW


def snapshot(store):
    return {r["id"]: r for r in store.query("SELECT * FROM ops_schedule")}


@pytest.fixture()
def imported(demo_ops, days_off):
    store, members, _, personal = demo_ops
    importer.run(store, members, days_off)
    source = SqliteTimetableSource(store)
    return store, source, source.term_ids(), personal


def test_rerun_keeps_every_id_and_changes_nothing(imported):
    store, source, terms, _ = imported
    before = snapshot(store)
    first = materialize(store, source, terms, clock=clock)
    second = materialize(store, source, terms, clock=clock)
    assert first["inserted"] == first["updated"] == first["deleted"] == 0
    assert first == second and first["unchanged"] > 0 and first["skipped_past"] > 0
    assert snapshot(store) == before


def test_moving_a_meeting_changes_only_future_rows_in_place(imported):
    store, source, terms, _ = imported
    meeting = store.one("""SELECT m.* FROM trn_meetings m JOIN trn_sections s ON s.id = m.section_id
                           WHERE s.section_code = 'IT3090-66IT1' AND m.code = 'T3-CA1'""")
    before = snapshot(store)
    with store.tx() as c:
        c.execute("UPDATE trn_meetings SET room_code='H3-206', revision=revision+1 WHERE id=?", (meeting["id"],))
    result = materialize(store, source, terms, clock=clock)
    after = snapshot(store)
    assert set(after) == set(before)  # no row added or removed: the same ids carry the change
    touched = [i for i in after if after[i] != before[i]]
    assert touched and result["updated"] == len(touched) and result["inserted"] == 0
    for i in touched:
        assert after[i]["meeting_key"].startswith(meeting["id"]) and after[i]["location"] == "H3-206"
        assert after[i]["starts_at"] >= CUT and after[i]["created_at"] == before[i]["created_at"]
    past = [r for r in after.values() if (r["meeting_key"] or "").startswith(meeting["id"]) and r["starts_at"] < CUT]
    assert past and all(r["location"] == "H3-204" for r in past)  # what already happened is not rewritten
    owners = {after[i]["owner_key"] for i in touched}
    assert any(o.startswith("GV:") for o in owners) and len(owners) == 7  # 5 simulated + local student + the lecturer


def test_dropped_week_is_soft_deleted_then_restored_with_the_same_id(imported):
    store, source, terms, _ = imported
    meeting = store.one("SELECT * FROM trn_meetings WHERE code = 'T2-CA1' ORDER BY id LIMIT 1")
    weeks = json.loads(meeting["weeks"])
    with store.tx() as c:
        c.execute("UPDATE trn_meetings SET weeks=? WHERE id=?", (json.dumps(weeks[:-1]), meeting["id"]))
    key = f"{meeting['id']}:W{weeks[-1]:02d}"
    dropped = materialize(store, source, terms, clock=clock)
    rows = store.query("SELECT * FROM ops_schedule WHERE meeting_key=?", (key,))
    assert dropped["deleted"] == len(rows) > 0 and all(r["deleted_at"] for r in rows)
    with store.tx() as c:
        c.execute("UPDATE trn_meetings SET weeks=? WHERE id=?", (json.dumps(weeks), meeting["id"]))
    restored = materialize(store, source, terms, clock=clock)
    again = store.query("SELECT * FROM ops_schedule WHERE meeting_key=?", (key,))
    assert restored["restored"] == len(rows) and {r["id"] for r in again} == {r["id"] for r in rows}
    assert all(r["deleted_at"] is None for r in again)


def test_past_rows_are_never_deleted_or_created(imported):
    store, source, terms, _ = imported
    meeting = store.one("SELECT * FROM trn_meetings WHERE code = 'T2-CA1' ORDER BY id LIMIT 1")
    with store.tx() as c:  # drop the whole meeting: past sessions must stay, future ones go
        c.execute("UPDATE trn_meetings SET deleted_at=? WHERE id=?", (CUT, meeting["id"]))
    materialize(store, source, terms, clock=clock)
    rows = store.query("SELECT * FROM ops_schedule WHERE meeting_key LIKE ?", (meeting["id"] + ":%",))
    assert all((r["deleted_at"] is None) == (r["starts_at"] < CUT) for r in rows)
    with store.tx() as c:  # a new student joins the section: they get lessons from now on, no history is invented
        section = c.execute("SELECT * FROM trn_sections WHERE id=?", (meeting["section_id"],)).fetchone()
        course = c.execute("SELECT code FROM trn_courses WHERE id=?", (section["course_id"],)).fetchone()["code"]
        c.execute("""INSERT INTO trn_enrolments(id,section_id,term_id,course_code,student_code,enrol_source,status,created_at,updated_at,source)
                     VALUES('e-new',?,?,?,'SIM-NEW-001','STUDENT','ACTIVE',?,?,'TRAINING_OFFICE')""",
                  (section["id"], section["term_id"], course, CUT, CUT))
    result = materialize(store, source, terms, clock=clock)
    mine = store.query("SELECT * FROM ops_schedule WHERE owner_key='SIM-NEW-001'")
    assert mine and result["inserted"] == len(mine) and min(r["starts_at"] for r in mine) >= CUT
    assert {r["source"] for r in mine} == {"TRAINING_OFFICE"} and all(r["materialized_key"] for r in mine)


def test_personal_rows_are_never_touched(imported):
    store, source, terms, personal = imported
    before = {r["id"]: r for r in store.query("SELECT * FROM ops_schedule WHERE kind='PERSONAL'")}
    assert set(personal) <= set(before)
    with store.tx() as c:  # empty the plan: every future published row goes, personal events stay
        c.execute("UPDATE trn_enrolments SET status='CANCELLED'")
        c.execute("UPDATE trn_sections SET lecturer_subject_id=NULL")
    materialize(store, source, terms, clock=clock)
    assert {r["id"]: r for r in store.query("SELECT * FROM ops_schedule WHERE kind='PERSONAL'")} == before
    assert compare(store, source, terms)["published_rows"] == 0


def test_first_publication_on_an_empty_store_then_stable(demo_ops):
    store, members, subjects, _ = demo_ops
    importer.import_demo(store, members, subjects)  # plan only, no linking
    source = SqliteTimetableSource(store)
    terms = source.term_ids()
    with store.tx() as c:
        c.execute("DELETE FROM ops_schedule WHERE kind IN ('CLASS','EXAM')")  # temp copy: start from nothing
    first = materialize(store, source, terms, clock=clock)
    ids = {r["materialized_key"]: r["id"] for r in store.query("SELECT * FROM ops_schedule WHERE materialized_key IS NOT NULL")}
    second = materialize(store, source, terms, clock=clock)
    assert first["inserted"] == len(ids) > 0 and second["inserted"] == 0 and second["unchanged"] == len(ids)
    assert ids == {r["materialized_key"]: r["id"] for r in store.query("SELECT * FROM ops_schedule WHERE materialized_key IS NOT NULL")}
