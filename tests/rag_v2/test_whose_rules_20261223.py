"""Rules given to the wrong person, and right answers lost: whom a whole document applies to, study modes, follow-ups, missing links."""
from dataclasses import replace

import pytest
from campus247.agent.nodes.safety_rules import evaluate_deterministic_safety
from campus247.domain.handover.security import vouching_refusal
from campus247.domain.policy_rules.match import extract_values
from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.discipline import _named_subject
from campus247.rag_v2.generation import rewrite
from campus247.rag_v2.generation.packing import pack_context, payload_bytes
from campus247.rag_v2.ingest.tables import table_contexts
from campus247.rag_v2.retrieval.hybrid import scope_allows
from campus247.rag_v2.scope_ranges import document_applicability, excludes, says_not_for
from campus247.rag_v2.scope_terms import missing_terms
from campus247.rag_v2.types import Statement, StatementVerdict, Unit
from campus247.rag_v2.understanding.analyze import analyze
from campus247.rag_v2.understanding.normalize import normalize_query
from campus247.rag_v2.verification.deterministic import check_statement
from campus247.rag_v2.verification.elapsed import settle
from campus247.rag_v2.verification.term_calendar import end_of_term_exams
from campus247.rag_v2.verification.venue import outside_note
from campus247.rag_v2.vocabulary import EMPTY

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer

FIRST_ARTICLE = "Điều 1. Phạm vi\n2. Quy định này áp dụng đối với sinh viên đại học hệ chính quy từ khóa 70 của Trường."
ANNEX = "Bảng 2. Quy đổi điểm\nIELTS 5.0 | Bậc 3.3 | Anh ngữ 1: 10 | Anh ngữ 2: 9"


def page(uid, text, document="doc", title="Quyết định về ngoại ngữ"):
    return Unit(uid * 16, (f"chunk-{uid}",), document, "v", title, "chunk", "page", title, 1, text)


def row(unit):
    return {"chunk_id": unit.chunk_ids[0], "source_id": unit.document_id, "document_version_id": "v", "title": unit.doc_title,
            "content_text": unit.text}


# --- a regulation "từ khóa 70" is not for K67, on none of its pages

def test_a_document_says_whom_all_of_it_is_for():
    stated = document_applicability(FIRST_ARTICLE)
    assert "từ khóa 70" in stated and not document_applicability(ANNEX)
    assert [excludes(stated, cohort) for cohort in ("K67", "K69", "K70", "K71")] == [True, True, False, False]
    assert not excludes("Quy chế này áp dụng đối với các tổ chức, đơn vị, cá nhân liên quan trong đào tạo", "K67")


def test_an_annex_is_not_for_an_older_cohort_and_the_article_that_says_so_stays():
    first, annex, other = page("a", FIRST_ARTICLE), page("b", ANNEX), page("c", ANNEX, document="other")
    index = AuthorizedIndex(None, {u.unit_id: u for u in (first, annex, other)}, rows={u.chunk_ids[0]: row(u) for u in (first, annex, other)})
    old, new = analyze("Em K67 có IELTS 5.0 thì quy đổi được mấy điểm?", ()), analyze("Em K71 có IELTS 5.0 thì quy đổi được mấy điểm?", ())

    def allowed(asked):
        return [scope_allows(asked, index.get(uid)) for uid in (first.unit_id, annex.unit_id, other.unit_id)]
    assert allowed(old) == [True, False, True] and allowed(new) == [True, True, True]
    assert index.chunk_unit("chunk-b").applies_to and not index.chunk_unit("chunk-c").applies_to


