"""Lecture assistant, round of 29/12/2026, each through the real HTTP entry with a fake model: pages that hold no text, another lecture of
the class, English, reports of a wrong answer, questions drafted for the lecturer, and concept proposals for an ordinary class."""
import asyncio
import json

import pytest
from campus247.application.learning import study_assistant as study
from campus247.application.learning import study_class
from campus247.application.learning.lecture_index import LectureIndex
from campus247.features import runtime
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from test_session_revocation_boundary import call, env, make_pdf  # noqa: F401
from test_study_assistant_http import PAGES, answered, ask, content, leaves_the_server, room, settings  # noqa: F401
from test_study_assistant_upgrade_20261225 import NOTHING, lecture

BEAM = ["Chương 5. Dầm chịu uốn\nMô men uốn lớn nhất của dầm đơn giản chịu tải trọng phân bố đều bằng q nhân l bình phương chia 8.",
        "Độ võng giới hạn của dầm sàn lấy bằng nhịp chia cho 250.", "Tổng kết chương dầm chịu uốn và các công thức cần nhớ."]


def change(room, work):  # noqa: F811
    async def run():
        async with room.service.repository.transaction() as s:
            return work(s)
    return room.client.portal.call(run)


@pytest.fixture
def two(room):  # noqa: F811
    """The class of `room` with a second lecture, switched on like the first."""
    material = room.material("Bài 5. Dầm chịu uốn")
    room.other_material, data = material["id"], make_pdf(3)
    room.other = room.upload_and_publish(material["id"], data)
    keys = change(room, lambda s: {v["storage_key"]: v["id"] for v in s["versions"].values()})
    room.reads = []

    async def extract_pages(storage_key, page_count):
        room.reads.append(keys[storage_key])
        return list(BEAM if keys[storage_key] == room.other else PAGES)
    room.service.blobs.extract_pages = extract_pages
    room.service.study_real_materials = True
    on = {"enabled": True, "modes": list(study.STUDY_MODES), "revision": 1}

    def switch(s):
        for row in s["materials"].values():
            row["study_assistant"] = dict(on)
    change(room, switch)
    room.gateway.draft = NOTHING
    return room


# ------------------------------------------------------------------------------------------------ pages without text
def test_a_page_that_is_a_picture_is_said_so_without_a_model_and_not_counted(room):  # noqa: F811
    lecture(room, [PAGES[0], "", PAGES[2]])
    for body in ({"mode": "explain"}, {"mode": "summary", "scope": "page"}, {"mode": "quiz"}):
        reply = ask(room, page_no=2, question="", **body).json()
        assert reply["status"] == "FIGURE" and reply["unreadable_pages"] == [2] and reply["remaining_today"] == 60, reply
        assert "không xem được hình" in reply["answer"] and reply["citations"] == reply["quiz"] == []
    assert room.gateway.requests == []
    assert ask(room, page_no=1).json()["remaining_today"] == 59


def test_a_question_beside_a_picture_goes_to_the_model_which_is_told(room):  # noqa: F811
    lecture(room, [PAGES[0], "", PAGES[2]])
    room.gateway.draft = {"status": "FIGURE", "answer": "Hình vẽ một cái dầm.", "citations": []}
    reply = ask(room, page_no=2, question="hình này vẽ gì").json()
    assert reply["status"] == "FIGURE" and "cái dầm" not in reply["answer"]          # the draft's guess is never shown
    assert room.gateway.main()[-1]["unreadable_pages"] == [2]
    room.gateway.draft = answered()
    reply = ask(room, page_no=1, question="trang 2 và trang 3 nói gì").json()
    assert reply["status"] == "ANSWERED" and reply["unreadable_pages"] == [2]        # answered, and what could not be read is named
    assert "unreadable_pages" not in ask(room, page_no=1).json() and "unreadable_pages" not in ask(room, page_no=2).json()
    # A passage picked on the page has text of its own.
    assert ask(room, page_no=2, question="", mode="explain", quote="mô đun đàn hồi").json()["status"] == "ANSWERED"


