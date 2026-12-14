"""Messy, ambiguous and multi-turn questions found wrong on the cloud with fresh random questions (2026-12-14)."""
from campus247.application.conversation.understanding import conversational_response
from campus247.rag_v2.generation.rewrite import _safe_rewrite
from campus247.rag_v2.understanding.analyze import analyze


def test_a_letter_grade_is_a_subject_not_an_unclear_question():
    for question in ("diem B+ la tu bn den bn", "diem B la bao nhieu", "Điểm C là mấy điểm?"):
        assert analyze(question).clarify_prompt is None, question
    assert analyze("điểm là gì").clarify_prompt is not None


def test_the_student_card_typed_without_diacritics_is_not_a_bare_follow_up():
    assert conversational_response("the sv het han khi nao vay") is None
    # "thế còn K70 thì sao" with nothing before it still asks what it continues.
    assert conversational_response("the con k70 thi sao") is not None


def test_being_warned_names_the_academic_warning_topic():
    understanding = analyze("e bi canh bao roi thi sao")
    assert understanding.clarify_prompt is None
    assert "quy_che" in understanding.topics


def test_total_credits_without_a_programme_asks_which_programme():
    prompt = analyze("tong bn tin chi vay").clarify_prompt
    assert prompt and "ngành" in prompt
    for answerable in ("tổng số tín chỉ chương trình kỹ sư K68", "tổng tín chỉ cử nhân bao nhiêu",
                       "một học kỳ đăng ký tối đa bao nhiêu tín chỉ", "tổng tín chỉ nợ bao nhiêu thì bị cảnh báo"):
        understanding = analyze(answerable)
        assert understanding.clarify_prompt is None or "ngành và chương trình" not in understanding.clarify_prompt, answerable


def test_a_correction_carries_the_topic_and_drops_the_withdrawn_cohort():
    history = ["hoc phi nam nay bn 1 tin vay ad", "e k69 cu nhan chinh quy", "the con ky su thi sao"]
    understanding = analyze("a nham, e k70 chu ko phai k69", history)
    assert understanding.cohort == "K70"
    assert "hoc_phi" in understanding.topics
    # Without earlier turns nothing is carried.
    assert analyze("a nham, e k70 chu ko phai k69").cohort == "K70"


def test_a_rewrite_may_apply_a_correction_and_restate_a_code_in_capitals():
    previous = ["hoc phi nam nay bn 1 tin vay ad", "e k69 cu nhan chinh quy", "the con ky su thi sao"]
    assert _safe_rewrite("a nham, e k70 chu ko phai k69", previous, "Học phí một tín chỉ năm nay của kỹ sư K70 là bao nhiêu?")
    assert _safe_rewrite("à nhầm, K70 chứ không phải K69", previous, "Học phí một tín chỉ năm nay của kỹ sư K70 là bao nhiêu?")
    # The new cohort must survive, and no code may be invented.
    assert not _safe_rewrite("a nham, e k70 chu ko phai k69", previous, "Học phí kỹ sư là bao nhiêu?")
    assert not _safe_rewrite("a nham, e k70 chu ko phai k69", previous, "Học phí kỹ sư K71 là bao nhiêu?")
    # "không phải đóng" (need not pay) is not a correction: its negation stays protected.
    assert not _safe_rewrite("sinh viên nào không phải đóng học phí?", ["học phí K69"], "Sinh viên nào phải đóng học phí?")