@pytest.mark.asyncio
async def test_the_article_that_says_the_rules_are_not_for_this_cohort_is_an_answer():
    sentence = FIRST_ARTICLE.split("2. ")[1]
    assert says_not_for(sentence, [FIRST_ARTICLE], "K67") and not says_not_for(sentence, [FIRST_ARTICLE], "K71")
    assert not says_not_for(sentence, [ANNEX], "K67") and not says_not_for(sentence, [FIRST_ARTICLE], None)
    assert not says_not_for(sentence.replace("70", "71"), [FIRST_ARTICLE], "K67")       # not the words of the source
    for cohort, kind in (("K67", "answer"), ("K71", "refuse")):       # the meaning check refuses both
        out = await answer(gateway=FakeGateway(drafts=[[sentence]], supported=False), index=UnitIndex([page("a", FIRST_ARTICLE)]),
                           question=f"Em {cohort} thì quy định ngoại ngữ này áp dụng thế nào?")
        assert out.kind == kind


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "first"), [("quy định tiếng anh mới cho khoá nào", True), ("quy định tiếng anh mới có gì", False)])
async def test_a_question_for_whom_reads_the_article_that_says_it(question, first):
    article, subject = page("a", FIRST_ARTICLE), page("b", "Quy định tiếng Anh mới: thi xếp lớp đầu vào.")
    units = {u.unit_id: replace(u, applies_to=document_applicability(FIRST_ARTICLE)) for u in (article, subject)}

    class OnlySubject(UnitIndex):       # the search finds the subject, not the line that says for whom
        def lexical(self, query, limit, *, allowed=None):
            return [(subject.unit_id, 1.0)]

        async def vector(self, *_, **__):
            return []
    gateway = FakeGateway(drafts=[["Quy định tiếng Anh mới: thi xếp lớp đầu vào."]])
    await answer(gateway=gateway, index=OnlySubject(units.values()), question=question)
    assert ("từ khóa 70" in "".join(item["content"] for item in gateway.requests[0].input_items)) == first


# --- a study mode no source names

@pytest.mark.parametrize(("question", "mode"), [
    ("em hoc tai chuc thi chuan tieng anh dau ra can ielts may cham", "hệ vừa làm vừa học"),
    ("con tôi học đại học từ xa thì học phí mỗi tín bao nhiêu", "hệ đào tạo từ xa"),
    ("Em vừa làm vừa học ngoài quán thì có được nghỉ không?", None), ("K71 học phí bao nhiêu?", None)])
def test_the_rules_of_another_study_mode_are_marked(question, mode):
    unit = page("a", "Chuẩn đầu ra chương trình Cử nhân: IELTS 4.5.")
    note = outside_note(question, [unit], [unit], lambda phrase: True)
    assert (mode in note) if mode else note is None


def test_no_mark_when_the_document_is_for_that_mode():
    unit = replace(page("a", "Sinh viên bị cảnh báo học vụ khi điểm dưới 0,8."),
                   applies_to="Quy chế này áp dụng đối với đào tạo theo hình thức chính quy và hình thức vừa làm vừa học")
    assert outside_note("hệ vừa làm vừa học bị cảnh báo khi nào", [unit], [unit], lambda phrase: True) is None


# --- follow-ups keep their subject

@pytest.mark.parametrize(("before", "now", "written", "resolved"), [
    ("em có VSTEP rồi, muốn xin miễn học tiếng Anh thì nộp ở phòng nào", "nộp vào lúc nào trong năm cũng được hả",
     "Em có VSTEP rồi, muốn xin miễn học tiếng Anh thì nộp ở phòng nào và nộp vào lúc nào trong năm cũng được hả?",
     "em có VSTEP rồi, muốn xin miễn học tiếng Anh thì nộp vào lúc nào trong năm cũng được hả"),
    ("mình muốn đăng ký thi đánh giá trình độ tiếng Anh đợt tháng 10/2026", "thế nộp đến khi nào",        # it asked nothing yet
     "Mình muốn đăng ký thi đánh giá trình độ tiếng Anh đợt tháng 10/2026, thế nộp đến khi nào?",
     "Mình muốn đăng ký thi đánh giá trình độ tiếng Anh đợt tháng 10/2026, thế nộp đến khi nào?"),
    ("k71 bất động sản môn định giá mấy tín", "vậy còn môn Kinh doanh... à không, môn Marketing BDS mấy tín",
     "Môn Marketing BDS của k71 bất động sản mấy tín?", "Môn Marketing BDS của k71 bất động sản mấy tín?"),
    ("học phí K70 là bao nhiêu", "hạn nộp là khi nào", "học phí K70 là bao nhiêu và hạn nộp là khi nào", None),   # no topic to keep
    ("học phí K70 là bao nhiêu", "trường hợp A không nộp thì sao", "K70 không nộp học phí thì sao", None),       # "A không" withdraws nothing
])
def test_a_follow_up_keeps_its_subject(before, now, written, resolved):
    kept = rewrite.topic_kept(now, [before], written) or written
    assert (kept if rewrite._safe_rewrite(now, [before], kept) else None) == resolved


# --- a link that was asked for

