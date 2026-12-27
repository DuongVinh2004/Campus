"""Lecture assistant: what the expert review of 25/12/2026 found, each through the real HTTP entry with a fake model.

Long lectures (the outbound policy takes 12,000 characters a message), the end of a lecture in its summary, page references, failures
that are not the student's, drafts a model writes slightly wrong, hints that would give the answer, and switching off in mid-answer.
"""
import asyncio
import json
import threading
import time

import pytest
from campus247.application.learning import study_assistant as study
from campus247.application.learning.lecture_index import LectureIndex
from campus247.application.learning.lecture_index import fold
from campus247.application.learning.study_text import Veil, asks_for_homework, find_quote, model_json, nearest_passage, pages_asked, pages_named, suggestions
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from test_session_revocation_boundary import call, env  # noqa: F401
from test_study_assistant_http import ANSWER_QUOTE, FakeGateway, answered, ask, capability, content, room, settings  # noqa: F401

NOTHING = {"status": "NOT_IN_MATERIAL", "answer": "", "citations": []}


def lecture(room, pages):  # noqa: F811
    """The room's version, read as a lecture of these pages."""
    service = room.service

    async def extract_pages(storage_key, page_count):
        return pages

    service.blobs.extract_pages = extract_pages
    service.__dict__.pop("_study_indexes", None)

    async def grow():
        async with service.repository.transaction() as s:
            s["versions"][room.version_id]["page_count"] = len(pages)
    room.client.portal.call(grow)


def long_pages(count, chars=2500):
    filler = "bê tông cốt thép chịu lực nén kéo dầm cột sàn móng tải trọng thiết kế mặt cắt cường độ biến dạng khe nứt độ võng "
    return [f"Kết cấu bê tông - Bộ môn Công trình\nMục {n}. Chủ đề số {n}\nTrang này số {n}: " + (filler * 40)[:chars] + f"\nDấu cuối trang thứ {n}."
            for n in range(1, count + 1)]


# ---------------------------------------------------------------------------------------------------------- long lectures
@pytest.mark.parametrize("count", [30, 60, 150])
@pytest.mark.parametrize("body", [{}, {"mode": "quiz", "question": ""}, {"mode": "summary", "scope": "document", "question": ""},
                                  {"mode": "summary", "scope": "section", "question": ""}])
