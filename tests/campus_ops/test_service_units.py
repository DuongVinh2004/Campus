"""An officer of one office reads the cases of that office only; the one-stop desk reads all (domain/service_units.py).

The oracle is the question of the defence council: "can the finance office open a request to leave school for family reasons?".
"""
import dataclasses

import pytest

from campus247.application.campus_ops.attachments import TicketAttachmentService
from campus247.domain.service_units import only_units
from campus247.infrastructure.repositories.sqlite_campus_ops import OpsError
from campus247.ports.identity import IdentityRole
from tests.campus_ops.test_pro_features_20261215 import identity, store, student, submit, svc  # noqa: F401 -- fixtures


def officer(name, *units):
    return dataclasses.replace(identity(IdentityRole.SUPPORT_OFFICER, name), unit_ids=units)


def refused(call, *args):
    with pytest.raises(OpsError) as told:
        call(*args)
    return told.value.status, told.value.code


NOT_FOUND = (404, "TICKET_NOT_FOUND")


def test_which_offices_an_officer_reads():
    assert only_units(["SUPPORT_OFFICER"], ()) is None  # an account nobody gave an office yet
    assert only_units(["SUPPORT_OFFICER"], ("MOT_CUA",)) is None
    assert only_units([IdentityRole.SUPPORT_OFFICER], ("TAI_CHINH",)) == {"TAI_CHINH"}
    assert only_units(["SUPPORT_OFFICER"], ("HUCE_GENERAL",)) is None  # the queue of an older flow is no office
    assert only_units([IdentityRole.SYSTEM_ADMIN], ("TAI_CHINH",)) is None


def test_the_finance_office_reads_what_is_with_it_and_nothing_else(svc, student):  # noqa: F811
    desk, finance = officer("Một cửa", "MOT_CUA"), officer("Tài chính", "TAI_CHINH")
    private, fee = submit(svc, student, "k-private"), submit(svc, student, "k-fee")
    files = TicketAttachmentService(svc, storage=None, scanner=None)
    for call, args in ((svc.ticket_detail, ()), (svc.staff_claim, ()), (svc.staff_reply, ("Chào bạn.", None)), (svc.staff_set_status, ("IN_REVIEW", "")),
                       (svc.staff_note, ("ghi chú",)), (svc.staff_takeover, ("nhận thay việc này",)), (svc.staff_transfer, ("CTSV", "chuyển giúp bạn")),
                       (files._ticket_for, ())):
        assert refused(call, finance, private["id"], *args) == NOT_FOUND, call.__name__
    assert svc.staff_queue(finance, None, False, None)["items"] == [] and svc.staff_queue(finance, None, False, "Sinh viên")["items"] == []
    assert svc.ticket_detail(desk, private["id"])["id"] == private["id"]

    moved = svc.staff_transfer(desk, fee["id"], "TAI_CHINH", "Hỏi về học phí.")
    assert moved["allowed_actions"]  # the desk still answers for it
    queue = svc.staff_queue(finance, None, False, None)
    assert [x["id"] for x in queue["items"]] == [fee["id"]] and sum(queue["counts"].values()) == 1
    assert queue["own_units"] == ["Phòng Tài chính - Kế toán"] and [(x["key"], x["open"]) for x in queue["units"]] == [("TAI_CHINH", 1)]
    assert svc.staff_queue(finance, None, False, None, "MOT_CUA")["items"] == []
    assert svc.staff_claim(finance, fee["id"])["assignee_display"] == "Tài chính"


def test_an_officer_passes_a_case_on_and_no_longer_reads_it(svc, student):  # noqa: F811
    desk, finance = officer("Một cửa"), officer("Tài chính", "TAI_CHINH")
    case = submit(svc, student, "k-pass")
    svc.staff_transfer(desk, case["id"], "TAI_CHINH", "Hỏi về học phí.")
    after = svc.staff_transfer(finance, case["id"], "CTSV", "Việc của công tác sinh viên.")
    assert (after["unit"], after["allowed_actions"]) == ("CTSV", [])  # told once what became of it
    assert refused(svc.ticket_detail, finance, case["id"]) == NOT_FOUND
    assert svc.staff_queue(finance, None, False, None)["items"] == []


def test_a_case_already_held_stays_with_its_officer_when_their_office_changes(svc, student):  # noqa: F811
    before = officer("Cán bộ")
    case = submit(svc, student, "k-held")
    svc.staff_claim(before, case["id"])
    moved = dataclasses.replace(before, unit_ids=("CTSV",))
    assert [x["id"] for x in svc.staff_queue(moved, None, False, None)["items"]] == [case["id"]]
    assert svc.staff_reply(moved, case["id"], "Xong rồi nhé.", "RESOLVED")["status"] == "RESOLVED"
