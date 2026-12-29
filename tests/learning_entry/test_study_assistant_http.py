"""Lecture assistant through the real HTTP entry (synthetic accounts, synthetic PDF, a fake model gateway).

What is checked: the assistant answers from the whole file (a page other than the one on screen), every quote is verbatim on
the page it names, an unsupported draft is never shown, contact details never reach the model, the daily limit, the lecturer
switch with preview/confirmation/audit (decision Q10), the k >= 3 page statistics, quiz and grading, history, the byte
budget, and the scanned-page fallback to the reviewed OCR text.
"""
import asyncio
import hashlib
import json

import pytest

from campus247.application.learning import study_assistant as study
from campus247.application.learning.study_assistant import INPUT_BYTES
from campus247.infrastructure.llm.egress_policy import EgressPolicy
from campus247.infrastructure.llm.openai_adapter import OpenAICompatibleAdapter
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from test_session_revocation_boundary import Class, call, confirmed, env, make_pdf  # noqa: F401

PAGES = [
    "Chương 1. Ứng suất pháp\nỨng suất pháp σ bằng lực dọc N chia cho diện tích mặt cắt A: σ = N / A.\nLiên hệ giảng viên: gv.nguyen@huce.edu.vn, 0912345678.",
    "Chương 1 (tiếp). Biến dạng dài tương đối ε là độ dãn dài chia cho chiều dài ban đầu.",
    "Chương 2. Định luật Hooke\nTrong giới hạn đàn hồi, σ = E · ε, với E là mô đun đàn hồi của vật liệu.",
    "Chương 2 (tiếp). Thép xây dựng có mô đun đàn hồi khoảng 200 GPa.",
]
ANSWER_QUOTE = "Trong giới hạn đàn hồi, σ = E · ε, với E là mô đun đàn hồi của vật liệu."


ADAPTER = OpenAICompatibleAdapter("deepseek", "https://api.deepseek.com", "x", "deepseek-flash", default_timeout_sec=5,
                                  disable_thinking=True, json_mode=True)


def leaves_the_server(request):
    """What the gateway does before any network call: the real outbound policy and the real bound of one call. Without it a request
    the provider gateway refuses looks fine here (that is how lectures of more than a few pages came to be refused)."""
    payload = ADAPTER._build_payload(request)
    EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", **payload})
    assert len(json.dumps(payload, ensure_ascii=False).encode()) + 512 <= 28_000


def content(request):
    return json.loads("".join(item["content"] for item in request.input_items))


class FakeGateway:
    def __init__(self, draft=None, supported=True):
        self.draft, self.supported, self.requests = draft, supported, []

    async def generate(self, request):
        leaves_the_server(request)
        self.requests.append(request)
        body = content(request)
        if request.route_id == "learning_study_verification":
            value = {"supported": self.supported, "answers_question": True}
        else:
            value = self.draft(body) if callable(self.draft) else self.draft
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake-model", output_text=json.dumps(value, ensure_ascii=False))

    def main(self):
        return [content(r) for r in self.requests if r.route_id == "learning_study_assistant"]


def answered(page=3, quote=ANSWER_QUOTE, **extra):
    return {"status": "ANSWERED", "answer": "Theo trang 3, $\\sigma = E\\varepsilon$ khi vật liệu còn đàn hồi.",
            "citations": [{"page_no": page, "quote": quote}], "illustrative": False,
            "follow_ups": ["Mô đun đàn hồi của thép là bao nhiêu?"], "quiz": [], "verdict": None} | extra


@pytest.fixture
def room(env):
    lifecycle = env[0]
    room = Class(lifecycle)
    admin = lifecycle[2]["SYSTEM_ADMIN"]
    payload = {"actor_subject_id": lifecycle[3]["STUDENT_2"]["subject_id"], "role": "STUDENT"}
    joined = call(room.client, "POST", f"/offerings/{room.oid}/members", admin,
                  json=confirmed(room.client, "member-create", room.oid, payload, admin))
    assert joined.status_code == 200, joined.text
    material = room.material("Sức bền vật liệu")
    data = make_pdf(len(PAGES))
    room.material_id = material["id"]
    room.version_id = room.upload_and_publish(material["id"], data)
    room.digest = hashlib.sha256(data).hexdigest()
    room.service.__dict__.pop("_study_indexes", None)

    async def extract_pages(storage_key, page_count):
        assert page_count == len(PAGES)
        return list(PAGES)

    room.service.blobs.extract_pages = extract_pages
    room.gateway = FakeGateway(answered())
    room.service.ai_gateway, room.service.ai_verifier = room.gateway, object()
    room.service.ai_source_hashes = frozenset({room.digest})
    room.headers = lifecycle[2]
    return room


