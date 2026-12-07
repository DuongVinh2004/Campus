"""Plan 6.6.2: programmes come from a reviewed config file plus the majors the documents themselves name."""
import json

import pytest
from campus247.rag_v2.understanding.analyze import _PROGRAMS, analyze
from campus247.rag_v2.vocabulary import Vocabulary


def test_reviewed_programmes_are_read_from_the_config_file():
    from pathlib import Path
    import campus247.rag_v2.understanding.analyze as module
    data = json.loads((Path(module.__file__).resolve().parents[1] / "data/programmes.json").read_text(encoding="utf-8"))
    assert _PROGRAMS == tuple((p["key"], tuple(p["names"])) for p in data["programmes"])


def test_a_major_named_only_by_the_documents_becomes_the_question_programme():
    vocabulary = Vocabulary(frozenset({"ky thuat co khi", "logistics cong nghiep"}), {})
    assert analyze("Học phí ngành Kỹ thuật cơ khí K71 bao nhiêu?", (), vocabulary).program == "ky thuat co khi"
    assert analyze("Học phí ngành Kỹ thuật cơ khí K71 bao nhiêu?", ()).program is None   # without data: unchanged
    both = analyze("So sánh Kỹ thuật cơ khí và Logistics công nghiệp K71", (), vocabulary)
    assert both.program is None                                                            # two named: not a filter
    assert analyze("Công nghệ thông tin K71 học phí?", (), vocabulary).program == "7480201"  # reviewed key still wins


@pytest.mark.asyncio
async def test_a_statement_only_about_another_major_is_refused_by_code():
    from campus247.rag_v2.service import _verify_scoped
    from campus247.rag_v2.types import Scope, Statement, Unit

    from tests.rag_v2.test_service import FakeGateway
    vocabulary = Vocabulary(frozenset({"tri tue nhan tao", "ky thuat cap thoat nuoc"}), {})
    text = "Học bổng của Công ty ABC dành cho sinh viên ngành Trí tuệ nhân tạo có mức 10.000.000 đồng mỗi năm."
    unit = Unit("a" * 16, ("c",), "d", "v", "Học bổng ABC", "khac", "notice", "p", None, text, scope=Scope())
    u = analyze("Học bổng của Công ty ABC cho ngành Kỹ thuật cấp thoát nước là bao nhiêu?", (), vocabulary)
    verdicts, _ = await _verify_scoped(FakeGateway(), [Statement(text, (unit.unit_id,))], {unit.unit_id: unit}, u, vocabulary,
                                       deadline_ms=2000)
    assert verdicts == [False]
