"""P2: a student reports "missing information" and agrees to send the (redacted) question. Nothing is linked to the person."""
from __future__ import annotations

import sqlite3
import unicodedata
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campus247.application.knowledge.answer_quality import ReleaseRejected
from campus247.application.knowledge.gap_reports import CONSENT_VERSION, DAILY_LIMIT, PERSON_DAILY_LIMIT, GapReportStore, PersonLimit, redact
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation.identity import IdentityMiddleware
from campus247.presentation.knowledge_quality import create_gap_report_router

NOW = datetime(2026, 11, 21, 3, 0, tzinfo=UTC)
D = timedelta(days=1)
H = timedelta(hours=1)
# Releases the fake serving chain knows: one built after the reports in these tests, one built before them.
RELEASES = {"rel-31": NOW + H, "rel-old": NOW - 2 * D}


async def release_time(release_id):
    return RELEASES.get(release_id)


@pytest.fixture
def store(tmp_path):
    return GapReportStore(tmp_path / "gap-reports.sqlite3")


def test_a_report_sent_again_after_a_lost_answer_is_one_report_the_person_can_still_delete(store):
    key = generate_uuid7()
    lost = store.submit("Khi nào nhận bằng tốt nghiệp?", subject_id="s1", at=NOW, key=key)
    again = store.submit("Khi nào nhận bằng tốt nghiệp?", subject_id="s1", at=NOW + H, key=key)
    assert again == lost and store.total(now=NOW + H) == 1
    assert store.submit("Khi nào nhận bằng tốt nghiệp?", subject_id="s1", at=NOW, key=generate_uuid7()).delete_code != lost.delete_code
    assert store.submit("Câu hỏi khác thì sao?", subject_id="s1", at=NOW, key=key).delete_code != lost.delete_code
    # A key anybody could guess does not decide the code that deletes the report.
    assert store.submit("Học phí?", at=NOW, key="1").delete_code != store.submit("Học phí?", at=NOW, key="1").delete_code
    assert store.delete(again.delete_code) and not store.delete(lost.delete_code)


class TestRedact:
    def test_hides_phone_email_identity_number_and_student_ids(self):
        text = "Em có mã số 20211234, gọi 0912 345 678, mail an@gmail.com, căn cước 012345678901 hỏi về học phí"
        result = redact(text)
        assert result is not None
        for leaked in ("20211234", "0912", "gmail", "012345678901"):
            assert leaked not in result
        assert "học phí" in result and "[đã ẩn]" in result

    def test_a_question_without_personal_data_is_unchanged(self):
        assert redact("Điều kiện xét học bổng khuyến khích học tập?") == "Điều kiện xét học bổng khuyến khích học tập?"

    def test_text_is_dropped_when_something_id_like_survives(self):
        assert redact("Mã của em là SV2021123 thì tra ở đâu") is None

    @pytest.mark.parametrize("name", ["Nguyễn Văn An", "Trần Thị Bích Ngọc", "PHẠM MINH ĐỨC", "Đỗ Minh Đức", "Lê Vy", "Hồ Ngọc Hà"])
    def test_hides_full_names(self, name):
        for text in (f"Bạn {name} lớp 68KTE hỏi học phí", f"Điểm của {unicodedata.normalize('NFD', name)}, em hỏi giúp"):
            result = redact(text)
            assert name not in unicodedata.normalize("NFC", result) and "[đã ẩn]" in result
            assert name.split()[-1] not in unicodedata.normalize("NFC", result)

    @pytest.mark.parametrize("text", [
        "Môn Tư tưởng Hồ Chí Minh mấy tín chỉ?", "Lý thuyết và Lý do hoãn thi", "Học phần Cao học và Hà Nội có cơ sở nào?",
        "TỈ LỆ ĐỖ TỐT NGHIỆP NĂM NAY", "HỌC CAO HỌC CẦN GÌ", "Mai em thi, Từ kỳ sau đăng ký thế nào?", "Phòng Đào tạo và Phòng Đào Tạo khác gì?",
        "Khoa Công nghệ Thông tin ở đâu?", "Trường Đại học Xây dựng Hà Nội tuyển sinh thế nào?"])
    def test_course_and_place_names_stay_where_they_are_not_a_person(self, text):
        assert redact(text) == text

    def test_only_the_name_is_hidden_not_the_words_after_it(self):
        assert redact("Thầy Nguyễn Văn An dạy môn nào, cô Trần Thu thì sao?") == "Thầy [đã ẩn] dạy môn nào, cô [đã ẩn] thì sao?"