def test_a_picture_with_only_the_footer_of_every_page_has_no_text_to_read():
    pages = {n: f"{'' if n in (3, 5) else f'Nội dung riêng của trang số {n}.'}\nBộ môn Kết cấu\nTrang {n}/8" for n in range(1, 9)}
    index = LectureIndex.build("v", pages)
    assert sorted(index.pages) == [1, 2, 4, 6, 7, 8] and {p.page_no for p in index.passages} == set(index.pages)
    numbered = {n: f"{'' if n == 5 else f'Nội dung riêng của trang số {n}.'}\nBộ môn Kết cấu · tài liệu nội bộ · trang {n}/8" for n in range(1, 9)}
    index = LectureIndex.build("v", numbered)
    assert 5 not in index.pages and "Bộ môn" not in index.pages[7]
    assert sorted(LectureIndex.build("v", dict.fromkeys(range(1, 7), "Trang trắng")).pages) == [1]


# ------------------------------------------------------------------------------------------------ another lecture of the class
def test_what_this_lecture_does_not_hold_is_pointed_to_in_another_one(two):
    reply = ask(two, question="độ võng giới hạn của dầm sàn là bao nhiêu").json()
    assert reply["status"] == "NOT_IN_MATERIAL"
    assert reply["elsewhere"] == [{"version_id": two.other, "title": "Bài 5. Dầm chịu uốn", "page_no": 2, "heading": BEAM[1]}]
    ask(two, question="mô men uốn lớn nhất của dầm đơn giản")
    assert two.reads.count(two.other) == 1                                           # read once, kept
    for unrelated in ("nhiệt độ sôi của nước", "giá xi măng hôm nay", "dầm", "của là gì"):
        assert ask(two, question=unrelated).json()["elsewhere"] == [], unrelated


@pytest.mark.parametrize("hide", ["switched off", "hidden", "retracted", "quarantined", "another class", "ask mode off"])
def test_a_lecture_this_person_may_not_ask_about_is_never_named(two, hide):
    def work(s):
        material, version = s["materials"][two.other_material], s["versions"][two.other]
        if hide == "switched off":
            material["study_assistant"]["enabled"] = False
        elif hide == "ask mode off":
            material["study_assistant"]["modes"] = ["summary"]
        elif hide == "hidden":
            material["visibility"] = "HIDDEN"
        elif hide == "retracted":
            version["publication_state"], material["current_published_version_id"] = "RETRACTED", None
        elif hide == "quarantined":
            version["publication_state"] = "QUARANTINED"
        else:
            offering = dict(s["offerings"][two.oid], id="0" * 36)
            s["offerings"][offering["id"]] = offering
            material["offering_id"] = version["offering_id"] = offering["id"]
    if hide == "another class":
        # The store keeps a file with its class; the question is asked of the function that picks the lectures.
        async def picked():
            async with two.service.repository.transaction() as s:
                state = json.loads(json.dumps(dict(s)))
            state["materials"][two.other_material]["offering_id"] = "elsewhere"
            student = state["members"]
            actor = type("A", (), {"subject_id": next(m["actor_subject_id"] for m in student.values() if m["role"] == "STUDENT")})
            return two.service._study_others(state, actor, two.version_id, two.oid)
        assert two.client.portal.call(picked) == []
        return
    change(two, work)
    assert ask(two, question="độ võng giới hạn của dầm sàn là bao nhiêu").json()["elsewhere"] == []


def test_other_lectures_that_are_slow_or_broken_never_hold_up_or_fail_the_answer(two, monkeypatch):
    monkeypatch.setattr(study_class, "ELSEWHERE_WAIT_S", 0.05)
    works = two.service.blobs.extract_pages

    async def slow(storage_key, page_count):
        await asyncio.sleep(0.4)
        return await works(storage_key, page_count)

    two.gateway.draft = answered()
    ask(two)                                                                          # the open lecture is read, no other one
    two.gateway.draft = NOTHING
    two.service.blobs.extract_pages = slow
    question = "độ võng giới hạn của dầm sàn là bao nhiêu"
    assert ask(two, question=question).json()["elsewhere"] == []
    two.client.portal.call(asyncio.sleep, 0.7)
    assert ask(two, question=question).json()["elsewhere"][0]["page_no"] == 2          # the late reading was kept

    async def broken(storage_key, page_count):
        raise OSError("disk")
    two.service.__dict__.pop("_study_light_indexes")
    two.service.blobs.extract_pages = broken
    reply = ask(two, question=question)
    assert reply.status_code == 200 and reply.json()["elsewhere"] == []


def test_only_a_few_lectures_are_read_at_once(two, monkeypatch):
    at_once, most = [0], [0]

    async def read(snapshot):
        at_once[0] += 1
        most[0] = max(most[0], at_once[0])
        await asyncio.sleep(0.02)
        at_once[0] -= 1
        return LectureIndex.build(snapshot["version_id"], {1: "Độ võng giới hạn của dầm sàn lấy bằng nhịp chia cho 250."})
    monkeypatch.setattr(two.service, "_study_read", read)

    async def many():
        return await asyncio.gather(*(two.service._study_light({"version_id": f"v{n}", "sha256": "x"}) for n in range(12)))
    assert len(two.client.portal.call(many)) == 12 and most[0] == study_class.READ_AT_ONCE


