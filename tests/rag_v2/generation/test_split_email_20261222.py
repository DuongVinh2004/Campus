"""An address printed with a space at the "@" ("ttcntt @huce.edu.vn") is the same address: one label out, the joined form back."""
import pytest
from campus247.infrastructure.llm.egress_policy import EgressPolicy
from campus247.rag_v2.generation.contacts import contact_map, redact, restore
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement


def unit(text):
    return Unit("a" * 16, ("c",), "d", "v", "Sổ tay", "so_tay", "clause", "Liên hệ", 1, text, scope=Scope())


@pytest.mark.parametrize("printed", ["ttcntt @huce.edu.vn", "ttcntt@ huce.edu.vn", "ttcntt@\nhuce.edu.vn", "ttcntt@huce.edu.vn"])
def test_the_source_and_the_sentence_share_one_label(printed):
    source = unit(f"Trung tâm CNTT, email: {printed}; phòng 101 - H1.")
    markers = contact_map([source])
    assert list(markers.values()) == ["ttcntt@huce.edu.vn"]
    label = next(iter(markers))
    sentence = "Trung tâm CNTT có email ttcntt@huce.edu.vn, phòng 101 - H1."
    assert redact(source.text, markers) == f"Trung tâm CNTT, email: {label}; phòng 101 - H1."
    assert redact(sentence, markers) == sentence.replace("ttcntt@huce.edu.vn", label)
    assert not EgressPolicy._contains_personal_text(redact(sentence, markers) + redact(source.text, markers))
    assert restore(redact(sentence, markers), [source]) == sentence
    assert check_statement(Statement(sentence, (source.unit_id,)), {source.unit_id: source}).passed


def test_an_address_the_source_does_not_print_is_still_refused_outside():
    markers = contact_map([unit("Email: ttcntt @huce.edu.vn")])
    assert EgressPolicy._contains_personal_text(redact("Gửi ke-la@huce.edu.vn", markers))


@pytest.mark.parametrize("text", ["Dùng email @huce.edu.vn để đăng nhập.", "Chấm theo thang như @ 10 điểm.", "Gmail @st.huce.edu.vn"])
def test_a_domain_after_an_ordinary_word_is_not_an_address(text):
    assert contact_map([unit(text)]) == {}