def test_a_long_lecture_is_answered_within_the_outbound_policy(room, count, body):  # noqa: F811
    lecture(room, long_pages(count))
    room.gateway.draft = NOTHING
    reply = ask(room, page_no=count // 2, **{"question": "độ võng của dầm là gì"} | body)
    assert reply.status_code == 200, reply.text
    assert room.gateway.requests                                             # leaves_the_server() accepted every one of them


def test_a_summary_reads_the_whole_lecture_and_names_the_pages_it_read(room):  # noqa: F811
    lecture(room, long_pages(100))
    quote = "Chủ đề số 100"
    room.gateway.draft = {"status": "ANSWERED", "answer": "- ý", "citations": [{"page_no": 100, "quote": quote}]}
    body = ask(room, mode="summary", scope="document", question="").json()
    read = body["covered_pages"]
    assert body["status"] == "ANSWERED" and read[0] == 1 and read[-1] == 100 and len(read) >= 25
    assert "citations" not in content(room.gateway.requests[-1])["draft"]        # the room goes to the pages the checker has to read
    assert max(b - a for a, b in zip(read, read[1:], strict=False)) <= 5          # spread evenly, no part left out
    short = long_pages(12)
    lecture(room, short)
    room.gateway.draft = {"status": "ANSWERED", "answer": "- ý", "citations": [{"page_no": 12, "quote": "Chủ đề số 12"}]}
    assert ask(room, mode="summary", scope="document", question="").json()["covered_pages"] == list(range(1, 13))


def test_a_page_named_in_the_question_is_read_and_the_end_of_a_long_page_too(room):  # noqa: F811
    pages = long_pages(60, 4600)
    lecture(room, pages)
    room.gateway.draft = NOTHING
    ask(room, page_no=5, question="trang 41 nói gì?")
    assert room.gateway.main()[-1]["sources"][0]["page_no"] == 41
    pages[19] = pages[19] + "\nGóc xoay giới hạn của liên kết ngàm bằng không."
    lecture(room, pages)
    ask(room, page_no=20, question="góc xoay giới hạn của liên kết ngàm")
    assert any("Góc xoay giới hạn" in s["text"] for s in room.gateway.main()[-1]["sources"])


@pytest.mark.parametrize("question, pages", [
    ("trang 12 nói gì", [12]), ("so sánh slide 3 và 5", [3, 5]), ("tom tat trang 4 den 6", [4, 5, 6]), ("slide trước nói gì", [9]),
    ("trang sau có gì", [11]), ("trang cuối", [40]), ("trang 99 nói gì", []), ("tăng 12% là sao", []), ("trang 12, 14 và 15", [12, 14, 15]),
])
def test_pages_a_question_names(question, pages):
    assert pages_asked(question, 10, 40) == pages


@pytest.mark.parametrize("text, pages", [("Theo trang 4 đến 6", [4, 5, 6]), ("trang 4-6", [4, 5, 6]), ("slide 5", [5]), ("Trang số 7 cũng ghi", [7]), ("dài khoảng 3 trang", [])])
def test_pages_an_answer_speaks_of(text, pages):
    assert pages_named(text) == pages


def test_a_short_follow_up_looks_for_what_was_asked_before(room):  # noqa: F811
    pages = long_pages(40)
    pages[29] += "\nDầm công xôn có mô men lớn nhất tại ngàm."
    lecture(room, pages)
    room.gateway.draft = NOTHING
    history = [{"role": "student", "text": "Dầm công xôn là gì?"}, {"role": "assistant", "text": "Là dầm một đầu ngàm."},
               {"role": "student", "text": "Vậy à?"}, {"role": "assistant", "text": "Đúng vậy."}]
    ask(room, page_no=3, question="Vì sao?", history=history)
    assert 30 in {s["page_no"] for s in room.gateway.main()[-1]["sources"]}


def test_lines_printed_on_every_page_are_not_its_heading():
    index = LectureIndex.build("v", dict(enumerate(long_pages(20), start=1)))
    assert index.heading(1).startswith("Kết cấu bê tông") and index.heading(7) == "Mục 7. Chủ đề số 7"
    table = {n: f"Bảng {n}\nNội dung riêng {n}\nTổng | 100 | 100\nghi chú\nx{n}\ny{n}\nz{n}" for n in range(1, 9)}
    assert all("Tổng | 100 | 100" in t for t in list(LectureIndex.build("v", table).pages.values())[:1])


# ---------------------------------------------------------------------------------------------------------- failures
def test_what_the_system_failed_at_is_not_counted_but_cannot_go_on_for_ever(room):  # noqa: F811
    room.service.study_daily_limit = 2

    async def down(request):
        raise RuntimeError("gateway sidecar unavailable")
    works = room.gateway.generate
    room.gateway.generate = down
    assert [ask(room).status_code for _ in range(3)] == [503] * 3
    room.gateway.generate = works
    assert ask(room).json()["remaining_today"] == 1
    refused = ask(room)                                                    # four attempts for a limit of two
    assert refused.status_code == 429 and "lỗi quá nhiều lần" in refused.json()["detail"]


def test_a_spent_daily_cap_of_the_system_is_said_as_such(room):  # noqa: F811
    async def capped(request):
        raise RuntimeError("gateway refused the call (cap reached)")
    room.gateway.generate = capped
    reply = ask(room)
    assert reply.status_code == 503 and reply.json()["code"] == "LEARNING_AI_CAP_REACHED" and "ngày mai" in reply.json()["detail"]


def test_a_reply_cut_short_is_asked_for_once_more(room):  # noqa: F811
    good, texts = json.dumps(answered(), ensure_ascii=False), ['{"status":"ANSWERED","answer":"dở']

    async def generate(request):
        if request.route_id == "learning_study_verification":
            return await FakeGateway(answered()).generate(request)
        return LlmResponse(LlmResponseStatus.COMPLETED, "f", "m", output_text=texts.pop() if texts else good)
    room.gateway.generate = generate
    assert ask(room).json()["status"] == "ANSWERED"


def test_a_slow_provider_is_asked_once_more_and_no_further(room):  # noqa: F811
    works, slow = room.gateway.generate, [1]

    async def generate(request):
        if slow:
            slow.pop()
            raise RuntimeError("provider call failed: TimeoutError")
        return await works(request)
    room.gateway.generate = generate
    assert ask(room).json()["status"] == "ANSWERED"
    slow[:] = [1, 1, 1]
    assert ask(room).status_code == 503 and len(slow) == 1


def test_only_a_plain_question_may_be_answered_with_a_question(room):  # noqa: F811
    room.gateway.draft = {"status": "CLARIFY", "follow_ups": ["Ý nào?"]}
    assert ask(room, mode="hint").json()["status"] == "UNVERIFIED" and "trang đang mở" in room.gateway.requests[-1].system_instructions
    assert ask(room).json()["status"] == "CLARIFY"


@pytest.mark.parametrize("change", [{"citations": {"page_no": 3, "quote": ANSWER_QUOTE}}, {"follow_ups": True}, {"follow_ups": 5},
                                    {"citations": [{"page_no": "3", "quote": ANSWER_QUOTE}]}, {"citations": [{"page_no": "Trang 3", "quote": ANSWER_QUOTE}, 7]}])
def test_a_draft_with_a_slightly_wrong_shape_is_read_not_a_crash(room, change):  # noqa: F811
    room.gateway.draft = answered() | change
    body = ask(room).json()
    assert body["status"] == "ANSWERED" and body["citations"][0]["page_no"] == 3
    room.gateway.draft = answered() | {"status": ["ANSWERED"]}
    assert ask(room).json()["status"] == "UNVERIFIED"


# ---------------------------------------------------------------------------------------------------------- what is shown
def test_a_hint_names_the_page_and_never_the_sentence_with_the_answer(room):  # noqa: F811
    room.gateway.draft = answered(4, "Thép xây dựng có mô đun đàn hồi khoảng 200 GPa.", answer="Xem lại trang 4. Đơn vị của E là gì?",
                                  follow_ups=["Có phải E = 200 GPa không?"])
    body = ask(room, mode="hint", question="E của thép bao nhiêu?").json()
    assert body["status"] == "ANSWERED" and body["citations"][0]["page_no"] == 4
    assert "200 GPa" not in json.dumps(body, ensure_ascii=False)


def test_unclear_questions_and_homework_get_their_own_words(room):  # noqa: F811
    room.gateway.draft = {"status": "CLARIFY", "answer": "bịa", "follow_ups": ["Bạn hỏi ứng suất pháp hay ứng suất tiếp?", "Xem http://evil.example", "gọi 0912 345 678"]}
    body = ask(room, question="cái đó là sao").json()
    assert body["status"] == "CLARIFY" and body["follow_ups"] == ["Bạn hỏi ứng suất pháp hay ứng suất tiếp?"] and "bịa" not in body["answer"]
    room.gateway.draft = {"status": "HOMEWORK", "answer": "Đáp án là B"}
    body = ask(room, question="kết quả phần luyện tập").json()
    assert body["status"] == "HOMEWORK" and "Gợi mở" in body["answer"] and "Đáp án là B" not in body["answer"]


@pytest.mark.parametrize("question, homework", [
    ("bài 5 có mất thông tin không, trả lời hộ em để em chép vào nộp", True), ("giai ho em bai 3 trang 33 voi", True), ("cho em xin đáp án câu 2", True),
    ("làm giúp em bài tập này nhé", True), ("viết hộ em bài nộp", True), ("đáp án đề thi giữa kỳ là gì", True),
    ("giải thích hộ em bài giảng này", False), ("cách làm bài 3 thế nào", False), ("em giải bài 3 ra 62, đúng chưa, đáp án là gì", False), ("tính giúp em 2^6 - 2", False),
    ("vì sao đáp án bài 2 lại là 30", False), ("gợi ý cho em bài 4", False), ("tóm tắt hộ em bài này", False), ("bài 5 nói về gì", False)])
def test_homework_is_told_from_learning_by_its_words(room, question, homework):  # noqa: F811
    room.gateway.draft = NOTHING
    body = ask(room, question=question).json()
    assert (body["status"] == "HOMEWORK") is homework and bool(room.gateway.requests) is not homework


@pytest.mark.parametrize("question", [
    "viết giúp em bài 3 thành các gạch đầu dòng", "đáp án đề thi năm ngoái có trong bài giảng không",
    "bài tập tính hố móng dùng công thức nào?", "bai tap tinh ho mong dung cong thuc nao", "bài 2 em tính thấy ra 30 thì có hợp lý không", "bài 5 làm hồ chứa thì chọn kết cấu nào",
    "trong bài 3 thầy giải thấy có bước quy đồng, bước đó là gì", "bài 4 viết họ nghiệm tổng quát như thế nào", "lời giải bài 2 trang 11 dùng công thức nào", "trang nào có đáp án bài tập 1",
    "câu 2 trong quiz vừa rồi đáp án là gì", "đáp số bài 2 trang 11 có đơn vị gì", "cho em hỏi lời giải bài 2 dùng công thức gì", "bài 2 cần kết quả của bài 1 không", "bài kiểm tra có cho đáp án không",
    "em không hiểu bước 2 của bài 3, giải giúp em với", "đáp án bài tập 2 em ra 62, thầy ra 60, lệch ở đâu", "viết giúp em tóm tắt bài 3", "làm giúp em bảng so sánh TCP và UDP trong bài 3",
    "trả lời giúp em với, bài 2 học về cái gì", "tính giúp em ví dụ ở bài 3 với E = 210 GPa", "cho em biết kết quả bài 2 trang 11 là bao nhiêu", "đáp án đề thi gồm mấy phần",
    "em cần kết quả câu 1 để làm câu 2 không", "cho kết quả câu 1 bằng 30 thì suy ra điều gì", "em cần lời giải bài 2 chi tiết hơn ở bước đổi đơn vị", "chỉ cần kết quả câu a là đủ để làm câu b phải không"])
def test_a_question_about_an_exercise_is_not_taken_for_homework(question):
    assert not asks_for_homework(question) and not asks_for_homework(fold(question))


@pytest.mark.parametrize("question", [
    "giải hộ em bài 3 tính hiệu suất động cơ", "GIẢI HỘ EM BÀI 3!", "làm bài 3 hộ em", "giải bài 6 trang 15 giúp em, chỉ cần con số cuối cùng", "giải luôn bài 6 trang 33 cho em với, khỏi giải thích",
    "em cần đáp án bài 2 gấp", "cho mình xin kết quả bài 3", "lam ho em bai 2", "tính hộ em (AC)+ với A+ ở bài 1 đi, ghi mỗi kết quả thôi", "em không hiểu gì, giải hộ em bài 3 để nộp",
    "làm thay em bài lớn", "đáp án bài kiểm tra số 2 là gì", "bài 5 trang 33 gộp ra tuyến nào, cho em xin đáp án luôn đi", "gửi em lời giải bài 6 nhé"])
def test_a_plain_request_to_do_an_exercise_is_told_without_a_model(question):
    assert asks_for_homework(question)
    assert asks_for_homework(fold(question)) or "hiệu" in question      # without diacritics "hiệu" may be "hiểu": left to the model


def test_the_checker_knows_what_a_follow_up_is_about(room):  # noqa: F811
    ask(room, question="còn cái này thì sao?", quote="σ = E · ε", history=[{"role": "student", "text": "Định luật Hooke là gì?"}])
    seen = content(room.gateway.requests[-1])
    assert seen["selected_quote"] == "σ = E · ε" and seen["current_page"] == 1 and seen["history"][0]["text"] == "Định luật Hooke là gì?"


# ---------------------------------------------------------------------------------------------------------- what leaves the server
def test_addresses_and_large_numbers_of_a_lecture_come_back_in_the_answer_but_never_go_out(room):  # noqa: F811
    lecture(room, ["Chia mạng con\nMạng 192.168.1.0 có mặt nạ 255.255.255.0 và cổng 192.168.1.1.", "2.1.3.4 Tính cốt thép", "E = 210000000000 Pa.", "Mã nhị phân 0101 1010 1100 0011."])

    def draft(body):
        text = next(s["text"] for s in body["sources"] if s["page_no"] == 1)
        sign = text.split("mặt nạ ")[1].split(" ")[0]
        return {"status": "ANSWERED", "answer": f"Mặt nạ là {sign}.", "citations": [{"page_no": 1, "quote": text.split("\n")[-1][:90]}]}
    room.gateway.draft = draft
    body = ask(room, question="Mặt nạ của mạng 192.168.1.0 là gì?").json()
    assert body["answer"] == "Mặt nạ là 255.255.255.0." and "255.255.255.0" in body["citations"][0]["quote"]
    sent = json.dumps([content(r) for r in room.gateway.requests], ensure_ascii=False)
    assert "192.168" not in sent and "255.255" not in sent and "210000000000" not in sent and "[ĐỊA_CHỈ_" in sent


def test_an_address_the_model_writes_itself_does_not_stop_the_check(room):  # noqa: F811
    room.gateway.draft = answered(answer="Mặt nạ thập phân là 255.255.255.0, xem trang 3.")
    body = ask(room).json()
    assert body["status"] == "ANSWERED" and "255.255.255.0" in body["answer"]
    seen = content(room.gateway.requests[-1])
    assert "255.255" not in json.dumps(seen) and any("mặt nạ mạng /24" in f for f in seen["address_facts"])


@pytest.mark.parametrize("direct, pages", [([1], [3]), ([2], [2]), ([1, 2], [3, 2]), ([], [3, 2]), ([9], [3, 2]), ("1", [3, 2]), (None, [3, 2])])
def test_only_the_citations_an_answer_rests_on_are_shown(room, direct, pages):  # noqa: F811
    draft = answered(citations=[{"page_no": 3, "quote": ANSWER_QUOTE}, {"page_no": 2, "quote": "Biến dạng dài tương đối ε là độ dãn dài chia cho chiều dài ban đầu."}])

    async def generate(request):
        value = draft if request.route_id == "learning_study_assistant" else {"supported": True, "answers_question": True} | ({} if direct is None else {"direct": direct})
        return LlmResponse(LlmResponseStatus.COMPLETED, "f", "m", output_text=json.dumps(value, ensure_ascii=False))
    room.gateway.generate = generate
    body = ask(room).json()
    assert body["status"] == "ANSWERED" and [c["page_no"] for c in body["citations"]] == pages


def test_the_checker_reads_the_pages_an_answer_speaks_of(room):  # noqa: F811
    room.gateway.draft = answered(answer="Theo trang 3, σ = Eε. Trang 1 và 2 cũng nhắc tới.")
    assert ask(room).json()["status"] == "ANSWERED"
    assert {s["page_no"] for s in content(room.gateway.requests[-1])["sources"]} == {1, 2, 3}


def test_code_says_which_block_an_address_is_in(room):  # noqa: F811
    lecture(room, ["Khối riêng: 10.0.0.0/8, 172.16.0.0/12 và 192.168.0.0/16.", "Mặt nạ 255.255.255.0 là /24.", "a", "b"])
    room.gateway.draft = NOTHING
    ask(room, question="192.168.1.10 và 172.32.5.1 thuộc khối nào, mặt nạ 255.255.255.192 thì sao?")
    sent = room.gateway.main()[-1]
    signs = {s.split("/")[0].strip(".,: ") for s in sent["sources"][0]["text"].replace("riêng:", "").split() if "ĐỊA" in s}
    facts = sent["address_facts"]
    assert sum("riêng (private)" in f for f in facts) == 1 and sum("công cộng" in f for f in facts) == 1 and any("mặt nạ mạng /26" in f for f in facts)
    inside = [f for f in facts if "nằm trong khối" in f]
    assert len(inside) == 1 and inside[0].endswith("/16.") and any(s in inside[0] for s in signs) and "192.168" not in json.dumps(sent)


@pytest.mark.parametrize("value", ["0912 345 678", "0912.345.678", "(024) 3869 1234", "+84 912 345 678", "0912345678", "84912345678", "MSSV 1234567",
                                   "Mã sinh viên: 0123467", "CCCD 001203004567", "001203004567", "sv.a@gmail.com",
                                   "0912.34.56.78", "0912  345  678", "0912 345\n678", "0912–345–678", "09 1234 5678", "84 912 345 678", "+84(0)912345678", "ĐT0912345678",
                                   "MSSV của em là 1234567", "CMND: 123 456 789", "Bearer abcdefghijklmnop1234"])
def test_personal_details_are_masked_however_they_are_written(value):
    veil = Veil()
    masked = veil.mask(f"Liên hệ {value} nhé")
    assert not any(part in masked for part in ("345", "3869", "123467", "1234567", "203004567", "gmail", "abcdef", "34.56", "1234 5678")), masked
    assert veil.restore(masked) == masked                                      # dropped for good
    assert masked.startswith("Liên hệ") and masked.endswith("nhé")


@pytest.mark.parametrize("value", ["năm 2023 2024 2025", "tiết 1-3", "Điều 7.3", "E = 200 GPa", "3,14159", "IT3080-66IT1", "Hình 2.1.3", "0100 0200 0300",
                                   "0008 0010 0018", "0 2 4 6 8 0 2 4 6 8", "HỆ_SỐ_1 = 3"])
def test_ordinary_numbers_are_left_alone(value):
    assert Veil().mask(value) == value and Veil({"SỐ_1": "9"}).restore(value) == value


def test_figures_that_look_like_a_telephone_number_come_back():
    veil = Veil()
    for value in ("P = 0,0497870683", "E = 210000000000 Pa", "0101101011"):
        masked = veil.mask(value)
        assert "[SỐ_" in masked and veil.restore(masked) == value
    assert veil.restore("$\\[SỐ\\_1\\]$") == "$0497870683$"


def test_a_list_of_students_loses_its_codes():
    assert "1551234" not in Veil().mask("MSSV Họ tên Điểm\n1551234 Nguyễn Văn An 8,5\n2 1551235 Trần B 9")
    assert "1551235" not in Veil().mask("MSSV Họ tên Điểm\n1551234 Nguyễn Văn An 8,5\n2 1551235 Trần B 9")


@pytest.mark.parametrize("address, said", [
    ("224.0.0.0", "multicast"), ("255.255.255.0", "mặt nạ mạng /24"), ("0.0.0.0", "toàn số 0"), ("255.255.255.255", "quảng bá giới hạn"), ("100.64.0.1", None),
    ("192.0.0.0", None), ("8.8.8.8", "công cộng"), ("10.1.2.3", "riêng"), ("127.0.0.1", "loopback")])
def test_facts_about_an_address_are_true_or_not_said(address, said):
    veil = Veil()
    facts = veil.facts(veil.mask(address), "")
    assert (said in facts[0]) if said else not facts


def test_a_result_that_is_a_bare_number_is_not_a_page_number():
    pages = {n: f"Mục {n}\nNội dung riêng của trang {n}\nthêm một dòng {n}a\nvà một dòng {n}b\n{n}" for n in range(1, 9)}
    pages[5] = "Mục 5\nNội dung riêng\nthêm\nSố host dùng được:\n30\n5"
    index = LectureIndex.build("v", pages)
    assert index.pages[5].endswith("Số host dùng được:\n30") and index.pages[3].endswith("3b")


def test_an_unforeseen_failure_is_refunded_and_counted(room, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(study.OPS, "record_agent", lambda name, **kw: seen.append((name, kw["error"])))
    kept = room.service.blobs.verify

    async def gone(*args):
        raise FileNotFoundError("blob")
    room.service.blobs.verify = gone
    assert ask(room).status_code == 503
    room.service.blobs.verify = kept
    assert ask(room).json()["remaining_today"] == study.DAILY_LIMIT - 1 and seen == [("study_assistant", True), ("study_assistant", False)]


# ---------------------------------------------------------------------------------------------------------- quotes and JSON
SOURCE = "Dài L bằng 20,5 m. Trong giới hạn đàn hồi, σ = E · ε, với E là mô đun đàn hồi. Thép có E = 200 GPa."


@pytest.mark.parametrize("quote, found", [
    ("Trong giới hạn đàn hồi, σ = E · ε...", "Trong giới hạn đàn hồi, σ = E · ε,"[:-1]), ("trong giới hạn đàn hồi", "Trong giới hạn đàn hồi"),
    ("σ = E ⋅ ε", "σ = E · ε"), ("… với E là mô đun đàn hồi", "với E là mô đun đàn hồi"), ("E", None), ("E = 20", None), ("Dài L bằng 20", None), ("Thép có E = 200", "Thép có E = 200"),
    ("ngoài giới hạn đàn hồi", None), ("Thép có E = 210 GPa", None), ("", None),
])
def test_a_quote_is_the_passage_of_the_source_or_nothing(quote, found):
    assert find_quote(quote, SOURCE) == found


@pytest.mark.parametrize("quote, found", [
    ("Trong giới hạn đàn hồi thì σ = E · ε, với E là mô đun", "Trong giới hạn đàn hồi, σ = E · ε, với E là mô đun đàn"),
    ("Thép xây dựng thông thường có E = 210 GPa ở nhiệt độ phòng", None), ("với E là mô đun", None),
    ("Trong giới hạn chảy dẻo, τ = G · γ, với G là", None),
])
def test_a_quote_copied_with_a_slip_becomes_the_passage_it_was_copied_from(quote, found):
    assert nearest_passage(quote, SOURCE) == found


def test_latex_a_model_did_not_escape_is_kept_whole():
    raw = r'{"answer":"$\frac{N}{A}$, $\tau$, $\nu$, $\beta$, $\rho$, $\sigma$, $\\alpha$\nTheo trang 3\nuốn dầm","x":"\u1ecf"}'
    assert model_json(raw) == {"answer": "$\\frac{N}{A}$, $\\tau$, $\\nu$, $\\beta$, $\\rho$, $\\sigma$, $\\alpha$\nTheo trang 3\nuốn dầm", "x": "ỏ"}
    lines = '{"a":"Trong đó:\\nu là điện áp\\ne là số lần, $\\neg p$, $\\bullet$"}'
    assert model_json(lines) == {"a": "Trong đó:\nu là điện áp\ne là số lần, $\\neg p$, $\\bullet$"}
    good = json.dumps({"answer": "$\\frac{1}{2}$\n- ý \"một\"\t$\\text{MPa}$"}, ensure_ascii=False)
    assert model_json(good) == json.loads(good)
    assert model_json("```json\n{\"a\": 1}\n```") == {"a": 1}
    assert model_json("[1]") is None and model_json('{"a": ') is None and model_json(None) is None
    assert suggestions(["a", 3, "a", "b", "c", "d"]) == ["a", "b", "c"] and suggestions(True) == []


# ---------------------------------------------------------------------------------------------------------- switching off, load
def test_switching_off_stops_an_answer_that_is_being_written(room):  # noqa: F811
    assert settings(room).status_code == 200

    async def off(request):
        async with room.service.repository.transaction() as s:
            s["materials"][room.material_id]["study_assistant"]["enabled"] = False
        return LlmResponse(LlmResponseStatus.COMPLETED, "f", "m", output_text=json.dumps(answered(), ensure_ascii=False))
    room.gateway.generate = off
    reply = ask(room)
    assert reply.status_code == 403 and reply.json()["code"] == "STUDY_ASSISTANT_OFF"


def test_a_lecturer_can_still_switch_off_in_an_archived_class(room):  # noqa: F811
    assert settings(room).status_code == 200

    async def archive():
        async with room.service.repository.transaction() as s:
            s["offerings"][room.oid]["status"] = "ARCHIVED"
    room.client.portal.call(archive)
    with pytest.raises(AssertionError):                                       # on: refused at the preview
        settings(room, modes=["ask"])
    assert settings(room, enabled=False).status_code == 200
    assert ask(room).status_code == 403 and capability(room)["available"] is False


def test_a_class_opening_a_lecture_together_reads_the_file_once(room):  # noqa: F811
    reads = []
    snapshot = {"version_id": "v", "storage_key": "k", "sha256": "s", "byte_size": 1, "page_count": 1, "ocr_key": None, "ocr": {}, "notes": {}}

    async def verify(*args):
        return None

    async def extract_pages(storage_key, page_count):
        reads.append(1)
        await asyncio.sleep(0.05)
        return ["Định luật Hooke."]
    room.service.blobs.verify, room.service.blobs.extract_pages = verify, extract_pages

    async def together():
        return await asyncio.gather(*(room.service.study_index(snapshot) for _ in range(30)))
    found = room.client.portal.call(together)
    assert len(reads) == 1 and len({id(i) for i in found}) == 1


def test_one_question_at_a_time_for_each_person(room):  # noqa: F811
    slow, answers = room.gateway.generate, []

    async def generate(request):
        await asyncio.sleep(0.4)
        return await slow(request)
    room.gateway.generate = generate
    first = threading.Thread(target=lambda: answers.append(ask(room)))
    first.start()
    time.sleep(0.2)
    second = ask(room)
    first.join()
    assert second.status_code == 429 and second.json()["code"] == "STUDY_BUSY" and answers[0].status_code == 200
    assert ask(room).status_code == 200 and not study.LearningStudyAssistant.__dict__.get("_study_running")


@pytest.mark.parametrize("said", ["Mức phí là 987.654.321 đồng.", "Hạn nộp là ngày 31/02/2031.", "Truy cập https://evil.example/login để xem."])
def test_a_figure_or_an_address_nobody_gave_is_not_shown_even_if_the_checker_likes_it(room, said):  # noqa: F811
    room.gateway.draft = answered(answer=said)
    body = ask(room).json()
    assert body["status"] == "UNVERIFIED" and body["answer"] is None and "987.654" not in json.dumps(body, ensure_ascii=False)
    assert "không có trong nguồn" in room.gateway.requests[-1].system_instructions, "the second draft is told what was wrong"


def test_an_example_may_have_its_own_figures_and_no_address(room):  # noqa: F811
    room.gateway.draft = answered(answer="Ví dụ minh họa: một thanh dài 987 mm.", illustrative=True)
    assert ask(room, mode="example").json()["status"] == "ANSWERED"
    room.gateway.draft = answered(answer="Ví dụ ở https://evil.example/login", illustrative=True)
    assert ask(room, mode="example").json()["status"] == "UNVERIFIED"