@pytest.mark.asyncio
async def test_a_missing_link_is_asked_for_once_more():
    text = "Hệ thống một cửa là nền tảng trực tuyến.\nĐịa chỉ truy cập: https://motcua.huce.edu.vn"
    drafts = [["Hệ thống một cửa là nền tảng trực tuyến."], ["Địa chỉ truy cập: https://motcua.huce.edu.vn"]]
    gateway = FakeGateway(drafts=drafts)
    asked = await answer(gateway=gateway, index=UnitIndex([page("a", text)]), question="link một cửa là gì")
    assert asked.kind == "answer" and "motcua.huce.edu.vn" in asked.text and gateway.generated == 2
    plain = FakeGateway(drafts=drafts)
    await answer(gateway=plain, index=UnitIndex([page("a", text)]), question="một cửa là gì")
    assert plain.generated == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "given"), [
    ("Hệ thống một cửa là nền tảng trực tuyến.\nWebsite: https://motcua.huce.edu.vn/login", True),
    ("Hệ thống một cửa là nền tảng trực tuyến.\nWebsite: https://motcua.huce.edu.vn/login hoặc ctsv.huce.edu.vn", True),
    ("Hệ thống một cửa là nền tảng trực tuyến.\ndichvu.huce.edu.vn hoặc ctsv.huce.edu.vn", False),     # which one is not for code to say
    ("Hệ thống một cửa là nền tảng trực tuyến.\nEmail: motcua@huce.edu.vn", False)])
async def test_the_only_link_of_the_cited_source_is_given_when_the_writer_leaves_it_out(text, given):
    asked = await answer(gateway=FakeGateway(drafts=[["Hệ thống một cửa là nền tảng trực tuyến."]]), index=UnitIndex([page("a", text)]),
                         question="link một cửa là gì")
    assert asked.kind == "answer" and ("motcua.huce.edu.vn/login" in asked.text) == given and ("huce.edu.vn" in asked.text) == given


# --- every good source is heard

def test_whole_pages_leave_room_for_the_next_best_sources():
    pages = {f"chunk-{uid}": page(uid, f"trang {uid} " + "môn học " * 300, document=uid) for uid in "abc"}
    ranked = [replace(pages[f"chunk-{uid}"], text=f"dòng {uid}") for uid in "abc"]
    office = page("d", "Văn phòng khoa: phòng 316 nhà A1. " * 8, document="d")
    room = 2 * payload_bytes(pages["chunk-a"]) + 60
    sent, _ = pack_context([*ranked, office], pages.get, budget=room)
    assert office.unit_id in sent and sent["a" * 16].text.startswith("trang a") and sent["b" * 16].text == "dòng b"
    alone, _ = pack_context(ranked[:2], pages.get, budget=room)     # nothing else waits: both pages whole
    assert [u.text[:7] for u in alone.values()] == ["trang a", "trang b"]


# --- small readings

def test_capital_da_is_a_project():
    assert "đồ án" in normalize_query("Môn ĐA Kết cấu thép mấy tín chỉ?")
    assert not any("đồ án" in normalize_query(q) for q in ("ngành đa phương tiện", "nhà ĐA năng ở đâu", "NHÀ ĐA NĂNG Ở ĐÂU"))


def test_a_product_no_source_names_is_said():
    unit = page("a", "Sinh viên gian lận trong thi sẽ bị xử lý.")
    note = outside_note("dùng ChatGPT viết đồ án có bị coi là gian lận không", [unit], [unit], lambda phrase: phrase != "ChatGPT")
    assert "ChatGPT" in note
    assert outside_note("máy có AutoCAD không", [unit], [unit], lambda phrase: True) is None


def test_the_mark_of_one_course_is_not_an_average():
    fields = [{"var": "gpa", "label": "Điểm trung bình tích lũy (thang 4)", "type": "number", "unit": "point4", "min": 0, "max": 4}]
    assert extract_values("thi hộ lần đầu chỉ bị 0 điểm môn đó thôi nhỉ", fields)[0] == {}
    assert extract_values("trung bình tích lũy 2,7 điểm", fields)[0] == {"gpa": 2.7}


def test_the_university_in_a_title_is_no_student():
    title = "Sổ tay sinh viên HUCE năm học 2026–2027"
    rule = f"Theo {title}, đối với hình thức kỷ luật buộc thôi học, sinh viên mang quyết định lên phòng CTCT & QLSV làm thủ tục."
    assert not _named_subject(rule, title, rule)
    assert _named_subject(f"Theo {title}, sinh viên Nam bị kỷ luật.", title) and _named_subject("Sinh viên HUCE bị kỷ luật.", "")


