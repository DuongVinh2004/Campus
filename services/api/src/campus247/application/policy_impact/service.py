"""F3: per-release unit snapshots, diff between two releases, dependency list, fact conflicts. No user data."""
from __future__ import annotations

import gzip
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

from campus247.domain.policy_impact.conflicts import find_fact_conflicts
from campus247.domain.policy_impact.diff import Unit, diff_releases, summarize
from campus247.ports.campus_ops import OpsError

MAX_ITEMS = 500
MAX_CONFLICTS = 200
RELEASE_ID = re.compile(r"[^/\\.:\x00]{1,120}")  # it becomes part of a file name
MAX_DRAFT_CHANGES = 10
QUOTE_CHARS = 400
_STATUS_WORD = {"ADDED": "bổ sung mới", "MODIFIED": "được sửa đổi", "REMOVED": "bị bãi bỏ", "MOVED": "được chuyển vị trí"}
KEEP_RELEASES = 20
_SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


class SnapshotStore:
    """`<dir>/<release_id>.jsonl.gz` written atomically (tmp, fsync, rename)."""

    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        # release id -> (file identity, units). The daily nudges read the same two snapshots on every request; unpacking
        # them each time took about a second of CPU under load (2026-12-16). A rewritten file has a new identity.
        self._loaded: dict[str, tuple[tuple[int, int, int], tuple[Unit, ...]]] = {}

    def _path(self, release_id: str) -> Path:
        if not RELEASE_ID.fullmatch(release_id or ""):
            raise ValueError("bad release id")
        return self.dir / f"{release_id}.jsonl.gz"

    def has(self, release_id: str) -> bool:
        return self._path(release_id).is_file()

    def save(self, release_id: str, rows: Iterable[dict]) -> int:
        target = self._path(release_id)
        tmp = target.with_suffix(f".{os.getpid()}.tmp")  # two API processes may meet a new release at the same moment
        n = 0
        with open(tmp, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb") as gz:
                for row in rows:
                    gz.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
                    n += 1
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, target)
        return n

    def load(self, release_id: str) -> list[Unit]:
        path = self._path(release_id)
        stat = path.stat()
        identity = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
        cached = self._loaded.get(release_id)
        if cached is not None and cached[0] == identity:
            return list(cached[1])
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            units = tuple(Unit.from_row(json.loads(line)) for line in fh)
        if len(self._loaded) >= 4 and release_id not in self._loaded:
            self._loaded.pop(next(iter(self._loaded)))
        self._loaded[release_id] = (identity, units)
        return list(units)

    def mark_running(self, release_id: str) -> None:
        """The order of the snapshots is the order in which releases ran: one that runs again after a rollback is the latest."""
        os.utime(self._path(release_id))

    def releases(self) -> list[str]:
        files = sorted(self.dir.glob("*.jsonl.gz"), key=lambda p: p.stat().st_mtime)
        return [p.name[: -len(".jsonl.gz")] for p in files]

    def prune(self, keep: int = KEEP_RELEASES, protected: Iterable[str] = ()) -> list[str]:
        protected = set(protected)
        ids = self.releases()
        drop = [r for r in ids[:-keep] if r not in protected] if len(ids) > keep else []
        for r in drop:
            self._path(r).unlink(missing_ok=True)
        return drop


