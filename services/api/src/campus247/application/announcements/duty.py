"""Who may send an urgent notice before the second person has read it, and what of that still waits to be read.

A storm at two in the morning cannot wait for an approver to wake up. An administrator names the people on duty for some days;
one of them may send an urgent notice at once and says why. The notice then stands in the approval queue like any other: the
second person confirms it, or refuses it, which withdraws it. Both are logged.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from campus247.domain import announcements as dom
from campus247.ports.campus_ops import uuid7

SCHEMA = """
CREATE TABLE IF NOT EXISTS ann_duty(
  id TEXT PRIMARY KEY, subject_id TEXT NOT NULL, starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
  added_by TEXT NOT NULL, added_at TEXT NOT NULL, removed_by TEXT, removed_at TEXT);
CREATE INDEX IF NOT EXISTS ann_duty_person ON ann_duty(subject_id, ends_on);
CREATE TABLE IF NOT EXISTS ann_first_sends(
  announcement_id TEXT PRIMARY KEY REFERENCES ann_announcements(id), sent_by TEXT NOT NULL, reason TEXT NOT NULL, sent_at TEXT NOT NULL,
  verdict TEXT CHECK(verdict IN ('CONFIRMED','REFUSED')), reviewed_by TEXT, reviewed_at TEXT, note TEXT NOT NULL DEFAULT '')
"""
OUT = ("PUBLISHING", "PUBLISHED", "EXPIRED")  # still to be read by the second person; one that was withdrawn is not


class DutyInvalid(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


class Duty:
    def __init__(self, store, clock: Callable[[], datetime]):
        self.store, self.clock = store, clock

    def today(self) -> str:
        return dom.campus_day(self.clock()).isoformat()

    # ------------------------------------------------------------------ the list
    def on(self, subject_id: str) -> dict | None:
        """The duty this person holds today."""
        today = self.today()
        return self.store.one("SELECT * FROM ann_duty WHERE subject_id=? AND removed_at IS NULL AND starts_on<=? AND ends_on>=? ORDER BY ends_on DESC LIMIT 1",
                              (subject_id, today, today))

    def current(self) -> list[dict]:
        return self.store.query("SELECT id, subject_id, starts_on, ends_on FROM ann_duty WHERE removed_at IS NULL AND ends_on>=? ORDER BY starts_on, id", (self.today(),))

    def add(self, actor: str, subject_id: str, starts_on: str, ends_on: str, now: str) -> str:
        try:
            first, last = date.fromisoformat(starts_on), date.fromisoformat(ends_on)
        except (TypeError, ValueError):
            raise DutyInvalid("DUTY_DAYS", "Ngày trực không hợp lệ.") from None
        if not self.today() <= first.isoformat() <= last.isoformat() or last - first > timedelta(days=dom.DUTY_DAYS - 1):
            raise DutyInvalid("DUTY_DAYS", f"Ngày trực phải từ hôm nay trở đi và mỗi lần phân công không quá {dom.DUTY_DAYS} ngày.")
        with self.store.tx() as c:
            same = c.execute("SELECT id, starts_on, ends_on FROM ann_duty WHERE subject_id=? AND removed_at IS NULL AND starts_on<=? AND ends_on>=?",
                             (subject_id, last.isoformat(), first.isoformat())).fetchone()
            if same is not None:
                if (same["starts_on"], same["ends_on"]) == (first.isoformat(), last.isoformat()):
                    return same["id"]  # sent again after a lost answer
                raise DutyInvalid("DUTY_EXISTS", "Người này đã có lịch trực trùng những ngày đó.")
            made = uuid7()
            c.execute("INSERT INTO ann_duty(id,subject_id,starts_on,ends_on,added_by,added_at) VALUES(?,?,?,?,?,?)",
                      (made, subject_id, first.isoformat(), last.isoformat(), actor, now))
            self.store.audit(c, actor, "ANNOUNCEMENT_DUTY_ADDED", made, {"subject_id": subject_id, "starts_on": first.isoformat(), "ends_on": last.isoformat()})
        return made

    def remove(self, actor: str, duty_id: str, now: str) -> bool:
        with self.store.tx() as c:
            if not c.execute("UPDATE ann_duty SET removed_by=?,removed_at=? WHERE id=? AND removed_at IS NULL", (actor, now, duty_id)).rowcount:
                return False
            self.store.audit(c, actor, "ANNOUNCEMENT_DUTY_REMOVED", duty_id, {})
        return True

    # ------------------------------------------------------------------ what went out first
    @staticmethod
    def record(c, announcement_id: str, sent_by: str, reason: str, now: str) -> None:
        # A notice called back to a draft after a refusal cannot exist (a refusal withdraws it), so one row is enough.
        c.execute("INSERT INTO ann_first_sends(announcement_id,sent_by,reason,sent_at) VALUES(?,?,?,?)", (announcement_id, sent_by, reason, now))

    @staticmethod
    def waiting(c, announcement_id: str) -> Any:
        return c.execute("SELECT * FROM ann_first_sends WHERE announcement_id=? AND verdict IS NULL", (announcement_id,)).fetchone()

    def queue(self) -> list[dict]:
        return self.store.query(f"""SELECT a.*, f.sent_by, f.reason AS first_reason, f.sent_at AS first_at FROM ann_first_sends f
                                    JOIN ann_announcements a ON a.id=f.announcement_id
                                    WHERE f.verdict IS NULL AND a.deleted_at IS NULL AND a.status IN ({",".join("?" * len(OUT))}) ORDER BY f.sent_at""", OUT)

    @staticmethod
    def decide(c, announcement_id: str, actor: str, confirmed: bool, note: str, now: str) -> bool:
        return bool(c.execute("UPDATE ann_first_sends SET verdict=?,reviewed_by=?,reviewed_at=?,note=? WHERE announcement_id=? AND verdict IS NULL",
                              ("CONFIRMED" if confirmed else "REFUSED", actor, now, note, announcement_id)).rowcount)

    def verdicts(self, announcement_ids: list[str]) -> dict[str, str]:
        marks = ",".join("?" * len(announcement_ids))
        return {r["announcement_id"]: r["verdict"] or "WAITING" for r in self.store.query(
            f"SELECT announcement_id, verdict FROM ann_first_sends WHERE announcement_id IN ({marks})", announcement_ids)} if announcement_ids else {}
