"""The nightly check measures retrieval as production runs it: vocabulary of the served units, no rerank call."""
import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

from campus247.rag_v2.adapters.memory_index import MemoryIndex
from campus247.rag_v2.service import RagV2Service
from campus247.rag_v2.understanding.analyze import analyze
from campus247.rag_v2.vocabulary import Vocabulary

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"evals/runners/{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_nightly_run_asks_the_probe_for_the_production_configuration(tmp_path, monkeypatch):
    nightly = load("nightly_retrieval")
    seen = []

    def fake_run(command, **options):
        seen.extend(command)
        Path(command[command.index("--out") + 1]).write_text(json.dumps({}), encoding="utf-8")

    monkeypatch.setattr(nightly.subprocess, "run", fake_run)
    nightly.real_probe(tmp_path / "out.json", 5, "index")
    assert "--production" in seen


def test_the_recorded_numbers_say_which_configuration_they_measured():
    nightly = load("nightly_retrieval")
    output = {"summary": {"a|b": {"n": 2, "any_hit": 2, "fused_top8_hit": 2, "final_hit": 1}}, "configuration": "production"}
    assert nightly.metrics_from(output)["configuration"] == "production"


def test_production_mode_uses_the_service_retrieval_with_vocabulary_and_no_rerank(tmp_path, monkeypatch):
    probe = load("rag_v2_retrieval_probe")
    stages, reranked = [], []
    original = RagV2Service._retrieve_stage

    async def stage(self, u, history, index, reranker, restored):
        stages.append((self.vocabulary, u))
        return await original(self, u, history, index, reranker, restored)

    class Reranker:
        def __init__(self, **options):
            pass

        async def rerank(self, *args, **kwargs):
            reranked.append(args)
            return []

    from campus247.rag_v2.types import Scope, Unit

    unit = Unit(unit_id="u1", document_id="d1", version_id="v1", doc_title="Quy định ngành Kinh tế và Quản lý đô thị",
                text="Sinh viên ngành Kinh tế và Quản lý đô thị phải tích lũy 150 tín chỉ để tốt nghiệp.",
                chunk_ids=("c1",), scope=Scope(),
                doc_family="f", kind="clause", path="Điều 1", page=1)

    async def embed(text):
        return np.array([1.0, 0.0])

    def index(directory, embed_query):
        return MemoryIndex.from_units([unit], np.array([[1.0, 0.0]], dtype=np.float32), embed)

    question = "Ngành QLĐT cần bao nhiêu tín chỉ để tốt nghiệp?"
    cases = tmp_path / "cases.jsonl"
    cases.write_text(json.dumps({"case_id": "c", "split": "dev", "expected": "answer", "family": "f", "variant": "v",
                                 "question": question, "gold": [{"chunk_id": "c1"}]}, ensure_ascii=False), encoding="utf-8")
    written = {}
    import evals.runners.rag_v2_eval as evaluation
    monkeypatch.setattr(evaluation, "writable_path", lambda value: Path(value))
    monkeypatch.setattr(evaluation, "write_json", lambda path, value: written.update(value))
    monkeypatch.setattr(RagV2Service, "_retrieve_stage", stage)
    monkeypatch.setattr(probe, "MemoryIndex", index)
    monkeypatch.setattr(probe, "HTTPReranker", Reranker)
    monkeypatch.setattr(sys, "argv", ["probe", "--production", "--cases", str(cases), "--out", str(tmp_path / "out.json")])
    asyncio.run(probe.main())

    vocabulary = Vocabulary.from_units([unit])
    assert vocabulary.majors, "the fixture must name a major"
    assert [(v.majors, v.aliases) for v, _ in stages] == [(vocabulary.majors, vocabulary.aliases)]
    assert stages[0][1] == analyze(question, (), vocabulary) != analyze(question, ())
    assert not reranked
    assert written["rerank_mode"] == "disabled" and written["configuration"] == "production"
    totals = written["summary"]["f|v"]
    assert totals["final_hit"] == 1 and totals.get("rerank_fallback", 0) == 0
