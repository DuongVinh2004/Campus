"""F3.3/F3.4: snapshots, analysis report with dependencies, HTTP access control."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import person, sid  # noqa: E402

from campus247.application.policy_impact.service import ImpactService, SnapshotStore  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402
from campus247.presentation.campus_ops import register_ops_errors  # noqa: E402
from campus247.presentation.policy_impact import create_policy_impact_router  # noqa: E402


def row(uid, text, path="Điều 1 > Khoản 1", family="quy_che", version="v1"):
    return {"unit_id": uid, "document_id": "d1", "version_id": version, "doc_family": family, "doc_title": "Quy chế", "path": path, "text": text,
            "scope": {}, "effective_from": None, "effective_until": None}


def make(tmp_path):
    state = {"release": "r1", "rows": [row("a", "Sinh viên nghỉ quá 20% bị điểm F."), row("b", "Học phí nộp trước ngày 15/12/2026.", "Điều 2 > Khoản 1", "hoc_phi")]}
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    (eval_dir / "set.jsonl").write_text(json.dumps({"id": "case-1", "gold_unit_ids": ["a"]}) + "\n" + json.dumps({"id": "case-2", "gold_unit_ids": ["zzz"]}) + "\n", encoding="utf-8")
    svc = ImpactService(SnapshotStore(tmp_path / "snap"), lambda: iter(state["rows"]), lambda: state["release"], report_dir=tmp_path / "rep",
        rules_citing=lambda ids: [{"rule_id": "attendance-requirement", "version": 1, "status": "PUBLISHED", "units": sorted(ids & {"a"})}] if ids & {"a"} else [],
        eval_dir=eval_dir, facts=lambda: [])
    return svc, state


def test_first_release_is_baseline_then_second_lists_changes_and_dependants(tmp_path):
    svc, state = make(tmp_path)
    first = svc.on_new_release()
    assert first["status"] == "BASELINE_ONLY" and svc.snapshots.has("r1")
    assert svc.on_new_release()["status"] == "BASELINE_ONLY"  # same release again: nothing new to compare, no crash
    state["release"] = "r2"
    state["rows"] = [row("a2", "Sinh viên nghỉ quá 30% bị điểm F."), state["rows"][1]]
    result = svc.on_new_release()
    assert result["status"] == "ANALYZED" and result["summary"]["by_status"]["MODIFIED"] == 1
    rep = svc.report("r2")
    [item] = rep["items"]
    assert item["severity"] == "HIGH" and "NUMERIC" in item["labels"] and item["numeric"] == [{"old": "20", "new": "30"}]
    assert rep["dependencies"]["rules"] == [{"rule_id": "attendance-requirement", "version": 1, "status": "PUBLISHED", "units": ["a"]}]
    assert [c["case_id"] for c in rep["dependencies"]["eval_cases"]] == ["case-1"]
    # the report holds counts and unit ids only
    assert "inputs" not in json.dumps(rep) and "subject" not in json.dumps(rep)


def test_snapshot_is_atomic_and_pruned_but_protected_ones_stay(tmp_path):
    store = SnapshotStore(tmp_path / "s")
    for i in range(5):
        store.save(f"r{i}", [row(f"u{i}", "x" * 30)])
    assert not list((tmp_path / "s").glob("*.tmp"))
    assert store.prune(keep=2, protected={"r0"}) == ["r1", "r2"]
    assert set(store.releases()) == {"r0", "r3", "r4"}
    assert store.load("r3")[0].unit_id == "u3"


def test_a_release_that_runs_again_after_a_rollback_is_what_the_next_one_is_compared_with(tmp_path):
    import os
    svc, state = make(tmp_path)
    old = state["rows"]
    svc.on_new_release()
    state.update(release="r2", rows=[row("a2", "Sinh viên nghỉ quá 30% bị điểm F."), old[1]])
    svc.on_new_release()
    for i, release in enumerate(("r1", "r2")):
        os.utime(svc.snapshots._path(release), (1_700_000_000 + i, 1_700_000_000 + i))
    state.update(release="r1", rows=old)
    assert svc.on_new_release()["status"] == "ANALYZED" and svc.report()["old_release"] == "r2"
    state.update(release="r3", rows=[row("a3", "Sinh viên nghỉ quá 25% bị điểm F."), old[1]])
    svc.on_new_release()
    assert svc.report("r3")["old_release"] == "r1"
    [item] = svc.report("r3")["items"]
    assert item["numeric"] == [{"old": "20", "new": "25"}]


def test_a_comparison_on_request_leaves_the_report_of_the_release_alone(tmp_path):
    svc, state = make(tmp_path)
    svc.on_new_release()
    state.update(release="r2", rows=[row("a2", "Sinh viên nghỉ quá 30% bị điểm F."), state["rows"][1]])
    svc.on_new_release()
    admin = client(svc, person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN))
    ask = lambda **body: admin.post("/v1/policy-impact/analyze", json=body)  # noqa: E731
    assert ask().json()["old_release"] == "r1" and ask(old_release="r2", new_release="r1").json()["status"] == "ANALYZED"
    assert ask(old_release="r2").status_code == 422 and ask(old_release="nope").status_code == 404
    for bad in ("../r1", "r1.jsonl", "x" * 300, "\x00", ""):
        assert ask(old_release="r1", new_release=bad or "?/").status_code == 404
        assert ask(old_release=bad).status_code == 404
        assert admin.get("/v1/policy-impact/report", params={"release": bad or "?/"}).status_code == 404
    kept = svc.report("r2")
    assert kept["status"] == "ANALYZED" and kept["old_release"] == "r1" and len(kept["items"]) == 1
    assert not (tmp_path / "rep" / "impact-r1.json").read_text(encoding="utf-8").count("ANALYZED")


def test_conflicts_look_at_what_is_in_force_and_name_the_documents(tmp_path):
    svc, state = make(tmp_path)
    fact = lambda uid, value: {"fact_id": uid, "kind": "fee", "subject": "Lệ phí thi", "value": value, "unit_id": uid, "quote": value, "scope": {}}  # noqa: E731
    assert svc.conflicts() == {"count": 0, "facts": 0, "items": []}
    svc.facts = lambda: [fact("a", "10.000 đồng"), fact("b", "20.000 đồng")]
    found = svc.conflicts()
    assert found["count"] == 1 and found["facts"] == 2
    assert found["items"][0]["a"]["doc_title"] == "Quy chế" and found["items"][0]["b"]["path"] == "Điều 2 > Khoản 1"
    # The first text ended when the second one took effect: one rule after the other, not two that disagree.
    state["rows"][0]["effective_until"] = state["rows"][1]["effective_from"] = "2026-08-01T00:00:00+00:00"
    assert svc.conflicts()["count"] == 0


def client(svc, who):
    app = FastAPI()
    register_ops_errors(app)
    app.include_router(create_policy_impact_router(svc))

    @app.middleware("http")
    async def ident(request, call_next):
        request.state.identity = who
        return await call_next(request)
    return TestClient(app)


def test_http_is_admin_only(tmp_path):
    svc, _ = make(tmp_path)
    assert client(svc, person(sid(1), IdentityRole.STUDENT)).get("/v1/policy-impact/releases").status_code == 403
    assert client(svc, person(sid(1), IdentityRole.STUDENT)).get("/v1/policy-conflicts").status_code == 403
    admin = client(svc, person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN))
    assert admin.post("/v1/policy-impact/snapshot").json()["status"] == "BASELINE_ONLY"
    assert admin.get("/v1/policy-impact/releases").json()["releases"] == ["r1"]
    assert admin.get("/v1/policy-impact/report").json()["status"] == "BASELINE_ONLY"
    assert admin.get("/v1/policy-impact/report?release=nope").status_code == 404
    assert admin.get("/v1/policy-conflicts").json()["count"] == 0


def test_announcement_draft_quotes_the_new_wording_and_never_sends(tmp_path):
    import pytest
    from campus247.ports.campus_ops import OpsError
    svc, state = make(tmp_path)
    svc.on_new_release()
    with pytest.raises(OpsError) as baseline:
        svc.announcement_draft("r1", ["a"], lambda data: {"id": "x"})
    assert baseline.value.code == "IMPACT_NOT_ANALYZED"
    state["release"] = "r2"
    state["rows"] = [row("a2", "Sinh viên nghỉ quá 30% bị điểm F."), state["rows"][1]]
    svc.on_new_release()
    made = []
    out = svc.announcement_draft("r2", ["a2"], lambda data: made.append(data) or {"id": "ann-1"})
    assert out == {"announcement_id": "ann-1", "changes": 1, "warnings": ["AUDIENCE_UNRESOLVED"]}
    [data] = made
    assert data["title"] == "Thay đổi quy định về Quy chế"
    assert "“Sinh viên nghỉ quá 30% bị điểm F.”" in data["body"] and "Số liệu: 20 → 30" in data["body"]
    assert data["audience"] == {"groups": [{"roles": ["STUDENT"]}]} and "publish_at" not in data  # a draft for the author to edit
    for bad in ([], ["not-in-report"], [f"u{i}" for i in range(11)]):
        with pytest.raises(OpsError) as caught:
            svc.announcement_draft("r2", bad, lambda data: {"id": "x"})
        assert caught.value.code == "IMPACT_DRAFT_INVALID"


def test_announcement_draft_over_http_is_admin_only_and_uses_the_author(tmp_path):
    svc, state = make(tmp_path)
    svc.on_new_release()
    state["release"] = "r2"
    state["rows"] = [row("a2", "Sinh viên nghỉ quá 30% bị điểm F."), state["rows"][1]]
    svc.on_new_release()

    class Announcements:
        authors = []

        def create_draft(self, actor, data):
            self.authors.append(actor.subject_id)
            return {"id": "ann-9", "row_version": 1}

    who = {"actor": person(sid(1), IdentityRole.KNOWLEDGE_ADMIN)}
    app = FastAPI()
    register_ops_errors(app)

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.identity = who["actor"]
        return await call_next(request)

    app.include_router(create_policy_impact_router(svc, Announcements()))
    client = TestClient(app)
    ok = client.post("/v1/policy-impact/announcement-draft", json={"release": "r2", "unit_ids": ["a2"]})
    assert ok.status_code == 201 and ok.json()["announcement_id"] == "ann-9" and Announcements.authors == [sid(1)]
    who["actor"] = person(sid(2), IdentityRole.STUDENT)
    assert client.post("/v1/policy-impact/announcement-draft", json={"release": "r2", "unit_ids": ["a2"]}).status_code == 403


def test_a_snapshot_is_unpacked_once_until_its_file_changes(tmp_path, monkeypatch):
    # The daily nudges read the same two snapshots on every request; unpacking them each time cost ~1 s CPU under load.
    import gzip as gzip_module
    from campus247.application.policy_impact import service as service_module
    store = service_module.SnapshotStore(tmp_path)
    row = {"unit_id": "u1", "document_id": "d1", "version_id": "v1", "doc_title": "Quy chế", "path": "Điều 1", "text": "A"}
    store.save("r1", [row])
    opened = []
    real_open = gzip_module.open
    monkeypatch.setattr(service_module.gzip, "open", lambda *a, **k: (opened.append(1), real_open(*a, **k))[1])
    first = store.load("r1")
    first.clear()  # a caller changing its list does not change the next answer
    assert [u.text for u in store.load("r1")] == ["A"] and len(opened) == 1
    store.save("r1", [dict(row, text="B is longer")])
    assert [u.text for u in store.load("r1")] == ["B is longer"] and len(opened) == 2