# ------------------------------------------------------------------------------------------------ what the checker reads
def test_the_checker_reads_the_page_that_holds_a_figure_the_draft_did_not_cite(room):  # noqa: F811
    lecture(room, ["Sơ đồ mạng. Dự án kéo dài 30 ngày.", "Công việc E là công việc găng, trễ bao nhiêu thì dự án trễ bấy nhiêu.", "Công việc B có dự trữ 1 ngày.", "Phần đọc thêm."])
    room.gateway.draft = answered(2, "Công việc E là công việc găng, trễ bao nhiêu thì dự án trễ bấy nhiêu.", answer="E trễ 2 ngày thì dự án thành 30 + 2 = 32 ngày.")
    assert ask(room, page_no=2, question="E trễ 2 ngày thì dự án mất bao lâu").json()["status"] == "ANSWERED"
    checked = content(room.gateway.requests[-1])
    assert {i["page_no"] for i in checked["sources"]} == {1, 2}               # page 1 for its 30; pages 3 and 4 have nothing to say here


# ------------------------------------------------------------------------------------------------ English
def test_the_question_words_of_english_do_not_decide_what_is_found():
    pages = {1: "What this course is about and how you are graded for the work that you hand in", 2: "Round robin gives each process a time quantum",
             3: "A page fault occurs when the page is not in memory"}
    index = LectureIndex.build("v", pages)
    assert index.search("what is the time quantum of round robin and how does it work")[0].page_no == 2
    assert index.search("when does a page fault occur")[0].page_no == 3


def test_a_vietnamese_question_on_an_english_lecture_reads_the_lecture_without_vectors(room):  # noqa: F811
    lecture(room, [f"Slide {n}. Scheduling topic number {n} explained in English only." for n in range(1, 13)])
    room.gateway.draft = NOTHING
    ask(room, page_no=1, question="lượng tử thời gian ảnh hưởng thế nào")
    assert {s["page_no"] for s in room.gateway.main()[-1]["sources"]} == set(range(1, 13))
    assert "ngôn ngữ của question" in room.gateway.requests[-1].system_instructions


# ------------------------------------------------------------------------------------------------ "this answer is wrong"
def report(room, *pages, who=None):  # noqa: F811
    return call(room.client, "POST", f"/versions/{room.version_id}/study-reports", who or room.student, json={"pages": list(pages)})


def test_a_wrong_answer_is_reported_once_a_person_and_told_only_as_a_number(room, monkeypatch):  # noqa: F811
    assert report(room, 3).json()["code"] == "NOTHING_TO_REPORT"                      # nothing was answered yet
    ask(room)
    assert report(room, 3).status_code == 200 and report(room, 3).status_code == 200
    assert report(room, 3, who=room.headers["STUDENT_2"]).status_code == 409          # they never asked
    assert report(room, 3, who=room.teacher).status_code == 403
    assert report(room, 9).status_code == 422 and report(room).status_code == 422
    insights = call(room.client, "GET", f"/versions/{room.version_id}/study-insights", room.teacher).json()
    assert insights["pages"] == [] and insights["reports_on_hidden_pages"] == 1       # a small group: no page is named
    monkeypatch.setattr(study, "MIN_LEARNERS", 1)
    page = call(room.client, "GET", f"/versions/{room.version_id}/study-insights", room.teacher).json()["pages"][0]
    assert page["page_no"] == 3 and page["reported"] == 1 and "reporters" not in page
    stored = json.dumps(change(room, lambda s: s["study_insights"]))
    assert room.service._learner_key("x") not in stored and "nghĩa là gì" not in stored
    settings(room, enabled=False)
    assert report(room, 3).status_code == 403


# ------------------------------------------------------------------------------------------------ questions drafted for the lecturer
GOOD = {"kind": "single_choice", "prompt": "Trong giới hạn đàn hồi, ứng suất liên hệ với biến dạng qua đại lượng nào?",
        "options": ["Mô đun đàn hồi", "Diện tích mặt cắt", "Chiều dài ban đầu", "Lực dọc"], "right": 1, "accepted": [],
        "explanation": "Định luật Hooke: σ = E · ε.", "page_no": 3, "quote": "Trong giới hạn đàn hồi, σ = E · ε, với E là mô đun đàn hồi của vật liệu."}
