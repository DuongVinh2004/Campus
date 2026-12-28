"""A student's results, the staff's view of one student, and the results the registration reads (sections 6.5, 6.7 of the plan)."""
import pytest
from records_helpers import refused

from campus247.infrastructure.training.recorded_grades import RecordedGrades

POINTS = {"A": 4.0, "B+": 3.5, "B": 3.0, "C+": 2.5, "C": 2.0, "D+": 1.5, "D": 1.0, "F": 0.0}


def by_hand(rows):
    """The average written a second time, without the application's code: latest attempt after a failure, best after a pass."""
    held = {}
    for r in sorted(rows, key=lambda r: r["starts_on"]):
        if not r["counts_toward_credits"] or r["letter"] not in POINTS:
            continue
        old = held.get(r["course_code"])
        if old is None or old["letter"] == "F" or POINTS[r["letter"]] > POINTS[old["letter"]]:
            held[r["course_code"]] = r
    credits = sum(r["credits"] for r in held.values())
    return round(sum(POINTS[r["letter"]] * r["credits"] for r in held.values()) / credits + 1e-9, 2) if credits else None


def test_the_average_agrees_with_a_second_calculation(rw):
    rw.published(marks={"sv002": ("3", "2"), "sv003": ("9", "9,5")})
    rw.published(rw.web, marks={"sv001": ("5", "6"), "sv002": ("6", "7")}, lecturer="gv_cnpm", head="head_cnpm")
    rows = rw.store.query("""SELECT x.*, t.starts_on, k.counts_toward_credits FROM rec_results x JOIN trn_terms t ON t.id=x.term_id
                             JOIN rec_grade_sheets g ON g.id=x.sheet_id JOIN trn_sections s ON s.id=g.section_id JOIN trn_courses k ON k.id=s.course_id
                             WHERE x.superseded_by IS NULL""")
    assert len(rows) == 10
    for n in range(1, 6):
        code = f"2271000{n}"
        view = rw.records.transcript.mine(rw[f"sv00{n}"])
        assert view["average_x100"] / 100 == pytest.approx(by_hand([r for r in rows if r["student_code"] == code])), code
    failed = rw.records.transcript.mine(rw["sv002"])
    assert failed["earned_credits"] < rw.records.transcript.mine(rw["sv001"])["earned_credits"] and failed["since"] == "Học kỳ I 2027–2028"
    assert rw.records.transcript.mine(rw["sv010"]) | {"basis": "", "label": ""} == {
        "terms": [], "average_x100": None, "rank": None, "earned_credits": 0, "since": None, "basis": "", "label": ""}


def test_what_the_registration_reads(rw):
    """Not studied: neither. Studied and not published: pending. Published: passed or failed."""
    def grades(code="22710001"):
        return RecordedGrades.from_store(rw.store, code, rw.hk2)

    waiting = grades()
    assert waiting.attempted("608825") and waiting.pending("608825") and not waiting.passed("608825")
    assert not waiting.attempted("999999") and not waiting.pending("999999")
    rw.published(marks={"sv002": ("3", "2")}, standings={"sv003": "DEFERRED"})
    assert grades().passed("608825") and not grades().pending("608825")
    assert grades("22710002").attempted("608825") and not grades("22710002").passed("608825") and not grades("22710002").pending("608825")
    assert grades("22710003").pending("608825"), "a postponed exam is not a failure yet"
    assert not RecordedGrades.from_store(rw.store, "22710001", rw.hk1).attempted("608825"), "the term being registered for does not count"


def test_registration_warns_while_marks_are_out_and_blocks_a_failure(rw):
    from campus247.domain.training.rules import prerequisite_missing
    rw.published(marks={"sv002": ("3", "2")}, standings={"sv003": "DEFERRED"})
    told = {code: [(f.code, f.level) for f in prerequisite_missing("608829", ["608825"], RecordedGrades.from_store(rw.store, code, rw.hk2))]
            for code in ("22710001", "22710002", "22710003", "22710010")}
    assert told == {"22710001": [], "22710002": [("PREREQUISITE_MISSING", "BLOCK")], "22710003": [("PREREQUISITE_PENDING", "WARN")],
                    "22710010": [("PREREQUISITE_MISSING", "BLOCK")]}


