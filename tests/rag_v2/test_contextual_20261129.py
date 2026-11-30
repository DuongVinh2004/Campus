"""Contextual retrieval (upgrade plan 6.3.2): the context sentence helps search and never becomes quotable text."""
import importlib.util
from pathlib import Path

import numpy as np

from campus247.rag_v2.adapters.memory_index import MemoryIndex
from campus247.rag_v2.ingest.units import source_text
from campus247.rag_v2.types import Scope, Unit

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("rag_v2_build_index", ROOT / "scripts/rag_v2_build_index.py")
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)


def unit(uid, text, context=""):
    return Unit(uid * 16, ("c" + uid,), "d" + uid, "v", "t", "ctdt", "curriculum_row", "p", None, text,
                scope=Scope(), search_context=context)


async def no_vector(_query):
    return [1.0, 0.0]


def test_bm25_reads_the_context_sentence():
    rows = [unit("a", "088831 – 2 Trí tuệ nhân tạo, dữ liệu lớn",
                 "Học phần của chương trình Kỹ thuật Cấp thoát nước K69 hệ B7."),
            unit("b", "088831 – 2 Trí tuệ nhân tạo, dữ liệu lớn")]
    index = MemoryIndex.from_units(rows, np.eye(2, dtype=np.float32), no_vector)
    ranked = index.lexical("cấp thoát nước K69 trí tuệ nhân tạo", 2)
    assert ranked[0][0] == "a" * 16


def test_context_is_neither_source_text_nor_part_of_the_unit_text():
    row = unit("a", "088831 – 2 Trí tuệ nhân tạo", "Thuộc chương trình Cấp thoát nước K69.")
    assert "Cấp thoát nước" not in source_text(row) and "Cấp thoát nước" not in row.text


def test_document_embedding_reads_context_then_text():
    assert builder.embed_text(unit("a", "X", "Ngữ cảnh.")) == "Ngữ cảnh.\nX"
    assert builder.embed_text(unit("a", "X")) == "X"