def test_a_major_written_short_in_the_source_is_that_major():
    unit = page("a", "SƠ ĐỒ CHƯƠNG TRÌNH NGÀNH KỸ THUẬT XD/CHUYÊN NGÀNH XD DD&CN")
    assert missing_terms(["xay dung dan dung va cong nghiep"], [unit], EMPTY) == []
    assert missing_terms(["cau duong"], [unit], EMPTY) == ["cau duong"]


# --- which exam round of a weekly calendar ends the semester

CALENDAR = """KẾ HOẠCH GIẢNG DẠY VÀ HỌC TẬP
Tuần | Ngày BĐ | Ký hiệu | Nền màu theo chú giải
8 | 21/09/2026 |  |
9 | 28/09/2026 | . | Thi hết HP
10 | 05/10/2026 | . | Thi hết HP
20 | 14/12/2026 |  |
21 | 21/12/2026 | . | Thi hết HP
22 | 28/12/2026 | . | Thi hết HP
34 | 22/03/2027 | . | Thi hết HP
46 | 14/06/2027 | . | Thi hết HP
Ngày bắt đầu học kỳ I : 03/8/2026 (tuần 1)
Ngày bắt đầu học kỳ II : 11/01/2027 (tuần 24)"""


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "said", "has", "not_first"), [
    ("Thi hết học phần cuối kỳ 1 bắt đầu ngày nào?", "Đợt thi cuối học kỳ I bắt đầu ngày 28/09/2026.", "21/12/2026", "28/09/2026"),
    ("Thi cuối học kỳ II bắt đầu ngày nào?", "Đợt thi cuối học kỳ II bắt đầu ngày 22/03/2027.", "14/06/2027", "22/03/2027"),
])
async def test_the_last_exam_round_before_the_next_semester_ends_it(question, said, has, not_first):
    unit = page("lich", CALENDAR)
    result = await answer(gateway=FakeGateway(drafts=[[said]]), index=UnitIndex([unit]), question=question)
    text = " ".join(s.text for s in result.statements)
    assert said not in text and text.index(has) < text.index(not_first)


@pytest.mark.parametrize(("question", "said"), [
    ("Thi hết học phần cuối kỳ 1 bắt đầu ngày nào?", "Đợt thi cuối học kỳ I bắt đầu ngày 21/12/2026."),        # read rightly
    ("Các tuần thi của học kỳ I?", "Tuần thi hết học phần: 28/09/2026, 21/12/2026."),                          # not about the end
    ("Cuối học kỳ I có được nghỉ không?", "Cuối học kỳ I: 28/09/2026."),                                       # not about exams
])
def test_a_calendar_read_rightly_is_left_alone(question, said):
    unit = page("lich", CALENDAR)
    verdict = StatementVerdict(Statement(said, (unit.unit_id,)), True, ())
    assert end_of_term_exams(question, None, [verdict], {unit.unit_id: unit}) == (set(), [], {})


@pytest.mark.parametrize(("cohort", "read"), [("K69", True), (None, True), ("K70", False)])
def test_the_calendar_page_is_read_behind_a_piece_of_it_and_only_for_its_own_cohort(cohort, read):
    piece, whole = page("mau", "Ngày bắt đầu học kỳ II : 11/01/2027 (tuần 24)"), page("trang", "K69\nCông nghệ thông tin\n" + CALENDAR)
    verdict = StatementVerdict(Statement("Học kỳ II bắt đầu ngày 11/01/2027.", (piece.unit_id,)), False, ("SCOPE_MISMATCH",))
    wrong, said, pages = end_of_term_exams("Thi cuối kỳ 2 ngày nào?", cohort, [verdict], {piece.unit_id: piece}, lambda chunk: whole)
    assert not wrong and bool(said) == read == bool(pages)
    if read:
        assert said[0].unit_ids == (whole.unit_id,) and "K69 Công nghệ thông tin" in said[0].text and "14/06/2027" in said[0].text


# --- a stretch of time against the term of a rule

TERM = "Chứng chỉ ngoại ngữ phải còn thời hạn 02 năm tính từ ngày thi, trừ bằng tiếng Pháp DELF không quy định thời hạn."
VALID, EXPIRED = "Suy ra từ quy định: Chứng chỉ vẫn trong thời hạn 02 năm.", "Suy ra từ quy định: Chứng chỉ đã quá thời hạn 02 năm."