class ImpactService:
    def __init__(self, snapshots: SnapshotStore, current_rows: Callable[[], Iterable[dict]], current_release: Callable[[], str | None],
                 *, report_dir: Path, rules_citing: Callable[[set[str]], list[dict]] | None = None, eval_dir: Path | None = None,
                 facts: Callable[[], list[dict]] | None = None):
        self.snapshots, self.current_rows, self.current_release = snapshots, current_rows, current_release
        self.report_dir = Path(report_dir)
        self.report_dir.mkdir(parents=True, exist_ok=True)
        self.rules_citing = rules_citing or (lambda ids: [])
        self.eval_dir, self.facts = eval_dir, facts or (lambda: [])

    def snapshot_current(self) -> dict:
        release = self.current_release()
        if not release:
            raise OpsError(409, "IMPACT_NO_RELEASE", "Chưa có release đang chạy.")
        if self.snapshots.has(release):
            self.snapshots.mark_running(release)
            return {"release_id": release, "created": False}
        rows = ({k: r.get(k) for k in ("unit_id", "document_id", "version_id", "doc_family", "doc_title", "path", "text", "scope",
                                        "effective_from", "effective_until")} for r in self.current_rows())
        n = self.snapshots.save(release, rows)
        return {"release_id": release, "created": True, "units": n}

    def _eval_cases(self, changed: set[str]) -> list[dict]:
        out: list = []
        if not self.eval_dir or not Path(self.eval_dir).is_dir():
            return out
        for path in sorted(Path(self.eval_dir).rglob("*.jsonl")):
            try:
                for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
                    if not line.strip():
                        continue
                    case = json.loads(line)
                    gold = set(case.get("gold_unit_ids") or ()) | set(case.get("gold_chunk_ids") or ())
                    if gold & changed:
                        out.append({"file": path.name, "line": i + 1, "case_id": case.get("id") or case.get("case_id")})
            except (OSError, ValueError):
                continue
        return out

    def _snapshot(self, release_id: str | None) -> bool:
        return RELEASE_ID.fullmatch(release_id or "") is not None and self.snapshots.has(release_id)

    def analyze(self, old_release: str | None, new_release: str | None = None) -> dict:
        """Compare two releases without touching the stored report: nudges and announcement drafts read that one, and it is
        always the running release against the one that ran before it."""
        new_release = new_release or self.current_release()
        if not self._snapshot(new_release):
            raise OpsError(404, "IMPACT_SNAPSHOT_MISSING", "Chưa có ảnh chụp của release mới.")
        if old_release is None:
            earlier = [r for r in self.snapshots.releases() if r != new_release]
            old_release = earlier[-1] if earlier else None
        elif old_release == new_release:
            raise OpsError(422, "IMPACT_SAME_RELEASE", "Chọn hai bản phát hành khác nhau để so sánh.")
        elif not self._snapshot(old_release):
            raise OpsError(404, "IMPACT_SNAPSHOT_MISSING", "Chưa có ảnh chụp của release cũ.")
        return self._compare(old_release, new_release)

    def _compare(self, old_release: str | None, new_release: str) -> dict:
        if old_release is None:
            return {"old_release": None, "new_release": new_release, "status": "BASELINE_ONLY", "summary": {}, "items": [], "dependencies": {}}
        changes = diff_releases(self.snapshots.load(old_release), self.snapshots.load(new_release))
        changed = [c for c in changes if c.status != "UNCHANGED"]
        items = sorted(changed, key=lambda c: (_SEVERITY_ORDER[c.severity], c.status, (c.new or c.old).path))
        touched = {u.unit_id for c in changed if c.severity != "LOW" for u in (c.old,) if u}
        rules = self.rules_citing(touched) if touched else []
        return {"old_release": old_release, "new_release": new_release, "status": "ANALYZED", "summary": summarize(changes),
            "truncated": len(items) > MAX_ITEMS, "items": [c.public() for c in items[:MAX_ITEMS]],
            "dependencies": {"rules": rules, "eval_cases": self._eval_cases(touched)}}

    def _save(self, report: dict) -> None:
        target = self.report_dir / f"impact-{report['new_release']}.json"
        tmp = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, target)

    def report(self, release_id: str | None = None) -> dict:
        release_id = release_id or self.current_release()
        missing = OpsError(404, "IMPACT_REPORT_MISSING", "Chưa có báo cáo tác động cho release này.")
        if not RELEASE_ID.fullmatch(release_id or ""):
            raise missing
        path = self.report_dir / f"impact-{release_id}.json"
        if not path.is_file():
            raise missing
        return json.loads(path.read_text(encoding="utf-8"))

    def releases(self) -> dict:
        return {"releases": self.snapshots.releases(), "current": self.current_release()}

    def conflicts(self) -> dict:
        """Facts that two sources in force at the same time state differently, each side with the document it comes from.
        `facts` says how many were compared: with none, an empty list means "nothing to compare", not "the sources agree"."""
        facts = self.facts()
        units = {r["unit_id"]: r for r in self.current_rows()} if facts else {}
        found = find_fact_conflicts(facts, {uid: {"from": u.get("effective_from"), "until": u.get("effective_until")} for uid, u in units.items()})

        def side(fact: dict) -> dict:
            unit = units.get(fact["unit_id"]) or {}
            return {**fact, "doc_title": unit.get("doc_title"), "path": unit.get("path")}

        return {"count": len(found), "facts": len(facts), "items": [{**c, "a": side(c["a"]), "b": side(c["b"])} for c in found[:MAX_CONFLICTS]]}

    def announcement_draft(self, release_id: str | None, unit_ids: list[str], create_draft: Callable[[dict], dict], *,
                           now: datetime | None = None) -> dict:
        """F3.8: an announcement DRAFT (never sent) listing the chosen changes of an analysed release, each with the new wording
        quoted verbatim from the release snapshot. The audience is not inferred from the text (§7.5 is not built): the draft is
        addressed to all students and the response says so, for the author to narrow before sending through the F1 flow."""
        report = self.report(release_id)
        if report.get("status") != "ANALYZED":
            raise OpsError(409, "IMPACT_NOT_ANALYZED", "Bản phát hành này chưa có so sánh với bản trước.")
        wanted = list(dict.fromkeys(u for u in unit_ids if isinstance(u, str)))
        if not 1 <= len(wanted) <= MAX_DRAFT_CHANGES:
            raise OpsError(422, "IMPACT_DRAFT_INVALID", f"Chọn từ 1 đến {MAX_DRAFT_CHANGES} thay đổi.")
        chosen = [c for c in report["items"] if (c.get("new_unit_id") or c.get("old_unit_id")) in wanted]
        if len(chosen) != len(wanted):
            raise OpsError(422, "IMPACT_DRAFT_INVALID", "Có thay đổi không thuộc báo cáo này.")
        if not self._snapshot(report["new_release"]):
            raise OpsError(409, "IMPACT_SNAPSHOT_MISSING", "Ảnh chụp của bản phát hành này đã được dọn, không trích được nội dung.")
        texts = {u.unit_id: u for u in self.snapshots.load(report["new_release"])}
        old_texts = {u.unit_id: u for u in self.snapshots.load(report["old_release"])} if self._snapshot(report.get("old_release")) else {}
        lines, titles = [], []
        for c in chosen:
            unit = texts.get(c.get("new_unit_id") or "") or old_texts.get(c.get("old_unit_id") or "")
            if unit and unit.doc_title not in titles:
                titles.append(unit.doc_title)
            lines.append(f"• {c['path']}: {_STATUS_WORD.get(c['status'], 'có thay đổi')}.")
            for n in c.get("numeric") or []:
                lines.append(f"  Số liệu: {n.get('old') or '—'} → {n.get('new') or '—'}.")
            if c["status"] != "REMOVED" and unit:
                quote = " ".join(unit.text.split())
                lines.append(f"  Nội dung mới: “{quote[:QUOTE_CHARS]}{'…' if len(quote) > QUOTE_CHARS else ''}”")
        subject = titles[0] if len(titles) == 1 else "quy định đào tạo"
        title = f"Thay đổi quy định về {subject}"[:200]
        body = ("Nhà trường thông báo các thay đổi trong văn bản quy định vừa được cập nhật:\n\n" + "\n".join(lines)
                + "\n\nSinh viên xem toàn văn tại nguồn chính thức và liên hệ phòng ban phụ trách khi cần.")[:10000]
        moment = now or datetime.now(timezone.utc)
        created = create_draft({"title": title, "body": body, "category": "ACADEMIC", "priority": "NORMAL",
                                "audience": {"groups": [{"roles": ["STUDENT"]}]}, "expires_at": (moment + timedelta(days=30)).isoformat()})
        return {"announcement_id": created["id"], "changes": len(chosen), "warnings": ["AUDIENCE_UNRESOLVED"]}

    def on_new_release(self) -> dict:
        """Snapshot the running release and analyse it against the release that ran before it."""
        before = self.snapshots.releases()
        snap = self.snapshot_current()
        previous = [r for r in before if r != snap["release_id"]]
        report = self._compare(previous[-1] if previous else None, snap["release_id"])
        self._save(report)
        protected = {r for r in (report.get("old_release"), report["new_release"]) if r}
        self.snapshots.prune(protected=protected)
        return {"snapshot": snap, "status": report["status"], "summary": report.get("summary", {})}
