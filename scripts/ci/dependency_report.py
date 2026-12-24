"""What the application is built from: a CycloneDX list of every locked package, their known vulnerabilities and their licences.

  python scripts/ci/dependency_report.py --sbom OUT.json              no network
  python scripts/ci/dependency_report.py --vulnerabilities            asks osv.dev, with package names and versions only
  python scripts/ci/dependency_report.py --licences                   reads the installed Python packages

--vulnerabilities fails on a known vulnerability of high or critical severity, and on one whose severity is not stated, unless
scripts/ci/accepted_dependencies.toml accepts it with a reason and a last day. --licences fails on a licence that would put
conditions on our own code (GPL, AGPL, SSPL) unless it is accepted there."""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACCEPTED = ROOT / "scripts/ci/accepted_dependencies.toml"
PIP_LOCKS = ("infra/cloud/asr-requirements.lock.txt",)
OSV = "https://api.osv.dev/v1/"
RESTRICTIVE = re.compile(r"\b(?:A?GPL|SSPL|GNU (?:Affero )?General Public)", re.I)


def python_packages(root: Path = ROOT) -> list[dict]:
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    found = {(p["name"], p["version"]): [f["hash"].removeprefix("sha256:") for f in p.get("wheels", []) + ([p["sdist"]] if "sdist" in p else [])
                                         if f.get("hash", "").startswith("sha256:")]
             for p in lock["package"] if "registry" in p.get("source", {})}
    for name in PIP_LOCKS:
        for package, version in re.findall(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", (root / name).read_text(encoding="utf-8"), re.M):
            found.setdefault((re.sub(r"[-_.]+", "-", package).lower(), version), [])
    return [{"ecosystem": "PyPI", "name": n, "version": v, "purl": f"pkg:pypi/{n}@{v}", "hashes": [{"alg": "SHA-256", "content": h} for h in hashes]}
            for (n, v), hashes in sorted(found.items())]


def web_packages(root: Path = ROOT) -> list[dict]:
    text = (root / "pnpm-lock.yaml").read_text(encoding="utf-8")
    section = text[text.index("\npackages:\n"):text.index("\nsnapshots:\n")]
    out = []
    for name, version, body in re.findall(r"^  '?(@?[^@'\s]+)@([^:'\s]+)'?:\n((?:    .*\n)*)", section, re.M):
        digest = re.search(r"integrity: sha512-([A-Za-z0-9+/=]+)", body)
        out.append({"ecosystem": "npm", "name": name, "version": version, "purl": f"pkg:npm/{name.replace('@', '%40')}@{version}",
                    "hashes": [{"alg": "SHA-512", "content": base64.b64decode(digest[1]).hex()}] if digest else []})
    return sorted(out, key=lambda p: p["purl"])


def sbom(packages: list[dict]) -> dict:
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "metadata": {"component": {"type": "application", "name": "campus247"}},
            "components": [{"type": "library", "bom-ref": p["purl"], "name": p["name"], "version": p["version"], "purl": p["purl"],
                            **({"hashes": p["hashes"]} if p["hashes"] else {})} for p in packages]}


def ask(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(OSV + path, data=json.dumps(body).encode() if body else None, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return json.load(reply)


def severity(record: dict) -> str:
    """HIGH, CRITICAL, MODERATE, LOW or UNKNOWN, as the advisory database states it."""
    stated = str(record.get("database_specific", {}).get("severity", "")).upper()
    return {"MEDIUM": "MODERATE"}.get(stated, stated) or "UNKNOWN"


def vulnerabilities(packages: list[dict]) -> list[dict]:
    hits: dict[str, set[str]] = {}
    for start in range(0, len(packages), 500):
        part = packages[start:start + 500]
        answer = ask("querybatch", {"queries": [{"package": {"name": p["name"], "ecosystem": p["ecosystem"]}, "version": p["version"]} for p in part]})
        for package, result in zip(part, answer["results"], strict=True):
            for found in result.get("vulns", []):
                hits.setdefault(found["id"], set()).add(package["purl"])
    with ThreadPoolExecutor(8) as pool:
        records = list(pool.map(lambda i: ask("vulns/" + i), hits))
    # The same defect may be listed under several names (GHSA, PYSEC): one row, with the highest severity stated.
    order = ["UNKNOWN", "LOW", "MODERATE", "HIGH", "CRITICAL"]
    rows: list[dict] = []
    for record in records:
        if record.get("withdrawn"):
            continue
        names = {record["id"], *record.get("aliases", [])}
        same = next((r for r in rows if r["ids"] & names), None)
        if same is None:
            rows.append({"ids": names, "severity": severity(record), "packages": hits[record["id"]], "summary": record.get("summary", "")[:120]})
        else:
            same["ids"] |= names
            same["packages"] = same["packages"] | hits[record["id"]]
            same["severity"] = max(same["severity"], severity(record), key=lambda s: order.index(s) if s in order else 0)
    return rows


def accepted(kind: str, today: date) -> dict[str, dict]:
    rows = tomllib.loads(ACCEPTED.read_text(encoding="utf-8")).get(kind, []) if ACCEPTED.is_file() else []
    return {row["id"]: row for row in rows if row["until"] >= today}


def refused_vulnerabilities(rows: list[dict], allowed: dict[str, dict]) -> list[dict]:
    return [r for r in rows if r["severity"] not in {"LOW", "MODERATE"} and not r["ids"] & set(allowed)]


def licences() -> dict[str, str]:
    out = {}
    for package in metadata.distributions():
        about = package.metadata
        stated = about.get("License-Expression") or "; ".join(c.split("::")[-1].strip() for c in about.get_all("Classifier") or [] if c.startswith("License ::"))
        out[f'{about["Name"]} {package.version}'] = stated or (about.get("License") or "").split("\n")[0][:80] or "not stated"
    return dict(sorted(out.items(), key=lambda item: item[0].lower()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sbom", type=Path)
    parser.add_argument("--vulnerabilities", action="store_true")
    parser.add_argument("--licences", action="store_true")
    args = parser.parse_args()
    packages, failed, today = python_packages() + web_packages(), False, date.today()
    if args.sbom:
        args.sbom.parent.mkdir(parents=True, exist_ok=True)
        args.sbom.write_text(json.dumps(sbom(packages), indent=1), encoding="utf-8")
        print(f"{len(packages)} packages -> {args.sbom}")
    if args.vulnerabilities:
        rows = vulnerabilities(packages)
        refused = refused_vulnerabilities(rows, accepted("vulnerability", today))
        for row in sorted(rows, key=lambda r: r["severity"]):
            print("REFUSED " if row in refused else "known   ", row["severity"], ",".join(sorted(row["ids"])), *sorted(row["packages"]), "-", row["summary"])
        print(f"{len(packages)} packages, {len(rows)} known vulnerabilities, {len(refused)} refused")
        failed = failed or bool(refused)
    if args.licences:
        allowed = accepted("licence", today)
        found = licences()
        refused = {name: licence for name, licence in found.items()
                   if RESTRICTIVE.search(licence) and "Lesser" not in licence and "LGPL" not in licence and name.split(" ")[0] not in allowed}
        for name, licence in refused.items():
            print("REFUSED ", name, licence)
        print(f"{len(found)} installed packages, {sum(v == 'not stated' for v in found.values())} without a stated licence, {len(refused)} refused")
        failed = failed or bool(refused)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
