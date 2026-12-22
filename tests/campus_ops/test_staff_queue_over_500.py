"""The staff queue counts, filters and searches every ticket; only the returned list is limited."""
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.identity import IdentityContext, IdentityRole


def officer():
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:cb", "test", (IdentityRole.SUPPORT_OFFICER,), "cb", now, now + timedelta(hours=1))


@pytest.fixture()
def queue(tmp_path):
    service = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"))
    who = officer()
    with service.store.tx() as c:
        for table in ("ops_ticket_events", "ops_ticket_attachments", "ops_ticket_ratings", "ops_tickets"):
            c.execute(f"DELETE FROM {table}")

        def add(n, status, *, owner="Sinh viên", unit=None, due="2099-01-01T00:00:00Z", assignee=None):
            c.execute("""INSERT INTO ops_tickets(id,code,service_kind,owner_subject_id,owner_display,owner_code,title,summary,fields,status,
                         priority,assignee_subject_id,unit,due_at,idempotency_key,created_at,updated_at)
                         VALUES(?,?,'GENERAL_SUPPORT','s',?,'SV','Hỏi thủ tục','x','{}',?,'NORMAL',?,?,?,?,?,?)""",
                      (f"t{n}", f"HS-{n}", owner, status, assignee, unit, due, f"k{n}", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))

        for n in range(520):
            add(n, "SUBMITTED")
        # These four sort after the first 500 rows: later due time, or closed.
        add(900, "SUBMITTED", owner="ĐẶNG THỊ Ánh", unit="DAO_TAO", due="2099-06-01T00:00:00Z", assignee=who.subject_id)
        add(901, "IN_REVIEW", due="2099-06-01T00:00:00Z")
        add(902, "RESOLVED", owner="Đặng Văn Bê")
        add(903, "REJECTED")
    return service, who


def test_counts_cover_every_ticket_and_the_list_is_limited(queue):
    service, who = queue
    result = service.staff_queue(who, None, False, None)
    assert len(result["items"]) == 500
    assert result["counts"] == {"SUBMITTED": 521, "IN_REVIEW": 1, "NEED_INFO": 0, "RESOLVED": 1, "REJECTED": 1, "CANCELLED": 0}
    assert {u["key"]: u["open"] for u in result["units"]}["DAO_TAO"] == 1
    assert sum(u["open"] for u in result["units"]) == 522


def test_overdue_counts_every_matching_ticket(queue):
    service, who = queue
    with service.store.tx() as c:
        c.execute("UPDATE ops_tickets SET due_at='2020-01-01T00:00:00Z' WHERE status='SUBMITTED'")
    assert service.staff_queue(who, None, False, None)["overdue"] == 521


@pytest.mark.parametrize("status,mine,q,unit,expected", [
    (None, False, "đặng thị ánh", None, ["t900"]),
    (None, False, "ĐẶNG", None, ["t900", "t902"]),
    ("RESOLVED", False, None, None, ["t902"]),
    ("OPEN", True, None, None, ["t900"]),
    (None, False, None, "DAO_TAO", ["t900"]),
    ("IN_REVIEW", False, "hs-901", "MOT_CUA", ["t901"]),
    (None, False, "%", None, []),
])
def test_filters_and_search_reach_tickets_beyond_the_first_500(queue, status, mine, q, unit, expected):
    service, who = queue
    assert [i["id"] for i in service.staff_queue(who, status, mine, q, unit)["items"]] == expected