def ask(room, headers=None, **body):
    payload = {"page_no": 1, "question": "σ = E·ε nghĩa là gì?"} | body
    return call(room.client, "POST", f"/versions/{room.version_id}/study-questions", headers or room.student, json=payload)


def settings(room, enabled=True, modes=None, revision=None, headers=None):
    headers = headers or room.teacher
    if revision is None:
        revision = capability(room, headers)["settings"]["revision"]
    payload = {"revision": revision, "enabled": enabled, "modes": modes or list(study.STUDY_MODES)}
    body = confirmed(room.client, "study-assistant-settings", room.material_id, payload, headers)
    return call(room.client, "PUT", f"/materials/{room.material_id}/study-assistant", headers, json=body)


def capability(room, headers=None):
    row = call(room.client, "GET", f"/versions/{room.version_id}", headers or room.student)
    assert row.status_code == 200, row.text
    return row.json()["capabilities"]["study_assistant"]


# ------------------------------------------------------------------------------------------------ answering
def test_a_question_is_answered_from_another_page_of_the_lecture(room):
    reply = ask(room)
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["status"] == "ANSWERED"
    assert body["citations"] == [{"page_no": 3, "quote": ANSWER_QUOTE, "kind": "PAGE", "source": "PDF"}]
    assert body["follow_ups"] == ["Mô đun đàn hồi của thép là bao nhiêu?"]
    assert body["remaining_today"] == study.DAILY_LIMIT - 1
    sent = room.gateway.main()[0]
    assert sent["current_page"] == 1
    assert {s["page_no"] for s in sent["sources"]} >= {1, 3}            # the page on screen and the page that answers
    assert [r.route_id for r in room.gateway.requests] == ["learning_study_assistant", "learning_study_verification"]
    verify = content(room.gateway.requests[1])
    assert {s["page_no"] for s in verify["sources"]} == {3}            # the checker sees only the cited pages


def test_somebody_who_is_not_signed_in_is_asked_to_sign_in_before_the_form_is_judged(room):
    wrong = {"page_no": 0, "question": 7, "extra": True}
    asked = [call(room.client, "POST", f"/versions/{room.version_id}/study-questions", who, json=wrong) for who in ({}, room.student)]
    assert [a.status_code for a in asked] == [401, 422], [a.text for a in asked]
    assert asked[0].json()["code"] == "AUTHENTICATION_REQUIRED" and room.gateway.requests == []


def test_a_quote_that_is_not_on_the_named_page_is_never_shown(room):
    room.gateway.draft = answered(page=2)                                # right words, wrong page
    body = ask(room).json()
    assert body["status"] == "UNVERIFIED" and body["answer"] is None and body["citations"] == []
    assert 3 in [p["page_no"] for p in body["related_pages"]]          # the student still gets where to look
    assert [r.route_id for r in room.gateway.requests] == ["learning_study_assistant"] * 2   # written once more, never checked
    assert "nguyên văn" in room.gateway.requests[1].system_instructions.splitlines()[-1]


def test_an_answer_the_checker_does_not_support_is_withheld(room):
    room.gateway.supported = False
    body = ask(room).json()
    assert body["status"] == "UNVERIFIED" and body["answer"] is None


def test_not_in_the_material_and_out_of_scope_are_said_plainly(room):
    # The draft's refusal text is never shown: it is not checked against the pages and could carry a claim.
    room.gateway.draft = {"status": "NOT_IN_MATERIAL", "answer": "Bài giảng không đề cập, nhưng thường I = 42 kg·m².", "citations": [],
                          "follow_ups": ["Mô men quán tính của dầm chữ nhật?"]}
    body = ask(room, question="Mô men quán tính là gì?").json()
    assert body["status"] == "NOT_IN_MATERIAL" and "42" not in body["answer"] and "hỏi giảng viên" in body["answer"]
    assert body["follow_ups"] == ["Mô men quán tính của dầm chữ nhật?"]
    room.gateway.draft = {"status": "OUT_OF_SCOPE", "answer": "Học phí là 9 triệu, xem http://bit.ly/x", "citations": []}
    body = ask(room, question="Học phí kỳ này bao nhiêu?").json()
    assert body["status"] == "OUT_OF_SCOPE" and "Trợ lý học vụ" in body["answer"] and "9 triệu" not in body["answer"] and "http" not in body["answer"]
    assert len([r for r in room.gateway.requests if r.route_id == "learning_study_verification"]) == 0


