"""Gaps a strict audit of the remaining campus operations features found (2026-12-16)."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.attachments import TicketAttachmentService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore, OpsError
from campus247.ports.identity import IdentityContext, IdentityRole

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def identity(role, name="Tester", code=None):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1),
                           student_code=code if role == IdentityRole.STUDENT else None)


@pytest.fixture()
def svc(tmp_path):
    return CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"))


@pytest.fixture()
def student():
    return identity(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00", "1900-01-01T00:00:00+07:00"])
def test_a_far_away_date_is_a_validation_error_not_a_crash(svc, student, value):
    with pytest.raises(OpsError) as e:
        svc.list_schedule(student, value, "2026-12-31T00:00:00+07:00")
    assert (e.value.status, e.value.code) == (422, "INVALID_DATETIME")
    with pytest.raises(OpsError) as e:
        svc.create_event(student, {"title": "Ôn thi", "starts_at": value, "ends_at": value})
    assert e.value.status == 422


def test_an_unknown_queue_status_filter_is_refused(svc):
    staff = identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ")
    with pytest.raises(OpsError) as e:
        svc.staff_queue(staff, "NOPE", False, None)
    assert (e.value.status, e.value.code) == (422, "INVALID_STATUS")
    assert svc.staff_queue(staff, "OPEN", False, None)["items"] is not None
    assert svc.staff_queue(staff, "RESOLVED", False, None)["items"] is not None


def test_a_lecturer_account_can_be_locked_but_an_administrator_still_cannot(svc):
    admin = identity(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị")
    lecturer = {"subject_id": "gv-1", "roles": ["LECTURER"]}
    assert svc.set_account_lock(admin, lecturer, True, "Tài khoản giảng viên bị lộ.")["locked"] is True
    assert svc.is_locked("gv-1")
    with pytest.raises(OpsError) as e:
        svc.set_account_lock(admin, {"subject_id": "qt-1", "roles": ["SYSTEM_ADMIN"]}, True, "Thử khóa quản trị.")
    assert e.value.code == "NOT_LOCKABLE"


class _Storage:
    def __init__(self, root):
        self.root, self.n = root, 0

    def stage(self, data):
        self.n += 1
        path = self.root / f"s{self.n}"
        path.write_bytes(data)
        return path

    def commit(self, staged):
        return staged.name

    def discard(self, staged):
        staged.unlink(missing_ok=True)

    def read(self, key):
        return (self.root / key).read_bytes()


class _SlowScanner:
    """Every scan waits, so uploads sent together are all past the early count before any of them is written."""

    async def scan(self, path):
        import hashlib
        from types import SimpleNamespace
        await asyncio.sleep(0.05)
        return SimpleNamespace(engine="test", database_version="1", scanned_at="now", result="CLEAN",
                               sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def test_uploads_sent_together_never_pass_the_per_case_file_limit(svc, student, tmp_path):
    ticket = svc.submit_ticket(student, {"service_kind": "GENERAL_SUPPORT", "summary": "Cần hỗ trợ thủ tục học vụ."}, "k-1")
    files = TicketAttachmentService(svc, _Storage(tmp_path), _SlowScanner())

    async def many():
        async def one(i):
            try:
                await files.upload(student, ticket["id"], f"tep-{i}.png", PNG + bytes([i]))
                return "ok"
            except OpsError as e:
                return e.code
        return await asyncio.gather(*(one(i) for i in range(14)))

    outcomes = asyncio.run(many())
    stored = svc.store.one("SELECT COUNT(*) n FROM ops_ticket_attachments WHERE ticket_id=?", (ticket["id"],))["n"]
    assert stored == 10 and outcomes.count("ok") == 10 and outcomes.count("ATTACHMENT_LIMIT") == 4


@pytest.mark.parametrize("field,value", [("title", "Ôn thi\x00"), ("title", "Ôn\x07thi"), ("location", "Phòng\x1b[31m"), ("note", "ghi\x00chú")])
def test_control_characters_in_a_personal_event_are_refused(svc, student, field, value):
    body = {"title": "Ôn thi", "starts_at": "2026-12-18T08:00:00+07:00", "ends_at": "2026-12-18T09:00:00+07:00", field: value}
    with pytest.raises(OpsError) as e:
        svc.create_event(student, body)
    assert (e.value.status, e.value.code) == (422, "INVALID_TEXT")


def test_a_note_may_still_have_line_breaks(svc, student):
    event = svc.create_event(student, {"title": "Ôn thi", "starts_at": "2026-12-18T08:00:00+07:00",
                                       "ends_at": "2026-12-18T09:00:00+07:00", "note": "Mang máy tính\nMang thẻ"})
    assert event["note"] == "Mang máy tính\nMang thẻ"