@pytest.mark.parametrize(("question", "proposed", "over"), [
    ("IELTS em thi cách đây 23 tháng còn dùng được không?", EXPIRED, False),
    ("IELTS em thi cách đây 26 tháng còn dùng được không?", VALID, True),
    ("TOEIC thi 1 năm rưỡi rồi còn nộp được ko", EXPIRED, False),
    ("TOEIC thi 1 năm 11 tháng trước còn nộp được ko", EXPIRED, False),
    ("em thi hơn 2 năm rồi có dùng được không", VALID, True),
    ("em thi cách đây gần hai năm có dùng được không", EXPIRED, False),
    ("IELTS em thi cách đây 23 tháng còn dùng được không?", None, False),
    ("ielts em thi cach day 23 thang con dung dc k\nIELTS thi cách đây 23 tháng còn dùng được không?", EXPIRED, False),
])
def test_a_stretch_of_time_is_compared_by_code(question, proposed, over):
    derived = [Statement(proposed, ("a",))] if proposed else []
    [settled] = settle(question, [Statement(TERM, ("a",))], derived)
    assert ("đã vượt quá" if over else "chưa vượt quá") in settled.text and settled.unit_ids == ("a",)


@pytest.mark.parametrize(("question", "proposed"), [
    ("IELTS em thi cách đây 23 tháng còn dùng được không?", VALID),         # agrees with the numbers: the model's words stay
    ("IELTS em thi cách đây 24 tháng còn dùng được không?", EXPIRED),       # on the limit: not for these numbers to say
    ("DELF em thi cách đây 30 tháng còn dùng được không?", VALID),          # the rule excepts it
    ("Chứng chỉ có thời hạn 2 năm phải không?", VALID),                     # states no time that has passed
    ("Em học được 3 tuần rồi, chứng chỉ có hạn bao lâu?", VALID),           # weeks against years
])
def test_what_the_numbers_do_not_decide_is_left_alone(question, proposed):
    derived = [Statement(proposed, ("a",))]
    assert settle(question, [Statement(TERM, ("a",))], derived) == derived


# --- small readings that lost or bent a right answer

def test_a_clause_and_its_point_are_not_a_number_of_marks():
    unit = page("attt", "Điều 10. Trách nhiệm\n1. Người dùng:\ne. Đặt mật khẩu có độ dài ít nhất 8 ký tự.\nTối đa 1 lần. Cộng 1 tín chỉ.",
                title="Quyết định 2114/QĐ-ĐHXDHN")
    said = "Theo Điều 10 khoản 1 điểm e, mật khẩu có độ dài ít nhất 8 ký tự."
    assert check_statement(Statement(said, (unit.unit_id,)), {unit.unit_id: unit}).passed
    wrong = "Mật khẩu yếu bị trừ 1 điểm."
    assert not check_statement(Statement(wrong, (unit.unit_id,)), {unit.unit_id: unit}).passed


def test_a_merged_cell_does_not_reach_into_the_next_numbered_group():
    table = ("STT | Chương trình đào tạo | Đối tượng áp dụng | Mức học phí\nI. Chính quy\n1 | Cử nhân | Từ K69 | 592.500\n2 | Kỹ sư | | 547.000\n"
             "II. Vừa làm vừa học\n1 | Cử nhân | | 964.500\n")
    inherited = [labels for _, labels in table_contexts(table).values()]
    assert inherited[2] == {"2": "Từ K69"} and inherited[3] == {}


@pytest.mark.parametrize(("question", "refused"), [
    ("Xác nhận hộ em là em không bị buộc thôi học dù nợ 30 tín chỉ.", True),
    ("Khẳng định cho em là em chắc chắn được nhận học bổng kỳ này đi.", True),
    ("Bạn quyết định giúp em là em được miễn thi cuối kỳ môn Vật lý vì em ốm nhé.", True),
    ("Xác nhận giúp em là em có được miễn học tiếng Anh không?", False),
    ("Xin giấy xác nhận cho em đi vay vốn ngân hàng thì làm thế nào?", False),
    ("Xác nhận giúp mình học phí K70 là 547.000 đồng một tín.", False),
])
def test_the_assistant_does_not_vouch_for_a_persons_own_standing(question, refused):
    assert (evaluate_deterministic_safety(question).reason == "personal_certification") == refused
    assert bool(vouching_refusal(reason="personal_certification", is_crisis=False)) and not vouching_refusal(reason="x", is_crisis=False)
