"""After a term is published or finalized: the year's dates, enrolments, multi-week changes and pending withdrawals stay
consistent with the timetable rows, the learning area and what people were told."""
from datetime import timedelta

import pytest
from campus247.ports.campus_ops import OpsError

from tests.training.test_phase5 import published


def refused(call, status, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (status, code), caught.value.detail
    return caught.value


def small_term(w):
    """HK1 published with AI-01 (Monday) and ML-01 (Tuesday), both taught, nobody enrolled yet, enrolment round open."""
    w.approved_year(summer=False)
    w.ai, w.ml = w.section("608825", "AI-01"), w.section("608807", "ML-01", weekday=1)
    for sid in (w.ai, w.ml):
        w.do("head_khmt", "section.assign", section_id=sid, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    return w


# ------------------------------------------------------------------------------------------------- year dates
def test_year_dates_are_fixed_once_a_term_is_published(world):
    w = small_term(world)
    w.do("qldt", "year.amend", id=w.year_id, reason="Bổ sung đợt đăng ký học kỳ II")
    for change in ({"week1_monday": "2027-08-09", "starts_on": "2027-08-09"}, {"week1_monday": "2027-07-26"}, {"starts_on": "2027-08-04"}):
        refused(lambda change=change: w.preview("qldt", "year.update", id=w.year_id, **change), 409, "TERM_PUBLISHED")
    # The name is free, also when the form sends the unchanged dates along with it.
    done = w.do("qldt", "year.update", id=w.year_id, name="Năm học 2027–2028 (điều chỉnh)", starts_on="2027-08-02", week1_monday="2027-08-02")
    assert done["year"]["name"].endswith("(điều chỉnh)") and done["year"]["week1_monday"] == "2027-08-02"
    refused(lambda: w.preview("qldt", "term.update", id=w.hk1, starts_on="2027-08-09"), 409, "TERM_PUBLISHED")


def test_year_update_applies_the_rules_of_year_creation(world):
    w = world
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02")["id"]
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-03"), 422, "INVALID_INPUT")  # a Tuesday
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-09"), 422, "INVALID_INPUT")  # the year starts before week 1
    refused(lambda: w.preview("qldt", "year.update", id=year, starts_on="2027-08-09"), 422, "INVALID_INPUT")  # outside week 1
    w.do("qldt", "term.create", year_id=year, code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=15, exam_weeks=3, period_set="HUCE_15")
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-09", starts_on="2027-08-09"), 422, "INVALID_INPUT")  # HK1 before week 1
    done = w.do("qldt", "year.update", id=year, week1_monday="2027-07-26", starts_on="2027-07-28")
    assert (done["year"]["week1_monday"], done["year"]["terms"][0]["first_week"]) == ("2027-07-26", 2)


# ------------------------------------------------------------------------------------------- several weeks at once
def test_change_of_several_weeks_checks_the_periods_of_each_week(world):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    mid = w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (w.ai,))["id"]
    w.do("qldt", "meeting.change", id=mid, weeks=[6], period_from=7, period_to=9, reason="Phòng bận buổi sáng tuần 6")
    # Week 5 still has periods 1-3, so 1-2 fits it; week 6 starts at period 7 already and would end before it starts.
    error = refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[5, 6], period_to=2, reason="Rút ngắn buổi học"), 422, "INVALID_INPUT")
    assert "Tuần 6" in error.detail and "7–2" in error.detail
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[6, 5], period_from=8, reason="Bắt đầu muộn hơn"), 422, "INVALID_INPUT")
    both = w.do("qldt", "meeting.change", id=mid, weeks=[5, 6], period_from=7, period_to=8, reason="Dời cả hai tuần sang chiều")
    assert {(c["period_from"], c["period_to"]) for c in both["meeting"]["changes"].values()} == {(7, 8)}