class TestStore:
    def test_a_report_keeps_the_redacted_text_and_a_hashed_delete_code(self, store, tmp_path):
        receipt = store.submit("Học phí kỳ này nộp ở đâu? gọi 0912345678", at=NOW)
        assert receipt.text_kept and "0912345678" not in (receipt.question or "")
        raw = sqlite3.connect(tmp_path / "gap-reports.sqlite3").execute("SELECT * FROM gap_reports").fetchall()
        assert len(raw) == 1 and receipt.delete_code not in str(raw)  # only a hash of the code is stored
        columns = [c[1] for c in sqlite3.connect(tmp_path / "gap-reports.sqlite3").execute("PRAGMA table_info(gap_reports)")]
        assert not {"subject_id", "conversation_id", "user", "student_code"} & set(columns)

    def test_expires_after_90_days_and_is_purged(self, store):
        store.submit("Câu hỏi mới về lịch thi", at=NOW - 1 * D)
        store.submit("Câu hỏi cũ về lịch thi", at=NOW - 91 * D)
        assert [s["question"] for s in store.samples(now=NOW)] == ["Câu hỏi mới về lịch thi"]
        assert store.purge(now=NOW) == 1

    def test_the_delete_code_removes_the_report_once(self, store):
        receipt = store.submit("Câu hỏi về lịch thi", at=NOW)
        assert store.delete("sai-ma") is False
        assert store.delete(receipt.delete_code) is True
        assert store.delete(receipt.delete_code) is False
        assert store.samples(now=NOW) == []

    def test_the_reports_of_the_week_include_those_kept_without_words(self, store):
        store.submit("Câu hỏi về lịch thi", at=NOW - 1 * D)
        store.submit("Mã sinh viên 2021603456 của em chưa có điểm", at=NOW - 2 * D)
        store.submit("Câu hỏi tuần trước", at=NOW - 8 * D)
        assert store.recent(now=NOW) == 2 and store.total(now=NOW) == 3

    def test_an_unsafe_text_is_counted_but_not_kept(self, store):
        receipt = store.submit("Mã của em là SV2021123 thì tra ở đâu", at=NOW)
        assert receipt.text_kept is False and store.samples(now=NOW) == [] and store.total(now=NOW) == 1

    def test_one_person_cannot_use_up_the_reports_of_everyone(self, store):
        for _ in range(PERSON_DAILY_LIMIT):
            store.submit("Câu hỏi về lịch thi", subject_id="student-1", at=NOW)
        with pytest.raises(PersonLimit):
            store.submit("Câu hỏi về lịch thi", subject_id="student-1", at=NOW)
        assert store.total(now=NOW) == PERSON_DAILY_LIMIT  # the refused one left nothing
        store.submit("Câu hỏi về lịch thi", subject_id="student-2", at=NOW)
        store.submit("Câu hỏi về lịch thi", subject_id="student-1", at=NOW + D)

    def test_the_count_per_person_names_nobody_and_goes_with_its_day(self, tmp_path):
        path = tmp_path / "gap-reports.sqlite3"
        first, again = GapReportStore(path, sender_key=b"k"), GapReportStore(path, sender_key=b"k")
        first.submit("Câu hỏi về lịch thi", subject_id="student-1", at=NOW)
        again.submit("Câu hỏi về học phí", subject_id="student-1", at=NOW)  # two API workers share the count
        db = sqlite3.connect(path)
        [(day, sender, reports)] = db.execute("SELECT * FROM gap_report_senders").fetchall()
        assert (day, reports) == ("2026-11-21", 2) and "student-1" not in sender and len(sender) == 64
        assert not any("student-1" in str(row) for table in ("gap_reports", "gap_report_senders") for row in db.execute(f"SELECT * FROM {table}"))
        db.close()
        first.purge(now=NOW + D)
        assert sqlite3.connect(path).execute("SELECT COUNT(*) FROM gap_report_senders").fetchone() == (0,)

    def test_a_daily_limit_stops_flooding(self, store):
        for _ in range(DAILY_LIMIT):
            store.submit("Câu hỏi về lịch thi", at=NOW)
        with pytest.raises(OverflowError):
            store.submit("Câu hỏi về lịch thi", at=NOW)