def test_every_reply_carries_the_same_lists(room):
    """A refusal without "quiz" took the lecture page down in the browser (found by a student walk on the deployed site, 27/12/2026)."""
    seen = {}
    for draft in ({"status": "NOT_IN_MATERIAL"}, {"status": "OUT_OF_SCOPE"}, {"status": "HOMEWORK"}, {"status": "nonsense"},
                  {"status": "CLARIFY", "follow_ups": ["Dầm chịu uốn là gì?", "Thanh chịu kéo là gì?"]}, answered()):
        room.gateway.draft = draft
        body = ask(room).json()
        seen[body["status"]] = {k: isinstance(body.get(k), list) for k in ("citations", "follow_ups", "quiz")}
    assert set(seen) == {"NOT_IN_MATERIAL", "OUT_OF_SCOPE", "HOMEWORK", "UNVERIFIED", "CLARIFY", "ANSWERED"}
    assert all(all(lists.values()) for lists in seen.values()), seen


def test_contact_details_never_reach_the_model(room):
    ask(room, question="Gọi 0987654321 hay gửi sv.a@gmail.com?", quote="gv.nguyen@huce.edu.vn")
    raw = json.dumps([r.input_items for r in room.gateway.requests], ensure_ascii=False)
    for secret in ("gv.nguyen@huce.edu.vn", "0912345678", "0987654321", "sv.a@gmail.com"):
        assert secret not in raw
    assert "[email]" in raw and "[số điện thoại]" in raw


def test_history_and_the_selected_passage_go_with_the_question_and_stay_bounded(room):
    history = [{"role": "student" if i % 2 == 0 else "assistant", "text": f"lượt {i} " + "x" * 2000} for i in range(10)]
    reply = ask(room, quote="σ = N / A", history=history)
    assert reply.status_code == 200, reply.text
    sent = room.gateway.main()[0]
    assert sent["selected_quote"] == "σ = N / A"
    assert len(sent["history"]) == 6 and sent["history"][-1]["text"].startswith("lượt 9")
    assert all(len(t["text"]) <= 900 for t in sent["history"])


def test_the_request_stays_under_the_provider_byte_bound(room):
    big = ["Chương {}. ".format(i + 1) + ("ứng suất biến dạng đàn hồi " * 400) for i in range(len(PAGES))]

    async def extract_pages(storage_key, page_count):
        return big

    room.service.blobs.extract_pages = extract_pages
    room.service.__dict__.pop("_study_indexes", None)
    room.gateway.draft = {"status": "NOT_IN_MATERIAL", "answer": "", "citations": []}
    assert ask(room, mode="summary", scope="document").status_code == 200
    request = room.gateway.requests[0]
    size = len(json.dumps([request.system_instructions, request.input_items], ensure_ascii=False).encode())
    assert INPUT_BYTES * 0.7 < size < INPUT_BYTES                         # full, and within the bound


def test_the_daily_limit_counts_per_student(room):
    room.service.study_daily_limit = 2
    assert ask(room).status_code == 200
    assert ask(room).json()["remaining_today"] == 0
    refused = ask(room)
    assert refused.status_code == 429 and refused.json()["code"] == "STUDY_DAILY_LIMIT"
    assert ask(room, headers=room.headers["STUDENT_2"]).status_code == 200   # another student is not affected


# ------------------------------------------------------------------------------------------------ modes
def test_a_quiz_hides_its_quotes_and_a_check_grades_from_the_source(room):
    room.gateway.draft = {"status": "ANSWERED", "answer": "Ba câu hỏi:", "citations": [], "follow_ups": [], "verdict": None,
                          "quiz": [{"question": "Công thức định luật Hooke là gì?", "page_no": 3, "quote": ANSWER_QUOTE},
                                   {"question": "Mô đun đàn hồi của thép khoảng bao nhiêu?", "page_no": 4,
                                    "quote": "Thép xây dựng có mô đun đàn hồi khoảng 200 GPa."},
                                   {"question": "Câu bịa", "page_no": 4, "quote": "không có trong trang"}]}
    body = ask(room, mode="quiz", question="").json()
    assert body["status"] == "ANSWERED"
    assert [q["page_no"] for q in body["quiz"]] == [3, 4]                 # the invented one is dropped
    assert all(set(q) == {"id", "question", "page_no"} for q in body["quiz"])  # no quote: it would give the answer away
    room.gateway.draft = answered(verdict="PARTIAL", answer="Đúng công thức nhưng thiếu điều kiện đàn hồi.")
    graded = ask(room, mode="check", page_no=3, question="Công thức định luật Hooke là gì?", student_answer="σ = Eε").json()
    assert graded["status"] == "ANSWERED" and graded["verdict"] == "PARTIAL"
    assert ask(room, mode="check", page_no=3, question="?").status_code == 422   # nothing to grade


