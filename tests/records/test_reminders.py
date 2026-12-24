"""Sessions nobody recorded and mark sheets close to their day: said once to the lecturer, and only while it is recent."""
import asyncio

from campus247.application.records import reminders


def told(rw, who=None):
    where, values = ("WHERE recipient_subject_id = ?", (rw[who].subject_id,)) if who else ("", ())
    return [n for n in rw.store.query(f"SELECT * FROM ops_notifications {where} ORDER BY id", values) if n["kind"] in ("CLASS_ATTENDANCE", "GRADES")]


def test_a_session_nobody_recorded_is_said_once(rw):
    rw.clock.set(2027, 8, 2, 9, 0)  # AI-01 is still being taught, or has just ended
    assert reminders.remind(rw.records) == 0
    rw.clock.set(2027, 8, 2, 14, 0)
    assert reminders.remind(rw.records) == 1 and reminders.remind(rw.records) == 0
    [one] = told(rw, "gv_khmt")
    assert one["title"].startswith("Chưa điểm danh: ") and "AI-01" in one["body"] and one["link"] == f"/classes?id={rw.ai}&tab=attendance"
    rw.mark("gv_khmt", rw.ai, 1)
    rw.clock.set(2027, 8, 9, 14, 0)
    reminders.remind(rw.records)
    assert len(told(rw, "gv_khmt")) == 2, "the second week is another session"


def test_several_sessions_are_one_message_and_old_ones_are_left_alone(rw):
    rw.clock.set(2027, 9, 20, 8, 0)  # seven weeks nobody recorded
    reminders.remind(rw.records)
    for who in ("gv_khmt", "head_khmt", "gv_cnpm"):
        assert len(told(rw, who)) == 1, who
    due = [x for x in reminders.due_reminders(rw.records) if x["kind"] == "CLASS_ATTENDANCE"]
    assert len(due) == 3, "one session a class: the last seven days only"


def test_a_locked_lecturer_and_a_switch_that_is_off_hear_nothing(rw):
    rw.clock.set(2027, 8, 2, 14, 0)
    rw.locked.add(rw["gv_khmt"].subject_id)
    assert reminders.remind(rw.records) == 0
    rw.locked.clear()
    rw.off = {"classes.attendance", "grades.book"}
    rw.records.k.enabled = lambda key: key not in rw.off
    assert reminders.remind(rw.records) == 0


def test_marks_that_are_due_soon_and_marks_that_are_late(rw):
    rw.scheme(rw.ai)
    rw.act("qldt", "grades.due", term_id=rw.hk1, due_on="2027-12-20")
    rw.off = {"classes.attendance"}
    rw.records.k.enabled = lambda key: key not in rw.off
    rw.clock.set(2027, 12, 10, 8, 0)
    assert reminders.remind(rw.records) == 0
    rw.clock.set(2027, 12, 18, 8, 0)
    assert reminders.remind(rw.records) == 3 and reminders.remind(rw.records) == 0
    assert [n["title"].split(":")[0] for n in told(rw, "gv_khmt") if "đến hạn" in n["title"]] == ["Bảng điểm sắp đến hạn"]
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    with rw.store.tx() as c:
        c.execute("UPDATE rec_grade_sheets SET status='SUBMITTED' WHERE section_id=?", (rw.ai,))
    rw.clock.set(2027, 12, 21, 8, 0)
    assert reminders.remind(rw.records) == 2, "the class that was handed in is not late"
    rw.clock.set(2028, 1, 20, 8, 0)
    assert reminders.due_reminders(rw.records) == []


def test_the_job_goes_on_after_a_pass_that_failed(rw, monkeypatch, caplog):
    calls = []

    def broken(records):
        calls.append(1)
        raise RuntimeError("secret words")
    monkeypatch.setattr(reminders, "remind", broken)
    asyncio.run(reminders.run_records_reminders(rw.records, every_s=0, passes=2))
    assert len(calls) == 2 and "records_reminders_failed kind=RuntimeError" in caplog.text and "secret words" not in caplog.text