class Adapter:
    def __init__(self):
        self.contexts = {}

    def resolve_token(self, token):
        if token in self.contexts:
            return self.contexts[token]
        raise ValueError("bad token")


@pytest.fixture
def client(store):
    adapter = Adapter()
    for token, role in (("kadmin", IdentityRole.KNOWLEDGE_ADMIN), ("student", IdentityRole.STUDENT), ("officer", IdentityRole.SUPPORT_OFFICER)):
        now = datetime.now(UTC)
        adapter.contexts[token] = IdentityContext(subject_id=generate_uuid7(), external_subject="s", issuer="t", roles=(role,), display_name="T", auth_time=now,
                                                  expires_at=now + timedelta(hours=1), tenant_id="t", session_id=generate_uuid7(),
                                                  student_code="SV1" if role == IdentityRole.STUDENT else None)
    app = FastAPI()
    app.add_middleware(IdentityMiddleware, adapter=adapter)
    app.include_router(create_gap_report_router(store, clock=lambda: NOW, release_time=release_time))
    with TestClient(app) as test_client:
        yield test_client


def auth(token):
    return {"Authorization": f"Bearer {token}"}


class TestApi:
    body = {"question": "Học phí kỳ này nộp ở đâu?", "consent": True, "consent_version": CONSENT_VERSION}

    def test_anonymous_cannot_report(self, client):
        assert client.post("/v1/answer-gap-reports", json=self.body).status_code == 401

    def test_a_student_who_consents_gets_a_receipt_and_the_kept_text(self, client):
        reply = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body)
        assert reply.status_code == 201
        data = reply.json()
        assert data["text_kept"] is True and data["question"] == self.body["question"] and data["delete_code"] and data["expires_at"].startswith("2027-02-19")

    @pytest.mark.parametrize("change", [{"consent": False}, {"consent_version": "old"}, {"question": "ab"}, {"question": "x" * 501}])
    def test_no_consent_or_a_bad_body_stores_nothing(self, client, store, change):
        reply = client.post("/v1/answer-gap-reports", headers=auth("student"), json={**self.body, **change})
        assert reply.status_code == 422 and store.total(now=NOW) == 0

    def test_the_student_can_delete_with_the_code_only(self, client, store):
        code = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body).json()["delete_code"]
        assert client.post("/v1/answer-gap-reports/delete", headers=auth("student"), json={"delete_code": "khong-dung"}).status_code == 404
        assert client.post("/v1/answer-gap-reports/delete", headers=auth("student"), json={"delete_code": code}).status_code == 200
        assert store.total(now=NOW) == 0

    def test_only_a_manager_reads_the_reports(self, client):
        client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body)
        assert client.get("/v1/knowledge/gap-reports", headers=auth("student")).status_code == 403
        assert client.get("/v1/knowledge/gap-reports", headers=auth("officer")).status_code == 403
        data = client.get("/v1/knowledge/gap-reports", headers=auth("kadmin")).json()
        assert data["total"] == 1 and [s["question"] for s in data["samples"]] == [self.body["question"]]
        assert "delete_code" not in str(data) and "subject" not in str(data)

    def test_responses_are_not_cached(self, client):
        reply = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body)
        assert reply.headers["Cache-Control"] == "no-store"