# ------------------------------------------------------------------------------------------------ one student's record
def ticket(rw, who, status="IN_REVIEW", updated="2027-07-30T00:00:00+00:00"):
    with rw.store.tx() as c:
        c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,created_at,updated_at,idempotency_key,unit)
                     VALUES(?,?,?,'x',?,'OTHER','x','x','{}',?,?,?,?,'CTSV')""", (who + status, "HS-" + who + status, rw[who].subject_id, rw[who].student_code, status,
                                                                           updated, updated, who + status))


def opened(rw):
    return rw.store.query("SELECT actor, resource, detail FROM ops_audit WHERE action='student_record.view'")


def test_the_office_finds_and_opens_any_student_and_each_opening_is_logged(rw):
    rw.published()
    search = rw.records.student_records.search
    assert refused(search, rw["qldt"], "sv") == (422, "QUERY_TOO_SHORT")
    assert [x["student_code"] for x in search(rw["qldt"], "22710001")["items"]] == ["22710001"]
    many = search(rw["qldt"], "2271")
    assert len(many["items"]) == 20 and many["more"] and set(many["items"][0]) == {"student_code", "display_name", "class_code"}
    assert opened(rw) == []
    view = rw.records.student_records.open(rw["qldt"], "22710001")
    assert view["transcript"]["terms"][0]["items"][0]["letter"] == "B" and {c["section_code"] for c in view["classes"]} == {"AI-01", "WEB-01", "ML-01"}
    assert [(x["actor"], x["resource"], x["detail"]) for x in opened(rw)] == [(rw["qldt"].subject_id, "22710001", '{"grades": true}')]


def test_an_officer_of_another_office_opens_only_the_students_of_its_cases(rw):
    import dataclasses
    rw.published()
    service, office = rw.records.student_records, {unit: dataclasses.replace(rw["support"], unit_ids=(unit,)) for unit in ("TAI_CHINH", "CTSV", "MOT_CUA")}
    ticket(rw, "sv001")

    def found(unit):
        return [x["student_code"] for x in service.search(office[unit], "2271")["items"]]
    assert (found("TAI_CHINH"), found("CTSV"), found("MOT_CUA")) == ([], ["22710001"], ["22710001"])
    assert refused(service.open, office["TAI_CHINH"], "22710001") == (404, "NOT_FOUND") and service.open(office["CTSV"], "22710001")
    with rw.store.tx() as c:
        c.execute("UPDATE ops_tickets SET assignee_subject_id=?", (rw["support"].subject_id,))
    assert found("TAI_CHINH") == ["22710001"], "the officer who holds the case"


def test_a_support_officer_sees_only_students_who_asked_and_no_marks(rw):
    rw.published()
    service = rw.records.student_records
    assert service.search(rw["support"], "2271")["items"] == [] and refused(service.open, rw["support"], "22710001") == (404, "NOT_FOUND")
    ticket(rw, "sv001")
    ticket(rw, "sv002", "RESOLVED", "2027-05-01T00:00:00+00:00")  # answered long ago
    assert [x["student_code"] for x in service.search(rw["support"], "2271")["items"]] == ["22710001"]
    view = service.open(rw["support"], "22710001")
    assert view["transcript"] is None and set(view["contact"]) == {"personal_email", "phone"} and '"letter"' not in str(view)
    assert refused(service.open, rw["support"], "22710002") == (404, "NOT_FOUND")
    assert len(opened(rw)) == 1
    for who in ("sv001", "gv_khmt", "head_khmt", "sysadmin", "bgh"):
        assert refused(service.search, rw[who], "2271") == (403, "FORBIDDEN"), who