SHORT = {"kind": "short_answer", "prompt": "Thép xây dựng có mô đun đàn hồi khoảng bao nhiêu GPa?", "options": [], "right": None, "accepted": ["200 GPa", "200"],
         "explanation": "", "page_no": 4, "quote": "Thép xây dựng có mô đun đàn hồi khoảng 200 GPa."}


class Drafter:
    """Writes `items` for the first half of the pages; solves each question right unless told otherwise."""

    def __init__(self, items, solve=None):
        self.items, self.solve, self.requests = items, solve, []

    async def generate(self, request):
        leaves_the_server(request)
        self.requests.append(request)
        body = content(request)
        if request.route_id == "learning_practice_draft":
            value = {"items": self.items if sum(r.route_id == request.route_id for r in self.requests) == 1 else []}
        else:
            assert "right" not in json.dumps(body) and "accepted" not in json.dumps(body)     # the solver is not told the answer
            wanted = {"Mô đun đàn hồi", "200 GPa"}
            value = {"answers": {n: self.solve(q) if self.solve else [int(k) for k, v in q["options"].items() if v in wanted] if q.get("options") else "200 GPa"
                                 for n, q in body["questions"].items()}}
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text=json.dumps(value, ensure_ascii=False))


@pytest.fixture
def bank(room, monkeypatch):  # noqa: F811
    on = {"learning.study_assistant": True}
    monkeypatch.setattr(runtime, "value", lambda key, fallback: on.get(key, fallback))
    room.flags = on
    room.service.practice_offerings = frozenset({room.oid})
    made = call(room.client, "POST", f"/sessions/{room.sid}/practice-sets", room.teacher, json={"version_id": room.version_id, "title": "Ôn chương 1"})
    assert made.status_code == 200, made.text
    room.set = made.json()

    async def extract_page(storage_key, page_no):
        return PAGES[page_no - 1]
    room.service.blobs.extract_page = extract_page
    return room


def drafts(bank, who=None, **body):
    return call(bank.client, "POST", f"/practice-sets/{bank.set['id']}/draft-questions", who or bank.teacher, json=body)


def test_drafted_questions_are_only_proposed_and_go_the_way_of_any_question(bank):
    bank.service.ai_gateway = gateway = Drafter([GOOD, SHORT])
    reply = drafts(bank)
    assert reply.status_code == 200, reply.text
    items = reply.json()["items"]
    assert [i["kind"] for i in items] == ["single_choice", "short_answer"] and reply.json()["dropped"] == 0
    right = {o["id"]: o["text"] for o in items[0]["options"]}
    assert [right[a] for a in items[0]["answer"]] == ["Mô đun đàn hồi"]
    assert call(bank.client, "GET", f"/practice-sets/{bank.set['id']}", bank.teacher).json()["items"] == []        # nothing was stored
    revision = bank.set["revision"]
    for item in items:
        saved = call(bank.client, "PUT", f"/practice-sets/{bank.set['id']}/items", bank.teacher, json=item | {"revision": revision})
        assert saved.status_code == 200, saved.text
        revision = saved.json()["set_revision"]
    assert call(bank.client, "POST", f"/practice-sets/{bank.set['id']}/publication", bank.teacher, json={"revision": revision}).status_code == 200
    assert {r.route_id for r in gateway.requests} == {"learning_practice_draft", "learning_practice_solve"}
    assert "0912345678" not in "".join(json.dumps(content(r), ensure_ascii=False) for r in gateway.requests)
    assert drafts(bank).status_code == 409                                                                          # published: no longer a draft


@pytest.mark.parametrize("name, items, solve", [
    ("quote not on the page", [GOOD | {"quote": "Câu này không có ở trang ba của bài"}], None),
    ("a contact detail in the quote", [GOOD | {"page_no": 1, "quote": "Liên hệ giảng viên: [email], [số điện thoại]."}], None),
    ("a figure nobody gave", [GOOD | {"explanation": "Hằng số là 8314."}], None),
    ("no such option", [GOOD | {"right": 7}], None),
    ("two options alike", [GOOD | {"options": ["Mô đun đàn hồi", "mô đun đàn hồi", "Lực dọc", "Diện tích"]}], None),
    ("another answer from the page alone", [GOOD], lambda q: [1, 2]),
    ("not to be answered from the page", [GOOD, SHORT], lambda q: [] if q.get("options") else ""),
    ("solver out of shape", [GOOD], lambda q: {"x": 1}),
    ("no items at all", [], None), ("junk", ["x", 3, {"kind": "essay", "page_no": 3}], None),
])
def test_a_draft_that_does_not_hold_is_dropped(bank, name, items, solve):
    bank.service.ai_gateway = Drafter(items, solve)
    reply = drafts(bank)
    assert reply.status_code == 200 and reply.json()["items"] == [], name