class TestGrouping:
    def test_similar_questions_share_a_group_and_the_biggest_group_comes_first(self):
        from campus247.application.knowledge.gap_reports import group_samples
        rows = [
            {"id": 1, "at": "2026-11-20T01:00:00Z", "expires_at": "x", "question": "Học phí kỳ này nộp ở đâu?"},
            {"id": 2, "at": "2026-11-21T01:00:00Z", "expires_at": "x", "question": "Nộp học phí kỳ này ở đâu ạ"},
            {"id": 3, "at": "2026-11-21T02:00:00Z", "expires_at": "x", "question": "Lịch thi cuối kỳ lớp SQL khi nào"},
            {"id": 4, "at": "2026-11-19T01:00:00Z", "expires_at": "x", "question": "Hoc phi ky nay nop o dau"},
        ]
        groups = group_samples(rows)
        assert [g["count"] for g in groups] == [3, 1]
        assert sorted(groups[0]["ids"]) == [1, 2, 4] and groups[0]["last_at"] == "2026-11-21T01:00:00Z"
        assert groups[0]["question"] == "Nộp học phí kỳ này ở đâu ạ"  # the most recent wording represents the group

    def test_no_samples_no_groups(self):
        from campus247.application.knowledge.gap_reports import group_samples
        assert group_samples([]) == []

    def test_the_manager_list_carries_the_groups(self, client):
        for question in ("Học phí kỳ này nộp ở đâu?", "Nộp học phí kỳ này ở đâu ạ"):
            client.post("/v1/answer-gap-reports", headers=auth("student"), json={"question": question, "consent": True, "consent_version": CONSENT_VERSION})
        data = client.get("/v1/knowledge/gap-reports", headers=auth("kadmin")).json()
        assert [g["count"] for g in data["groups"]] == [2]


