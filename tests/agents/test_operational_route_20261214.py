"""A personal-schedule route needs a schedule in the sentence; the refusal points to this app's page (cloud check 2026-12-14)."""
import dataclasses
from types import SimpleNamespace

from campus247.agent.graph import OPERATIONAL_POINTERS, _trust_operational_route
from campus247.agent.state import Route


def _state(query, route=Route.PERSONAL_SCHEDULE):
    return SimpleNamespace(route=route, terminal=None, request=SimpleNamespace(query=query))


def _replace(obj, **changes):
    return SimpleNamespace(**{**vars(obj), **changes})


def test_a_follow_up_without_a_schedule_goes_to_the_sources(monkeypatch):
    monkeypatch.setattr(dataclasses, "replace", _replace)
    assert _trust_operational_route(_state("con C+ thi sao")).route == Route.GROUNDED_FAQ
    for asked in ("lịch thi khi nào có", "mai em học phòng nào", "thời khóa biểu tuần sau", "hôm nay học gì"):
        assert _trust_operational_route(_state(asked)).route == Route.PERSONAL_SCHEDULE, asked
    assert _trust_operational_route(_state("đặt phòng họp nhóm", Route.ROOM_BOOKING)).route == Route.ROOM_BOOKING


def test_each_operational_refusal_names_a_page_of_the_app():
    pages = {Route.PERSONAL_SCHEDULE: "/schedule", Route.ROOM_BOOKING: "/rooms",
             Route.DOCUMENT_REQUEST: "/services", Route.TICKET_CREATE: "/services"}
    for route, page in pages.items():
        assert f"]({page})" in OPERATIONAL_POINTERS[route]
