"""The release runtime's lexical branch: BM25 over the folded lexemes, scope and filters still applied in SQL."""
import asyncio
from types import SimpleNamespace as NS

from campus247.application.knowledge import source_snapshot
from campus247.application.knowledge.platform_models import digest
from campus247.infrastructure.knowledge import runtime as module

QUESTION = "Điều kiện xét học bổng khuyến khích học tập"
IDS = ["00000000-0000-0000-0000-00000000000a", "00000000-0000-0000-0000-00000000000b",
       "00000000-0000-0000-0000-00000000000c"]


def chunk(identifier):
    text = "Synthetic contract chunk " + identifier
    return {"id": identifier, "document_version_id": "version", "processor_profile": "contract-fixture",
            "content_text": text, "content_checksum": digest(text.encode()), "index_text": text,
            "input_sha256": digest(text.encode())}


class Conn:
    def __init__(self, stats):
        self.stats, self.calls = stats, []

    async def fetch(self, sql, *values):
        self.calls.append((sql, values))
        if "token_count" in sql:
            return self.stats
        wanted = values[-1]
        return [chunk(identifier) for identifier in sorted(wanted)]  # SQL returns them in id order


def runtime(monkeypatch):
    async def version(*args):
        return {"metadata_sha256": "bound"}

    async def snapshot(*args):
        return None

    monkeypatch.setattr(module, "metadata_binding", lambda version: "bound")
    monkeypatch.setattr(source_snapshot, "read_snapshot", snapshot)
    value = module.KnowledgeReleaseRuntime(NS(repo=NS(tenant="test", campus="HUCE", version=version)), None, None,
                                           instance_id="test")
    value.compiler = NS(compile=lambda context: NS(values=["as-of", "HUCE", ["F"], ["P"], ["A"], False]))

    async def editions(*args):
        return None, {}

    value._edition_selection = editions
    return value


def test_rows_come_back_in_bm25_order_with_every_scope_filter_kept(monkeypatch):
    # "c" holds the rare term "khuyen"; "a" only repeats "hoc", which every chunk has.
    stats = [{"id": IDS[0], "token_count": 40, "term_counts": ["hoc:5"]},
             {"id": IDS[1], "token_count": 40, "term_counts": ["hoc:1"]},
             {"id": IDS[2], "token_count": 40, "term_counts": ["hoc:1", "khuyen:1"]}]
    conn = Conn(stats)
    rows = asyncio.run(runtime(monkeypatch)._rows(conn, QUESTION, None, "release", allowed_versions=["version"],
                                                  excluded_spans=["version:" + "0" * 64]))
    assert [row["id"] for row in rows] == [IDS[2], IDS[0], IDS[1]]
    (stats_sql, stats_values), (rows_sql, rows_values) = conn.calls
    assert stats_values[0] == module.normalized(QUESTION)
    for sql in (stats_sql, rows_sql):  # the same release relation, eligibility and filters in both reads
        assert module.RELATION in sql and "v.id=ANY($12::uuid[])" in sql and "content_checksum)=ANY($13::text[])" in sql
    assert stats_values == rows_values[:-1]
    assert rows_values[-1] == [IDS[2], IDS[0], IDS[1]] and "c.id=ANY($14::uuid[])" in rows_sql


def test_no_question_term_in_any_chunk_reads_no_rows(monkeypatch):
    conn = Conn([{"id": IDS[0], "token_count": 40, "term_counts": None}])
    assert asyncio.run(runtime(monkeypatch)._rows(conn, QUESTION, None, "release")) == []
    assert len(conn.calls) == 1


def test_term_counts_keep_a_lexeme_that_contains_a_colon():
    assert module.term_counts(["hoc:3", "https://huce.edu.vn:2"]) == {"hoc": 3, "https://huce.edu.vn": 2}
    assert module.term_counts(None) == {}