class TestDecisions:
    """Closing the loop (core feature 3): a manager records what was done about reported questions."""

    def test_a_decision_applies_to_kept_reports_and_names_no_student(self, store, tmp_path):
        first = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW)
        second = store.submit("Nộp học phí kỳ này ở đâu ạ", at=NOW)
        assert store.decide([first.report_id, second.report_id, 999], action="RESOLVED", note="Đã thêm thông báo học phí",
                            release_ref="rel-31", actor="manager-1", now=NOW, release_at=NOW + H) == 2
        group = __import__("campus247.application.knowledge.gap_reports", fromlist=["group_samples"]).group_samples(store.samples(now=NOW))[0]
        assert group["decision"]["action"] == "RESOLVED" and group["decision"]["release_ref"] == "rel-31" and group["open"] is False
        columns = [c[1] for c in sqlite3.connect(tmp_path / "gap-reports.sqlite3").execute("PRAGMA table_info(gap_report_decisions)")]
        assert columns == ["report_id", "at", "action", "note", "release_ref", "actor"]

    @pytest.mark.parametrize("change", [{"action": "DONE"}, {"note": " "}, {"note": "x" * 501}, {"action": "RESOLVED", "release_ref": " "},
                                        {"release_ref": "r" * 101}])
    def test_a_bad_decision_is_refused(self, store, change):
        report = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW)
        args = {"action": "NEEDS_SOURCE", "note": "Cần nguồn", "release_ref": "", **change}
        with pytest.raises(ValueError):
            store.decide([report.report_id], actor="m", now=NOW, **args)

    def test_unknown_expired_or_too_many_ids_are_refused(self, store):
        old = store.submit("Câu hỏi cũ về lịch thi", at=NOW - 91 * D)
        with pytest.raises(LookupError):
            store.decide([old.report_id, 12345], action="NEEDS_SOURCE", note="n", release_ref="", actor="m", now=NOW)
        with pytest.raises(ValueError):
            store.decide(list(range(1, 202)), action="NEEDS_SOURCE", note="n", release_ref="", actor="m", now=NOW)
        with pytest.raises(ValueError):
            store.decide([True], action="NEEDS_SOURCE", note="n", release_ref="", actor="m", now=NOW)

    def test_a_new_report_on_a_handled_question_reopens_the_group(self, store):
        from campus247.application.knowledge.gap_reports import group_samples
        first = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW - D)
        store.decide([first.report_id], action="OUT_OF_SCOPE", note="Không thuộc phạm vi", release_ref="", actor="m", now=NOW - D)
        assert group_samples(store.samples(now=NOW))[0]["open"] is False
        store.submit("Nộp học phí kỳ này ở đâu ạ", at=NOW)
        group = group_samples(store.samples(now=NOW))[0]
        assert group["count"] == 2 and group["decision"] is None and group["open"] is True

    def test_needs_source_is_acknowledged_but_still_open_and_open_groups_come_first(self, store):
        from campus247.application.knowledge.gap_reports import group_samples
        handled = [store.submit(q, at=NOW) for q in ("Lịch thi cuối kỳ lớp SQL khi nào", "Lich thi cuoi ky lop SQL khi nao")]
        waiting = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW - D)
        store.decide([r.report_id for r in handled], action="RESOLVED", note="Đã có lịch thi", release_ref="rel-32", actor="m", now=NOW,
                     release_at=NOW + H)
        store.decide([waiting.report_id], action="NEEDS_SOURCE", note="Chờ phòng tài chính", release_ref="", actor="m", now=NOW)
        groups = group_samples(store.samples(now=NOW))
        assert [(g["count"], g["open"]) for g in groups] == [(1, True), (2, False)]
        assert groups[0]["decision"]["action"] == "NEEDS_SOURCE"

    def test_resolved_needs_a_served_release_built_after_the_newest_report(self, store):
        older = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW - D)
        newer = store.submit("Nộp học phí kỳ này ở đâu ạ", at=NOW)
        args = {"action": "RESOLVED", "note": "Đã thêm thông báo", "release_ref": "rel-x", "actor": "m", "now": NOW}
        ids = [older.report_id, newer.report_id]
        with pytest.raises(ReleaseRejected) as unknown:
            store.decide(ids, **args, release_at=None)
        assert unknown.value.code == "UNKNOWN_RELEASE"
        for built in (NOW - 2 * D, NOW - H, NOW):  # before both, between them, at the same moment as the newest
            with pytest.raises(ReleaseRejected) as old:
                store.decide(ids, **args, release_at=built)
            assert old.value.code == "RELEASE_TOO_OLD"
        assert store.decide(ids, **args, release_at=NOW + H) == 2
        assert store.decide(ids, action="OUT_OF_SCOPE", note="n", release_ref="", actor="m", now=NOW) == 2  # other actions need no release

    def test_the_receipt_code_reads_the_decision_but_not_the_note_or_the_manager(self, store):
        receipt = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW)
        assert store.status(receipt.delete_code, now=NOW) == {"reported_at": "2026-11-21T03:00:00Z", "expires_at": receipt.expires_at, "decision": None}
        store.decide([receipt.report_id], action="NEEDS_SOURCE", note="Chờ phòng tài chính gửi", release_ref="", actor="manager-7", now=NOW)
        status = store.status(receipt.delete_code, now=NOW)
        assert status["decision"]["action"] == "NEEDS_SOURCE" and "Chờ" not in str(status) and "manager-7" not in str(status)
        assert store.status("sai-ma", now=NOW) is None and store.status(receipt.delete_code, now=NOW + 91 * D) is None

    def test_deleting_a_report_removes_its_decision(self, store, tmp_path):
        report = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW)
        store.decide([report.report_id], action="NEEDS_SOURCE", note="n", release_ref="", actor="m", now=NOW)
        store.delete(report.delete_code)
        assert sqlite3.connect(tmp_path / "gap-reports.sqlite3").execute("SELECT COUNT(*) FROM gap_report_decisions").fetchone()[0] == 0


