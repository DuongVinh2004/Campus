"""A plan prints "521322 – 1 …": the answer to "how many credits" says "1 tín chỉ", which the checks must accept, and only that number."""
from __future__ import annotations

import pytest

from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement

ROW = Unit("a" * 16, ("c",), "d", "v", "Kế hoạch giảng dạy ngành Quản lý dự án", "ctdt", "curriculum_row", "tr. 1", 1,
           "521322 – 1 Giới thiệu ngành quản lý dự án", scope=Scope())


@pytest.mark.parametrize("text,passed", [
    ("Học phần 521322 – Giới thiệu ngành quản lý dự án có 1 tín chỉ.", True),
    ("Học phần 521322 – Giới thiệu ngành quản lý dự án có 2 tín chỉ.", False),
])
def test_the_number_after_the_code_may_be_written_as_credits(text, passed):
    assert check_statement(Statement(text, ("a" * 16,)), {"a" * 16: ROW}).passed is passed