def test_an_illustrative_example_is_flagged_only_in_example_mode(room):
    room.gateway.draft = answered(illustrative=True)
    assert ask(room, mode="example").json()["illustrative"] is True
    assert ask(room, mode="ask").json()["illustrative"] is False


# ------------------------------------------------------------------------------------------------ lecturer switch (Q10)
def test_the_lecturer_switch_needs_a_confirmation_and_is_audited(room):
    current = capability(room, room.teacher)
    assert current["manage"] is True and current["settings"]["enabled"] is True   # a sample file is on until set
    assert current["can_enable"] is True                                   # what the switch asks before offering to turn on
    direct = call(room.client, "PUT", f"/materials/{room.material_id}/study-assistant", room.teacher,
                  json={"revision": 0, "enabled": True, "modes": ["ask"]})
    assert direct.status_code == 409 and direct.json()["code"] == "CONFIRMATION_REQUIRED"
    preview = call(room.client, "POST", "/action-previews", room.teacher, json={
        "action": "study-assistant-settings", "target_id": room.material_id, "payload": {"revision": 0, "enabled": True, "modes": ["ask"]}})
    assert "được gửi tới" in preview.json()["study_assistant"]["disclosure"]
    saved = settings(room, modes=["ask", "explain"])
    assert saved.status_code == 200, saved.text
    assert saved.json()["enabled"] is True and saved.json()["modes"] == ["ask", "explain"]
    state = room.client.portal.call(room.service.repository.transaction().__aenter__)
    assert any(a["action"] == "study-assistant-settings" and a["target_id"] == room.material_id for a in state["audit"].values())
    assert capability(room)["modes"] == ["ask", "explain"]
    refused = ask(room, mode="quiz")
    assert refused.status_code == 403 and refused.json()["code"] == "STUDY_MODE_OFF"
    by_student = call(room.client, "POST", "/action-previews", room.student, json={
        "action": "study-assistant-settings", "target_id": room.material_id, "payload": {"revision": 1, "enabled": False, "modes": ["ask"]}})
    assert by_student.status_code in {403, 404}
    assert "settings" not in capability(room)                              # a student never sees the lecturer's controls


def test_switching_off_stops_students_at_once(room):
    assert settings(room).status_code == 200
    assert ask(room).status_code == 200
    assert settings(room, enabled=False).status_code == 200
    off = ask(room)
    assert off.status_code == 403 and off.json()["code"] == "STUDY_ASSISTANT_OFF"
    assert capability(room)["available"] is False


def test_a_lecturer_file_needs_the_school_permission_and_the_lecturer_switch(room):
    room.service.ai_source_hashes = frozenset()                          # an ordinary lecturer upload, not a test fixture
    assert capability(room)["available"] is False
    assert ask(room).status_code == 403
    blocked = settings(room)
    assert blocked.status_code == 409 and blocked.json()["code"] == "STUDY_ASSISTANT_NOT_PERMITTED"
    room.service.study_real_materials = True
    assert capability(room)["available"] is False                        # the school allows it, the lecturer has not switched it on
    assert settings(room).status_code == 200
    assert capability(room)["available"] is True
    assert ask(room).json()["status"] == "ANSWERED"


# ------------------------------------------------------------------------------------------------ lecturer statistics
def test_page_statistics_show_a_page_only_when_enough_students_asked(room, monkeypatch):
    ask(room)
    ask(room, headers=room.headers["STUDENT_2"])
    ask(room, headers=room.teacher)                                      # a lecturer's own questions are not counted
    insights = call(room.client, "GET", f"/versions/{room.version_id}/study-insights", room.teacher).json()
    assert insights["pages"] == [] and insights["asks_on_hidden_pages"] == 2
    monkeypatch.setattr(study, "MIN_LEARNERS", 2)
    insights = call(room.client, "GET", f"/versions/{room.version_id}/study-insights", room.teacher).json()
    assert insights["pages"] == [{"page_no": 3, "asks": 2, "unanswered": 0, "learners": 2, "reported": 0}]
    assert call(room.client, "GET", f"/versions/{room.version_id}/study-insights", room.student).status_code == 403
    state = room.client.portal.call(room.service.repository.transaction().__aenter__)
    stored = json.dumps(state["study_insights"], ensure_ascii=False) + json.dumps(state["study_usage"], ensure_ascii=False)
    assert "σ = E·ε" not in stored and room.accounts["STUDENT"]["subject_id"] not in json.dumps(state["study_insights"])


