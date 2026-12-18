"""History keeps the phone numbers an answer's own official sources print, and refuses every other one however it is written.

Audit 2026-12-17, N1: "0912558048" was refused and "0912 558 048" let through, and the office number of a faculty, quoted
from the school's own page, made the whole answer unsavable.
"""
import json

import pytest

from campus247.application.conversation.messages import ConversationMessageService, SenderType, history_content_policy
from campus247.application.conversation.stream_result import FinalChatResult, StreamCitation
from campus247.domain.contact_values import GROUPED_PHONE_PATTERN, PHONE_PATTERN
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.llm.egress_policy import EgressPolicy, EgressViolationError


def egress(content):
    # The egress half of the history policy the app wires (bootstrap/app.py), without the unit mailbox exemption.
    try:
        EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", "messages": [{"role": "user", "content": content}]})
        return content
    except EgressViolationError:
        return None


minimize = history_content_policy(egress)


def citation(quote, status="CURRENT"):
    return StreamCitation(generate_uuid7(), json.dumps({"quote": quote, "source_status": status}, ensure_ascii=False))


@pytest.mark.parametrize("written", ["0912558048", "0912 558 048", "0912.558.048", "0912-558-048", "086 9071382",
                                     "024 3869 1234", "(024) 3869 1234", "+84 912 558 048", "+84912558048"])
def test_a_phone_number_is_found_however_its_digits_are_grouped(written):
    assert GROUPED_PHONE_PATTERN.search(f"Liên hệ {written}.").group(0) == written


@pytest.mark.parametrize("text", ["năm học 2023 2024 2025", "ngày 05.01.2027", "điểm 0.5 0.75", "mã SV 20211234",
                                  "1900 1234", "0 8 9 7 6 5 8 9 9 10", "lệ phí 050 000 đồng", "192.168.1.1"])
def test_years_dates_scores_and_codes_are_not_phone_numbers(text):
    assert GROUPED_PHONE_PATTERN.search(text) is None


def test_the_model_egress_pattern_is_unchanged():
    # Only the history policy reads grouped numbers; what may be sent to the model is not changed by this fix.
    assert PHONE_PATTERN.search("Liên hệ 0912558048.") and PHONE_PATTERN.search("Liên hệ 0912 558 048.") is None


def test_a_spaced_number_is_refused_like_one_written_together():
    service = ConversationMessageService(minimize_content=minimize)
    assert not service.can_persist_content("Số của em là 0912558048")
    assert not service.can_persist_content("Số của em là 0912 558 048")
    assert service.can_persist_content("Văn phòng khoa ở phòng 108 nhà A1.")


def test_a_number_the_cited_official_quotation_prints_may_be_kept_in_any_grouping():
    service = ConversationMessageService(minimize_content=minimize)
    answer = "Văn phòng Khoa Cơ khí ở phòng 108 nhà A1, điện thoại 024 3869 1234. [CIT-001]"
    assert not service.can_persist_content(answer)
    assert service.can_persist_content(answer, (citation("Văn phòng Khoa: P.108 nhà A1. Điện thoại: 02438691234"),))
    # A different number, a synthetic source, or a quotation without the number does not open anything.
    assert not service.can_persist_content(answer + " Hoặc gọi 0912 558 048.",
                                           (citation("Điện thoại: 02438691234"),))
    assert not service.can_persist_content(answer, (citation("Điện thoại: 02438691234", "SYNTHETIC"),))
    assert not service.can_persist_content(answer, (citation("Văn phòng Khoa ở phòng 108 nhà A1."),))


@pytest.mark.asyncio
async def test_the_stored_answer_keeps_the_cited_number_and_an_uncited_one_is_refused_at_commit():
    service = ConversationMessageService(minimize_content=minimize)
    conversation = await service.create_conversation(generate_uuid7())
    answer = "Hotline tuyển sinh: 086 9071382. [CIT-001]"
    cited = FinalChatResult("answered", "grounded_answer", answer, (citation("Hotline tuyển sinh Đại học chính quy: 086 9071382"),))
    stored = await service.append_message(conversation.id, SenderType.ASSISTANT, answer, final_result=cited)
    assert stored.content_redacted == answer

    uncited = FinalChatResult("answered", "grounded_answer", answer, ())
    with pytest.raises(ValueError, match="persistence content policy"):
        await service.append_message(conversation.id, SenderType.ASSISTANT, answer, final_result=uncited)

    user = await service.append_message(conversation.id, SenderType.USER, "Số em 0912 558 048", sender_user_id=conversation.owner_user_id)
    assert "0912" not in user.content_redacted
