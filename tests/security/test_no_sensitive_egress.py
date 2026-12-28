"""What identifies a person is masked in what they typed; what is left of it, and any key, is stopped at the last gate before a model
provider; and none of it reaches the log."""
import logging

import pytest

from campus247.domain.contact_values import mask_typed
from campus247.infrastructure.llm.egress_policy import EgressPolicy, EgressViolationError
from campus247.observability import logs


def ask(text: str) -> dict:
    return {"purpose": "FAQ_ANSWERING", "messages": [{"role": "user", "content": text}]}


@pytest.mark.parametrize(("text", "value"), [
    ("Số căn cước của em là 001202009999", "001202009999"), ("Gọi em theo số 0912345678 nhé", "0912345678"), ("Mã sinh viên 0309867 còn nợ môn nào", "0309867"),
    ("Trả lời vào an.nv@example.edu.vn", "an.nv"), ("SV0309867 đây ạ", "0309867")])
def test_what_a_person_typed_leaves_without_their_details(text, value):
    sent = EgressPolicy().validate_and_minimize(ask(mask_typed(text)))["messages"][0]["content"]
    assert value not in sent and "[" in sent


@pytest.mark.parametrize("text", ["Gọi em theo số 0912345678 nhé", "SV0309867 còn nợ môn nào", "Trả lời vào an.nv@example.edu.vn", "máy chủ 10.0.0.5"])
def test_what_was_not_masked_is_refused_at_the_gate(text):
    with pytest.raises(EgressViolationError, match="direct personal data"):
        EgressPolicy().validate_and_minimize(ask(text))


@pytest.mark.parametrize("field", ["password", "api_key", "student_id"])
def test_a_field_that_holds_a_secret_is_refused(field):
    with pytest.raises(EgressViolationError):
        EgressPolicy().validate_and_minimize({**ask("Học phí bao nhiêu?"), field: "x"})


def test_a_field_nobody_asked_for_is_left_behind():
    assert "x-1" not in str(EgressPolicy().validate_and_minimize({**ask("Học phí bao nhiêu?"), "access_token": "x-1"}))


def test_an_ordinary_question_does():
    assert EgressPolicy().validate_and_minimize(ask("Học phí năm học 2026-2027 là bao nhiêu?"))["messages"][0]["content"].startswith("Học phí")


def test_the_log_of_a_failure_holds_its_kind_and_place_and_not_its_words(caplog):
    caplog.set_level(logging.WARNING, logger="campus247.failure")
    try:
        raise ValueError("người hỏi viết: số căn cước 001202009999")
    except ValueError:
        logs.note_failure("test.egress." + __name__)
    assert "ValueError" in caplog.text and "test_no_sensitive_egress.py" in caplog.text and "001202009999" not in caplog.text
