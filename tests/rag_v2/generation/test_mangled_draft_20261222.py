"""A reply whose last field is mangled keeps the statements it completed, and a conclusion written as plain text is read.

Seen with the provider model of December 2026: every conclusion came as plain text, and one reply in sixty closed it with
`"conclusions":["…","unit_ids":["U2"]}`, which lost a complete list of right statements.
"""
import pytest
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.generation.generate import generate_draft
from campus247.rag_v2.generation.json_output import readable_members
from campus247.rag_v2.types import Scope, Understanding, Unit

TEXT = "Sinh viên nộp đơn tại Phòng Đào tạo trong 05 ngày."
STATEMENTS = '"statements":[{"text":"' + TEXT + '","unit_ids":["U1"]}]'


def reply(text):
    return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text=text)


class Gateway:
    def __init__(self, text):
        self.text = text

    async def generate(self, request):
        return reply(self.text)


async def draft(text, allow=True):
    unit = Unit("a" * 16, ("c",), "d", "v", "Quy định", "f", "clause", "Điều 1", 1, TEXT, scope=Scope())
    question = Understanding("Nộp đơn ở đâu?", "Nộp đơn ở đâu?", (), None, None, None, "lookup", (), (), None)
    return await generate_draft(Gateway(text), "Nộp đơn ở đâu?", question, [unit], deadline_ms=1000, max_output_tokens=900,
                                allow_conclusion=allow)


@pytest.mark.asyncio
async def test_a_mangled_conclusion_does_not_lose_the_statements():
    got = await draft('{"decision":"answer","facets":[],' + STATEMENTS + ',"conclusions":["Nộp trong 05 ngày.","unit_ids":["U1"]}')
    assert not got.malformed and [s.text for s in got.statements] == [TEXT]
    assert [(c.text, c.unit_ids) for c in got.conclusions] == [("Nộp trong 05 ngày.", ())]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    '{"decision":"answer","statements":[{"text":"' + TEXT + '","unit_ids":["U1"]},{"text":"Sinh viên còn ph',   # cut inside the list
    '{"decision":"answer","facets":[{"id":"f1","ask"',
    "xin lỗi, tôi không trả lời được", "{", ""])
async def test_a_list_that_was_cut_is_still_malformed(text):
    got = await draft(text)
    assert got.malformed and not got.statements


@pytest.mark.asyncio
async def test_a_plain_text_conclusion_names_no_source_and_carries_no_label():
    got = await draft('{"decision":"answer",' + STATEMENTS + ',"conclusions":["Phải nộp trong 05 ngày [U1][U3].","U1"]}')
    assert [(c.text, c.unit_ids) for c in got.conclusions] == [("Phải nộp trong 05 ngày.", ())]
    assert not (await draft('{"decision":"answer",' + STATEMENTS + ',"conclusions":["Phải nộp."]}', allow=False)).conclusions
    assert not (await draft('{"decision":"answer",' + STATEMENTS + ',"conclusions":["Gọi PUBLIC_CONTACT_PHONE_AB12."]}')).conclusions


def test_members_are_read_up_to_the_error():
    members, broken = readable_members(reply('ok {"a": 1, "b": ["x", "y": 2], "c": 3}'))
    assert members == {"a": 1, "b": ["x", "y"]} and broken == "b"
    assert readable_members(LlmResponse(LlmResponseStatus.FAILED, "fake", "fake", output_text='{"a": 1')) == ({}, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("written", "kept"), [
    ("Theo nguồn [U1], sinh viên nộp đơn tại Phòng Đào tạo.", "Theo nguồn dẫn, sinh viên nộp đơn tại Phòng Đào tạo."),
    ("Sinh viên nộp đơn trong 05 ngày theo quy định tại [U1].", "Sinh viên nộp đơn trong 05 ngày theo quy định tại nguồn dẫn."),
    ("Sinh viên nộp đơn tại Phòng Đào tạo [U1].", "Sinh viên nộp đơn tại Phòng Đào tạo."),
    ("Sinh viên nộp đơn tại Phòng Đào tạo (nhà H1).", "Sinh viên nộp đơn tại Phòng Đào tạo (nhà H1)."),
])
async def test_the_label_of_a_source_is_not_part_of_a_sentence(written, kept):
    """19 of 1,073 answers of the writer named a label; no source prints it, so the whole sentence was refused."""
    got = await draft('{"decision":"answer","statements":[{"text":"' + written + '","unit_ids":["U1"]}]}')
    assert [s.text for s in got.statements] == [kept]


def test_a_code_of_that_shape_that_the_source_prints_stays():
    from campus247.rag_v2.generation.generate import _without_labels
    unit = Unit("a" * 16, ("c",), "d", "v", "t", "f", "page", "p", None, "Giải bóng đá U23 khai mạc ngày 05/10.")
    assert _without_labels("Giải U23 khai mạc ngày 05/10.", [unit]) == "Giải U23 khai mạc ngày 05/10."
