"""P2: a student reports "missing information" and agrees to send the question, with personal data hidden.

What is kept: the redacted question, the time, an expiry 90 days later and a hash of a delete code the student receives.
A knowledge manager can record what was done about a report (needs a source, out of scope, resolved in release X): that closes
the loop from a question students could not get answered to the release that answers it. The decision names the manager, never
the student; RESOLVED must name a release that was served and built after the reports. The student reads the decision (not
the note) with the receipt code, so the loop closes for them too. A report deleted or expired takes its decision with it.
NOT kept: who reported, which conversation, the answer. Because nothing links a report to a person, the delete code is the only way
for a student to withdraw it. A question that still looks personal after redaction is counted but its text is dropped.
So that one person cannot use up the day's reports, a separate table counts reports per sender and day. The sender is a hash
keyed with a server secret that is not in this file, the row names no report, and the row goes when its day is over.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from campus247.application.knowledge.answer_quality import (
    GAP_ACTIONS,
    require_answering_release,
)
from campus247.application.knowledge.crawl.pii import CCCD, EMAIL, PHONE, _fold

CONSENT_VERSION = "p2-2026-12-22"
RETENTION = timedelta(days=90)
CLOSED_ACTIONS = ("OUT_OF_SCOPE", "RESOLVED")  # NEEDS_SOURCE and SOURCE_OUTDATED are acknowledged but still open
MAX_DECISION_IDS = 200
MIN_QUESTION, MAX_QUESTION = 3, 500
DAILY_LIMIT = 200  # across everyone
PERSON_DAILY_LIMIT = 10
MIN_KEY = 32  # shorter than a random id: not something nobody else could guess
HIDDEN = "[đã ẩn]"
LONG_NUMBER = re.compile(r"(?<!\d)\d{6,}(?!\d)")
ID_LIKE = re.compile(r"\b[A-Za-z]{1,4}[ -]?\d{5,}\b")
# A full name: a common family name and one to four more capitalised words. Family names that are also ordinary words ("Đỗ", "Cao",
# "Lý") count only as "Đỗ Minh Đức", not in capitals ("TỈ LỆ ĐỖ TỐT NGHIỆP"). Places and a course are not people.
_FAMILY = ("Nguyễn|Trần|Lê|Phạm|Hoàng|Huỳnh|Phan|Vũ|Võ|Đặng|Bùi|Ngô|Dương|Đinh|Đoàn|Trịnh|Trương|Quách|Vương|Kiều|Nghiêm|Khuất|Doãn")
_FAMILY_OR_WORD = "Đỗ|Hồ|Lý|Lương|Mai|Đào|Tạ|Cao|Hà|Phùng|Thái|Tô|Lưu|Chu|Triệu|Tống|Lại|Thân|Tăng|Bạch|Đàm|Hứa|Châu|Từ|La|Giang|Nông|Ma"
_NOT_PERSON = ("Hồ Chí Minh|Hồ Tây|Hồ Gươm|Hà Nội|Hà Nam|Hà Giang|Hà Tĩnh|Hà Đông|Cao Bằng|Cao Đẳng|Cao Học|Thái Bình|Thái Nguyên|"
               "Châu Âu|Châu Á|La Mã|Lý Thuyết|Lý Do|Đào Tạo|Mai Dịch|Hoàng Mai|Hoàng Sa|Đỗ Đại|Đỗ Tốt|Từ Khóa")
_LETTER = r"[^\W\d_]"
PERSON_NAME = re.compile(rf"(?<!\w)(?:{_FAMILY}|{_FAMILY.upper()}|{_FAMILY_OR_WORD})(?:[ ]+{_LETTER}+){{1,4}}(?!\w)")
_PLACES = tuple(value.casefold() for value in _NOT_PERSON.split("|"))


def _hide_name(match: re.Match) -> str:
    """Hide the family name and the capitalised words right after it; what follows them belongs to the sentence."""
    words = match.group().split(" ")
    if match.group().casefold().startswith(_PLACES):
        return match.group()
    end = next((i for i, word in enumerate(words) if i and word and not word[0].isupper()), len(words))
    return " ".join([HIDDEN, *words[end:]]) if end > 1 else match.group()


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def redact(text: str) -> str | None:
    """The text with phones, emails, identity numbers, long numbers and full names hidden; None when it contains something like
    a student code. A name written without capitals or without a family name is not recognised."""
    text = unicodedata.normalize("NFC", text)
    if ID_LIKE.search(text):  # a prefix plus digits looks like a student code: keep no text at all
        return None
    result = EMAIL.sub(HIDDEN, text)
    result = CCCD.sub(HIDDEN, result)
    result = PHONE.sub(HIDDEN, result)
    result = LONG_NUMBER.sub(HIDDEN, result)
    return PERSON_NAME.sub(_hide_name, result)


@dataclass(frozen=True)
class Receipt:
    report_id: int
    delete_code: str
    question: str | None
    text_kept: bool
    expires_at: str


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


class PersonLimit(OverflowError):
    """This sender has used their reports of the day; other people still can report."""


class GapReportStore:
    def __init__(self, path: Path, *, sender_key: bytes = b"") -> None:
        self.path = path
        self._sender_key = sender_key or secrets.token_bytes(32)  # without a configured key the count restarts with the server
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS gap_reports(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, expires_at TEXT NOT NULL,
                          question_redacted TEXT, consent_version TEXT NOT NULL, code_hash TEXT NOT NULL UNIQUE)""")
            db.execute("CREATE INDEX IF NOT EXISTS gap_reports_expiry ON gap_reports(expires_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS gap_report_decisions(report_id INTEGER PRIMARY KEY, at TEXT NOT NULL, action TEXT NOT NULL,
                          note TEXT NOT NULL, release_ref TEXT NOT NULL, actor TEXT NOT NULL)""")
            # WITHOUT ROWID: rows lie in hash order, so their order says nothing about which report came from whom.
            db.execute("""CREATE TABLE IF NOT EXISTS gap_report_senders(day TEXT NOT NULL, sender TEXT NOT NULL, reports INTEGER NOT NULL,
                          PRIMARY KEY(day, sender)) WITHOUT ROWID""")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def _sender(self, subject_id: str, day: str) -> str:
        return hmac.new(self._sender_key, f"gap-report:{day}:{subject_id}".encode(), hashlib.sha256).hexdigest()

    def submit(self, question: str, *, subject_id: str | None = None, at: datetime | None = None, key: str = "") -> Receipt:
        """Store one report. ValueError: question length. PersonLimit: this sender's reports of the day are used up.
        OverflowError: today's limit for everyone is reached. `subject_id` is only counted (see _sender), never stored.
        `key` is the sender's own random text for this one report: sent again after a lost answer it gives the same code, so there
        is one report, and the person can still delete it."""
        text = question.strip()
        if not MIN_QUESTION <= len(text) <= MAX_QUESTION:
            raise ValueError("question length")
        moment = at or datetime.now(UTC)
        kept = redact(text)
        code = secrets.token_urlsafe(18) if len(key) < MIN_KEY else base64.urlsafe_b64encode(
            hashlib.sha256(json.dumps(["gap-report", kept, key]).encode()).digest()[:18]).decode()
        expires = _stamp(moment + RETENTION)
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM gap_reports WHERE expires_at <= ?", (_stamp(moment),))
            made = db.execute("SELECT id, expires_at FROM gap_reports WHERE code_hash = ?", (_hash(code),)).fetchone()
            if made is not None:
                return Receipt(report_id=made[0], delete_code=code, question=kept, text_kept=kept is not None, expires_at=made[1])
            day = moment.astimezone(UTC).date().isoformat()
            db.execute("DELETE FROM gap_report_senders WHERE day <> ?", (day,))
            if subject_id is not None:
                # Counted first: the statement takes the write lock, so two requests at once cannot both pass the check.
                used = db.execute("""INSERT INTO gap_report_senders(day, sender, reports) VALUES (?,?,1)
                                     ON CONFLICT(day, sender) DO UPDATE SET reports=reports+1 RETURNING reports""",
                                  (day, self._sender(subject_id, day))).fetchone()[0]
                if used > PERSON_DAILY_LIMIT:
                    raise PersonLimit("daily limit of one sender")
            today = db.execute("SELECT COUNT(*) FROM gap_reports WHERE at >= ?", (_stamp(moment - timedelta(days=1)),)).fetchone()[0]
            if today >= DAILY_LIMIT:
                raise OverflowError("daily limit")
            row = db.execute("INSERT INTO gap_reports(at, expires_at, question_redacted, consent_version, code_hash) VALUES (?,?,?,?,?)",
                             (_stamp(moment), expires, kept, CONSENT_VERSION, _hash(code)))
        return Receipt(report_id=row.lastrowid, delete_code=code, question=kept, text_kept=kept is not None, expires_at=expires)

    @staticmethod
    def _drop_orphan_decisions(db: sqlite3.Connection) -> None:
        db.execute("DELETE FROM gap_report_decisions WHERE report_id NOT IN (SELECT id FROM gap_reports)")

    def delete(self, delete_code: str) -> bool:
        with closing(self._connect()) as db, db:
            deleted = db.execute("DELETE FROM gap_reports WHERE code_hash = ?", (_hash(delete_code),)).rowcount > 0
            self._drop_orphan_decisions(db)
            return deleted

    def purge(self, *, now: datetime) -> int:
        with closing(self._connect()) as db, db:
            count = db.execute("DELETE FROM gap_reports WHERE expires_at <= ?", (_stamp(now),)).rowcount
            db.execute("DELETE FROM gap_report_senders WHERE day <> ?", (now.astimezone(UTC).date().isoformat(),))
            self._drop_orphan_decisions(db)
            return count

    def decide(self, report_ids: list[int], *, action: str, note: str, release_ref: str, actor: str, now: datetime,
               release_at: datetime | None = None) -> int:
        """Record a manager's decision on reports still kept. Returns how many reports it applies to.

        ValueError: bad action, empty or long note, too many ids, or RESOLVED without the release that changed.
        ReleaseRejected (a ValueError): RESOLVED with a release that was not served (`release_at` None) or was built before
        the newest of these reports, so it cannot be the change that answers them.
        LookupError: none of the ids is a report still kept.
        """
        ids = sorted({i for i in report_ids if isinstance(i, int) and not isinstance(i, bool) and i > 0})
        if (action not in GAP_ACTIONS or not isinstance(note, str) or not 1 <= len(note.strip()) <= 500
                or not isinstance(release_ref, str) or len(release_ref) > 100 or not ids or len(ids) > MAX_DECISION_IDS):
            raise ValueError("invalid decision")
        if action == "RESOLVED" and not release_ref.strip():
            raise ValueError("a resolved report needs the release that changed")
        with closing(self._connect()) as db, db:
            marks = ",".join("?" * len(ids))
            rows = db.execute(f"SELECT id, at FROM gap_reports WHERE id IN ({marks}) AND expires_at > ?", (*ids, _stamp(now))).fetchall()  # noqa: S608 -- placeholders only
            kept = [row[0] for row in rows]
            if not kept:
                raise LookupError("no such report")
            if action == "RESOLVED":
                require_answering_release(release_at, max(datetime.fromisoformat(row[1]) for row in rows))
            db.executemany("""INSERT INTO gap_report_decisions(report_id, at, action, note, release_ref, actor) VALUES (?,?,?,?,?,?)
                              ON CONFLICT(report_id) DO UPDATE SET at=excluded.at, action=excluded.action, note=excluded.note,
                              release_ref=excluded.release_ref, actor=excluded.actor""",
                           [(i, _stamp(now), action, note.strip(), release_ref.strip(), actor) for i in kept])
        return len(kept)

    def status(self, delete_code: str, *, now: datetime) -> dict[str, Any] | None:
        """What happened to one report, for the student who holds its receipt code; None when no such report is kept.
        Says the decision and when, never the manager's note or name (the note is written for colleagues)."""
        with closing(self._connect()) as db:
            row = db.execute("""SELECT r.at, r.expires_at, d.at, d.action FROM gap_reports r LEFT JOIN gap_report_decisions d ON d.report_id = r.id
                                WHERE r.code_hash = ? AND r.expires_at > ?""", (_hash(delete_code), _stamp(now))).fetchone()
        if row is None:
            return None
        return {"reported_at": row[0], "expires_at": row[1], "decision": {"action": row[3], "at": row[2]} if row[2] else None}

    def total(self, *, now: datetime) -> int:
        with closing(self._connect()) as db:
            return db.execute("SELECT COUNT(*) FROM gap_reports WHERE expires_at > ?", (_stamp(now),)).fetchone()[0]

    def recent(self, *, now: datetime, days: int = 7) -> int:
        """Reports of the last days, those kept without their words included (a question that named a person)."""
        with closing(self._connect()) as db:
            return db.execute("SELECT COUNT(*) FROM gap_reports WHERE expires_at > ? AND at >= ?", (_stamp(now), _stamp(now - timedelta(days=days)))).fetchone()[0]

    def samples(self, *, now: datetime, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT r.id, r.at, r.expires_at, r.question_redacted, d.at, d.action, d.note, d.release_ref
                                 FROM gap_reports r LEFT JOIN gap_report_decisions d ON d.report_id = r.id
                                 WHERE r.expires_at > ? AND r.question_redacted IS NOT NULL ORDER BY r.at DESC, r.id DESC LIMIT ?""",
                              (_stamp(now), limit)).fetchall()
        return [{"id": r[0], "at": r[1], "expires_at": r[2], "question": r[3],
                 "decision": {"at": r[4], "action": r[5], "note": r[6], "release_ref": r[7]} if r[4] else None} for r in rows]


SAME_QUESTION = 0.6  # share of words two questions must have in common (Jaccard) to land in one group


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", _fold(text)) if len(w) > 1 or w == "o")


def group_samples(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group questions that share most of their words, ignoring accents and case. Cheap and deterministic: no model is called.

    The most recent question represents its group. A group carries a decision only when every report in it has one (the most
    recent); a new report on a handled question reopens the group. Open groups first, then the biggest, then the most recent.
    """
    groups: list[dict[str, Any]] = []
    for sample in sorted(samples, key=lambda s: (s["at"], s["id"]), reverse=True):
        words = _words(sample["question"])
        home = next((g for g in groups if (u := words | g["_words"]) and len(words & g["_words"]) / len(u) >= SAME_QUESTION), None)
        if home is None:
            home = {"question": sample["question"], "ids": [], "last_at": sample["at"], "_words": words, "_decisions": []}
            groups.append(home)
        home["ids"].append(sample["id"])
        home["_decisions"].append(sample.get("decision"))
    for group in groups:
        decisions = group.pop("_decisions")
        del group["_words"]
        decided = [d for d in decisions if d]
        group["count"] = len(group["ids"])
        group["decision"] = max(decided, key=lambda d: d["at"]) if decided and len(decided) == len(decisions) else None
        group["open"] = not (group["decision"] and group["decision"]["action"] in CLOSED_ACTIONS)
    groups.sort(key=lambda g: (g["open"], g["count"], g["last_at"]), reverse=True)
    return groups