# ------------------------------------------------------------------------------------------------ scanned pages
def test_a_scanned_page_uses_the_reviewed_text(room):
    snapshot = {"version_id": "v", "storage_key": "k", "sha256": "s", "byte_size": 1, "page_count": 2, "ocr_key": "r",
                "ocr": {2: "Bản chữ đã duyệt: mô men uốn M."}, "notes": {}}

    async def verify(*args):
        return None

    async def extract_pages(storage_key, page_count):
        return ["Trang có chữ.", ""]

    room.service.blobs.verify, room.service.blobs.extract_pages = verify, extract_pages
    index = asyncio.run(room.service.study_index(snapshot))
    assert index.pages[2] == "Bản chữ đã duyệt: mô men uốn M." and index.sources == {1: "PDF", 2: "OCR"}


def test_grading_goes_with_the_self_check_mode(room):
    assert settings(room, modes=["ask", "quiz"]).status_code == 200
    room.gateway.draft = answered(verdict="CORRECT")
    graded = ask(room, mode="check", page_no=3, question="Công thức định luật Hooke?", student_answer="σ = E·ε")
    assert graded.status_code == 200 and graded.json()["verdict"] == "CORRECT"
    assert settings(room, modes=["ask"]).status_code == 200
    assert ask(room, mode="check", page_no=3, question="?", student_answer="x").json()["code"] == "STUDY_MODE_OFF"


def test_a_provider_failure_is_reported_as_busy_not_as_a_crash(room):
    class GatewayCallFailed(RuntimeError):                               # what the gateway sidecar client raises
        pass

    async def failing(request):
        raise GatewayCallFailed("provider call failed: TimeoutError")

    room.gateway.generate = failing
    busy = ask(room)
    assert busy.status_code == 503 and busy.json()["code"] == "LEARNING_AI_UNAVAILABLE"
    answer = FakeGateway(answered())

    async def checker_fails(request):
        if request.route_id == "learning_study_verification":
            raise GatewayCallFailed("provider call failed: TimeoutError")
        return await answer.generate(request)

    room.gateway.generate = checker_fails
    unchecked = ask(room)                                                # an unchecked answer is never shown
    assert unchecked.status_code == 503 and "answer" not in unchecked.json()
    room.gateway.generate = answer.generate
    assert ask(room).json()["remaining_today"] == study.DAILY_LIMIT - 1    # and what failed was not counted


def test_a_lecture_whose_embedding_failed_once_is_embedded_a_minute_later(room, monkeypatch):
    calls, now = [], [1000.0]

    class Embedder:
        async def passages(self, digest, texts):
            calls.append(len(texts))
            if len(calls) == 1:
                raise ConnectionError("the embedding service is restarting")
            return [[1.0] for _ in texts]
    snapshot = {"version_id": "v", "storage_key": "k", "sha256": "s", "byte_size": 1, "page_count": 1, "ocr_key": "r", "ocr": {}, "notes": {}}

    async def verify(*args):
        return None

    async def extract_pages(storage_key, page_count):
        return ["Định luật Hooke: ứng suất tỉ lệ với biến dạng."]

    room.service.blobs.verify, room.service.blobs.extract_pages = verify, extract_pages
    room.service.study_embedder = Embedder()
    room.service.__dict__.pop("_study_indexes", None)
    monkeypatch.setattr(study.time, "monotonic", lambda: now[0])

    async def index_vectors():
        index = await room.service.study_index(snapshot)
        await asyncio.gather(*room.service.__dict__.get("_study_tasks", ()))
        return index.vectors

    async def run():
        assert await index_vectors() is None
        assert await index_vectors() is None and len(calls) == 1  # not again at once
        now[0] += study.EMBED_RETRY_S
        assert await index_vectors() and len(calls) == 2
        assert await index_vectors() and len(calls) == 2
    asyncio.run(run())
