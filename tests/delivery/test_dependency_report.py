"""The package list, and what the vulnerability check lets through (no network: the answers of osv.dev are written here)."""
import re
import sys
import tomllib
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ci"))
import dependency_report as report  # noqa: E402


def test_every_locked_package_is_on_the_list_with_its_hash():
    python, web = report.python_packages(), report.web_packages()
    locked = {(p["name"], p["version"]) for p in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"] if "registry" in p.get("source", {})}
    assert locked <= {(p["name"], p["version"]) for p in python}
    text = (ROOT / "pnpm-lock.yaml").read_text(encoding="utf-8")
    assert len(web) == len(re.findall(r"^    resolution: \{integrity:", text, re.M)) > 100
    assert all(p["hashes"] for p in web) and {"next", "react"} <= {p["name"] for p in web}
    listed = report.sbom(python + web)
    assert listed["bomFormat"] == "CycloneDX" and len({c["bom-ref"] for c in listed["components"]}) == len(listed["components"])


def answers(monkeypatch, records):
    def ask(path, body=None):
        if path == "querybatch":
            return {"results": [{"vulns": [{"id": r["id"]} for r in records]}] + [{} for _ in body["queries"][1:]]}
        return next(r for r in records if r["id"] == path.removeprefix("vulns/"))
    monkeypatch.setattr(report, "ask", ask)
    return report.vulnerabilities([{"ecosystem": "PyPI", "name": n, "version": "1", "purl": f"pkg:pypi/{n}@1"} for n in ("one", "two")])


@pytest.mark.parametrize("severity,refused", [("CRITICAL", True), ("HIGH", True), (None, True), ("MODERATE", False), ("LOW", False)])
def test_high_critical_and_unstated_severity_are_refused(monkeypatch, severity, refused):
    rows = answers(monkeypatch, [{"id": "GHSA-1", "database_specific": {"severity": severity} if severity else {}}])
    assert bool(report.refused_vulnerabilities(rows, {})) is refused
    assert report.refused_vulnerabilities(rows, {"GHSA-1": {}}) == []


def test_one_defect_under_two_names_is_one_row_with_the_severity_that_was_stated(monkeypatch):
    rows = answers(monkeypatch, [{"id": "PYSEC-9", "aliases": ["CVE-1"]}, {"id": "GHSA-2", "aliases": ["CVE-1"], "database_specific": {"severity": "HIGH"}},
                                 {"id": "GHSA-3", "withdrawn": "2026-01-01", "database_specific": {"severity": "CRITICAL"}}])
    assert [(r["severity"], r["packages"]) for r in rows] == [("HIGH", {"pkg:pypi/one@1"})]


def test_an_accepted_finding_has_a_reason_and_ends():
    raw = tomllib.loads(report.ACCEPTED.read_text(encoding="utf-8"))
    for row in raw.get("vulnerability", []) + raw.get("licence", []):
        assert row["reason"] and isinstance(row["until"], date)
    assert report.accepted("vulnerability", date(2099, 1, 1)) == {}