def test_a_question_the_set_has_already_is_not_proposed_again(bank):
    saved = call(bank.client, "PUT", f"/practice-sets/{bank.set['id']}/items", bank.teacher, json={
        "revision": bank.set["revision"], "kind": "short_answer", "prompt": SHORT["prompt"].upper(), "options": [], "answer": [], "accepted": ["200"],
        "explanation": "", "citations": [{"page_no": 4, "quote": SHORT["quote"]}]})
    assert saved.status_code == 200
    bank.service.ai_gateway = Drafter([SHORT, GOOD])
    assert [i["prompt"] for i in drafts(bank).json()["items"]] == [GOOD["prompt"]]


def test_who_may_have_questions_drafted_and_what_a_failure_costs(bank):
    bank.service.ai_gateway = Drafter([GOOD])
    assert drafts(bank, who=bank.student).status_code in {403, 404}
    assert drafts(bank, first_page=3, last_page=2).status_code == 422
    bank.flags["learning.study_assistant"] = False
    assert drafts(bank).json()["code"] == "LEARNING_AI_UNAVAILABLE"
    bank.flags["learning.study_assistant"] = True

    async def down(request):
        raise RuntimeError("gateway sidecar unavailable")
    bank.service.study_daily_limit, works = 1, bank.service.ai_gateway
    bank.service.ai_gateway = type("G", (), {"generate": staticmethod(down)})()
    assert drafts(bank).status_code == 503                                            # not counted
    bank.service.ai_gateway = works
    assert drafts(bank).status_code == 200 and drafts(bank).status_code == 429
    bank.service.study_daily_limit = 60
    settings(bank, enabled=False)
    refused = drafts(bank)
    assert refused.status_code == 403 and "trợ giảng" in refused.json()["detail"]


# ------------------------------------------------------------------------------------------------ concepts proposed for an ordinary class
def test_concepts_are_proposed_for_a_lecturers_own_long_files(two, monkeypatch):
    """Until 29/12/2026 only sample files and sample accounts got this far, a long class went out in one message the outbound policy refuses
    (12,000 characters), and contact details were sent as they stood."""
    long = [f"Mục {n}. Khái niệm số {n}. Liên hệ thầy 0912 345 678 hoặc gv@huce.edu.vn. " + "ứng suất biến dạng của vật liệu " * 80 for n in range(1, 41)]

    async def extract_pages(storage_key, page_count):
        return long
    two.service.blobs.extract_pages = extract_pages
    two.service.practice_offerings, two.service.ai_source_hashes = frozenset({two.oid}), frozenset()
    seen = []

    class Gateway:
        async def generate(self, request):
            leaves_the_server(request)
            seen.append(content(request))
            value = {"concepts": [{"label": "Ứng suất", "pages": ["P1", "P99", 5], "items": None}, {"label": "[SỐ_1]", "pages": ["P1"]}, {"label": "Trôi nổi", "pages": ["x"]},
                                  {"label": "Biến dạng", "description": "Xem [ĐỊA_CHỈ_1].", "pages": ["P2"]}]}
            return LlmResponse(LlmResponseStatus.COMPLETED, "f", "f", output_text=json.dumps(value, ensure_ascii=False))
    two.service.ai_gateway = Gateway()

    monkeypatch.setattr(runtime, "value", lambda key, fallback: key == "learning.ai_explanations" or fallback)
    reply = call(two.client, "POST", f"/mastery/offerings/{two.oid}/concept-suggestions", two.teacher, json={})
    assert reply.status_code == 200, reply.text
    assert [c["label"] for c in reply.json()["proposed"]] == ["Ứng suất", "Biến dạng"] and reply.json()["dropped"] == 2
    assert reply.json()["proposed"][1]["description"] == ""
    link = reply.json()["proposed"][0]["links"]
    assert len(link) == 1 and link[0]["target"].endswith(":1")
    sent = json.dumps(seen, ensure_ascii=False)
    assert "0912" not in sent and "@huce" not in sent and 12 <= len(seen[0]["pages"]) <= 24
