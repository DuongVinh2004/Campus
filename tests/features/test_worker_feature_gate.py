"""F0.5: the ingestion worker (a separate process) reads the API's flag store, so knowledge.crawl and
knowledge.auto_publication switched off on the admin page stop the worker's ticks too."""
from __future__ import annotations

import sys
from pathlib import Path

from campus247.ports.identity import IdentityRole

from tests.features.test_feature_service import change, person

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))


def test_worker_sees_admin_switching_off_crawl_and_auto_publication(tmp_path, monkeypatch):
    import knowledge_platform as platform

    monkeypatch.delenv("CAMPUS247_FEATURES_OFF", raising=False)
    state = tmp_path / "state"
    worker = platform.worker_feature_service(state)
    assert worker.job_enabled("crawl") and worker.job_enabled("auto_publication")

    api = platform.worker_feature_service(state)  # stands in for the API process: same file, own instance
    admin = person(IdentityRole.KNOWLEDGE_ADMIN)
    change(api, admin, "knowledge.crawl", False, idem="crawl-off")
    change(api, admin, "knowledge.auto_publication", False, idem="auto-off")

    fresh = platform.worker_feature_service(state)
    assert not fresh.job_enabled("crawl") and not fresh.job_enabled("auto_publication")