class TestDecisionApi:
    body = {"question": "Học phí kỳ này nộp ở đâu?", "consent": True, "consent_version": CONSENT_VERSION}

    def test_only_a_manager_decides_and_the_list_shows_it(self, client):
        report_id = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body).json()["report_id"]
        decision = {"ids": [report_id], "action": "RESOLVED", "note": "Đã thêm thông báo", "release_ref": "rel-31"}
        assert client.post("/v1/knowledge/gap-reports/decision", json=decision).status_code == 401
        for token in ("student", "officer"):
            assert client.post("/v1/knowledge/gap-reports/decision", headers=auth(token), json=decision).status_code == 403
        reply = client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision)
        assert reply.status_code == 200 and reply.json() == {"decided": 1, "action": "RESOLVED"} and reply.headers["Cache-Control"] == "no-store"
        group = client.get("/v1/knowledge/gap-reports", headers=auth("kadmin")).json()["groups"][0]
        assert group["open"] is False and group["decision"]["release_ref"] == "rel-31" and "actor" not in group["decision"]

    @pytest.mark.parametrize("release_ref,code", [("khong-co", "UNKNOWN_RELEASE"), ("rel-old", "RELEASE_TOO_OLD")])
    def test_resolved_with_a_release_that_cannot_have_answered_is_refused(self, client, release_ref, code):
        report_id = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body).json()["report_id"]
        decision = {"ids": [report_id], "action": "RESOLVED", "note": "Đã thêm thông báo", "release_ref": release_ref}
        reply = client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision)
        assert reply.status_code == 422 and reply.json()["code"] == code and reply.json()["detail"]
        assert client.get("/v1/knowledge/gap-reports", headers=auth("kadmin")).json()["groups"][0]["open"] is True

    def test_without_a_release_lookup_resolved_is_refused(self, store):
        app = FastAPI()
        adapter = Adapter()
        now = datetime.now(UTC)
        adapter.contexts["kadmin"] = IdentityContext(subject_id=generate_uuid7(), external_subject="s", issuer="t", roles=(IdentityRole.KNOWLEDGE_ADMIN,),
                                                     display_name="T", auth_time=now, expires_at=now + H, tenant_id="t", session_id=generate_uuid7())
        app.add_middleware(IdentityMiddleware, adapter=adapter)
        app.include_router(create_gap_report_router(store, clock=lambda: NOW))
        report = store.submit("Học phí kỳ này nộp ở đâu?", at=NOW)
        decision = {"ids": [report.report_id], "action": "RESOLVED", "note": "Đã thêm", "release_ref": "rel-31"}
        with TestClient(app) as test_client:
            reply = test_client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision)
        assert reply.status_code == 422 and reply.json()["code"] == "UNKNOWN_RELEASE"

    def test_a_student_reads_what_happened_with_the_receipt_code(self, client):
        receipt = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body).json()
        code = {"delete_code": receipt["delete_code"]}
        assert client.post("/v1/answer-gap-reports/status", json=code).status_code == 401
        before = client.post("/v1/answer-gap-reports/status", headers=auth("student"), json=code)
        assert before.status_code == 200 and before.json()["decision"] is None and before.headers["Cache-Control"] == "no-store"
        decision = {"ids": [receipt["report_id"]], "action": "RESOLVED", "note": "Ghi chú nội bộ", "release_ref": "rel-31"}
        assert client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision).status_code == 200
        after = client.post("/v1/answer-gap-reports/status", headers=auth("student"), json=code).json()
        assert after["decision"]["action"] == "RESOLVED" and "Ghi chú" not in str(after) and "release_ref" not in after["decision"]
        assert client.post("/v1/answer-gap-reports/status", headers=auth("student"), json={"delete_code": "sai-ma-nhan"}).status_code == 404

    @pytest.mark.parametrize("change", [{"action": "DONE"}, {"note": ""}, {"ids": []}, {"ids": [0]}, {"action": "RESOLVED", "release_ref": ""}])
    def test_a_bad_decision_is_422(self, client, change):
        report_id = client.post("/v1/answer-gap-reports", headers=auth("student"), json=self.body).json()["report_id"]
        decision = {"ids": [report_id], "action": "NEEDS_SOURCE", "note": "n", "release_ref": "", **change}
        assert client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision).status_code == 422

    def test_an_unknown_report_is_404(self, client):
        decision = {"ids": [4242], "action": "NEEDS_SOURCE", "note": "n"}
        assert client.post("/v1/knowledge/gap-reports/decision", headers=auth("kadmin"), json=decision).status_code == 404
