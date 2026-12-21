"""LEARNING_SYNC (plan §5 step 3): the learning area follows the finalized timetable.

For a finalized term (or one section of it) the job makes the learning store hold one term, one course per course
code, one offering per section, its lecturer and active students as members, and one session per future dated
session, by calling LearningService in-process exactly as the admin pages do: preview, then confirm with the preview's
token and an idempotency key. The caller is the internal identity ``training-sync`` (role SYSTEM_ADMIN, a fixed
session id because learning previews are bound to the session), so the learning audit names it.

No duplicates, three ways:
1. trn_learning_links remembers what was created or matched (TERM, COURSE, OFFERING by section id, MEMBER,
   SESSION by meeting key) and trn_sections.learning_offering_id the offering;
2. before creating, the learning store is searched by natural key (course code; term + course + section code;
   offering + subject; offering + start time), which covers "created but the link was not saved";
3. every command carries an idempotency key derived from what it does, so a retried command returns the first result.

Only future sessions are created or changed: what already happened stays as it is. A cancelled occurrence has no
delete in the learning store; its session is renamed "Nghỉ — ..." with the reason. A withdrawn or cancelled student
and a replaced lecturer become INACTIVE members; members added by hand are never touched.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from campus247.application.training.reads import load_snapshot
from campus247.domain.learning import LearningError
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import snapshot_sessions
from campus247.ports.campus_ops import CampusOpsStorePort, uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

TRAINING_SYNC_SUBJECT = "01940000-0000-7000-8000-00000000c247"  # fixed internal id; no login reaches it
TRAINING_SYNC_SESSION = "training-sync"
PREVIEWED = frozenset({"term-create", "course-create", "offering-create", "member-create", "member-update"})
KIND_LABEL = {"LT": "Lý thuyết", "TH": "Thực hành", "TN": "Thí nghiệm"}
SKIPPABLE = frozenset({"UNKNOWN_ACTOR", "INVALID_ROLE"})  # a person missing from the learning directory: reported, not retried


def sync_identity(tenant_id: str | None, now: datetime) -> IdentityContext:
    return IdentityContext(TRAINING_SYNC_SUBJECT, "internal:training-sync", "campus247-internal", (IdentityRole.SYSTEM_ADMIN,),
                           "Đồng bộ lịch (training-sync)", now, now + timedelta(minutes=15), tenant_id=tenant_id,
                           session_id=TRAINING_SYNC_SESSION)


def _z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S") + "Z"


def _moment(text: Any) -> datetime | None:
    if not text:
        return None
    value = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return list(value.get("items") or [])
    return list(value or [])


class LearningSync:
    def __init__(self, store: CampusOpsStorePort, learning: Any, *, tenant_id: str | None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.store, self.learning, self.tenant_id, self.clock = store, learning, tenant_id, clock

    # -------------------------------------------------------------------------------------------- links
    def _link(self, kind: str, key: str) -> str | None:
        row = self.store.one("SELECT learning_id FROM trn_learning_links WHERE kind=? AND key=? AND deleted_at IS NULL", (kind, key))
        return row["learning_id"] if row else None

    def _links(self, kind: str, prefixes: Sequence[str]) -> dict[str, str]:
        out = {}
        for prefix in prefixes:
            for r in self.store.query("SELECT key, learning_id FROM trn_learning_links WHERE kind=? AND key LIKE ? AND deleted_at IS NULL",
                                      (kind, prefix + "%")):
                out[r["key"]] = r["learning_id"]
        return out

    def _save(self, kind: str, key: str, learning_id: str, fingerprint: str = "") -> None:
        stamp = self.clock().astimezone(UTC).isoformat(timespec="seconds")
        with self.store.tx() as c:
            updated = c.execute("""UPDATE trn_learning_links SET learning_id=?, fingerprint=?, updated_at=?, revision=revision+1
                                   WHERE kind=? AND key=? AND deleted_at IS NULL""", (learning_id, fingerprint, stamp, kind, key)).rowcount
            if not updated:
                c.execute("""INSERT INTO trn_learning_links(id,kind,key,learning_id,fingerprint,created_at,updated_at,revision,source)
                             VALUES(?,?,?,?,?,?,?,1,'TRAINING_OFFICE')""", (uuid7(), kind, key, learning_id, fingerprint, stamp, stamp))
            if kind == "OFFERING":
                c.execute("UPDATE trn_sections SET learning_offering_id=?, updated_at=? WHERE id=? AND learning_offering_id IS NOT ?",
                          (learning_id, stamp, key, learning_id))

    # ------------------------------------------------------------------------------------------ learning
    def actor(self) -> IdentityContext:
        return sync_identity(self.tenant_id, datetime.now(UTC))

    async def _query(self, kind: str, target: str | None = None) -> list[dict[str, Any]]:
        return _items(await self.learning.query(self.actor(), kind, target))

    async def _do(self, action: str, target: str | None, payload: Mapping[str, Any]) -> dict[str, Any]:
        actor = self.actor()
        key = "trn-" + hashlib.sha256(json.dumps([action, target, dict(payload)], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:48]
        body = dict(payload)
        if action in PREVIEWED:
            preview = await self.learning.preview(actor, action, target, dict(payload))
            body |= {"preview_id": preview["preview_id"], "confirmation_token": preview["confirmation_token"]}
        return await self.learning.command(actor, action, target, body, key=key)

    # ------------------------------------------------------------------------------------------------ run
    async def run(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """One LEARNING_SYNC job: {"term_id"} or {"term_id", "section_id"}. Raises to have the job retried."""
        term_id, only = payload["term_id"], payload.get("section_id")
        snapshot = await asyncio.to_thread(load_snapshot, self.store, [term_id])
        term = next((t for t in snapshot.terms if t.id == term_id), None)
        counts: dict[str, Any] = {"created": 0, "updated": 0, "linked": 0, "deactivated": 0, "unchanged": 0, "skipped": []}
        if term is None or term.status != "FINALIZED":
            return {**counts, "not_finalized": True}
        term_lid = await self._term(term, counts)
        by_section = snapshot_sessions(snapshot)
        meetings: dict[str, list] = {}
        for m in snapshot.meetings:
            meetings.setdefault(m.section_id, []).append(m)
        enrolments: dict[str, list] = {}
        for e in snapshot.enrolments:
            enrolments.setdefault(e.section_id, []).append(e)
        for section in snapshot.sections:
            if section.status == "CANCELLED" or (only and section.id != only):
                continue
            course = snapshot.courses[section.course_code]
            course_lid = await self._course(course.code, course.name, counts)
            offering = await self._offering(section, term_lid, course_lid, course.name, counts)
            await self._members(section, offering, enrolments.get(section.id, []), counts)
            await self._sessions(section, offering, course.name, by_section.get(section.id, []), meetings.get(section.id, []), counts)
        return counts

    async def _term(self, term, counts) -> str:
        found = self._link("TERM", term.id)
        if found:
            return found
        name = term.name or term.code
        match = next((t for t in await self._query("terms") if t.get("name") == name and str(t.get("start_date")) == term.starts_on.isoformat()), None)
        if match is None:
            match = await self._do("term-create", None, {"name": name, "start_date": term.starts_on.isoformat(),
                                                         "end_date": term.ends_on.isoformat(), "timezone": "Asia/Bangkok"})
            counts["created"] += 1
        else:
            counts["linked"] += 1
        self._save("TERM", term.id, match["id"])
        return match["id"]

    async def _course(self, code: str, name: str, counts) -> str:
        found = self._link("COURSE", code)
        if found:
            return found
        match = next((c for c in await self._query("courses") if c.get("code") == code), None)
        if match is None:
            match = await self._do("course-create", None, {"code": code, "name": name})
            counts["created"] += 1
        else:
            counts["linked"] += 1
        self._save("COURSE", code, match["id"])
        return match["id"]

    async def _offering(self, section, term_lid: str, course_lid: str, course_name: str, counts) -> str:
        found = self._link("OFFERING", section.id)
        if found:
            return found
        match = next((o for o in await self._query("admin_offerings") if o.get("term_id") == term_lid and o.get("course_id") == course_lid
                      and o.get("section_code") == section.section_code), None)
        if match is None:
            match = await self._do("offering-create", None, {"course_id": course_lid, "term_id": term_lid, "section_code": section.section_code,
                                                             "title": f"{course_name} — {section.label}"})
            counts["created"] += 1
        else:
            counts["linked"] += 1
        self._save("OFFERING", section.id, match["id"])
        return match["id"]

    async def _members(self, section, offering: str, enrolments, counts) -> None:
        wanted: dict[str, str] = {}
        if section.lecturer_subject_id:
            wanted[section.lecturer_subject_id] = "INSTRUCTOR"
        gone: set[str] = set()
        for e in enrolments:
            if not e.subject_id:
                continue
            if e.status == "ACTIVE":
                wanted.setdefault(e.subject_id, "STUDENT")
            else:
                gone.add(e.subject_id)
        current = {m["actor_subject_id"]: m for m in await self._query("members", offering)}
        ours = self._links("MEMBER", [section.id + ":"])
        for subject, role in sorted(wanted.items()):
            row = current.get(subject)
            key = f"{section.id}:{subject}"
            if row is None:
                try:
                    row = await self._do("member-create", offering, {"actor_subject_id": subject, "role": role})
                except LearningError as error:
                    if error.code not in SKIPPABLE:
                        raise
                    counts["skipped"].append({"section_id": section.id, "subject_id": subject, "code": error.code})
                    continue
                counts["created"] += 1
            elif row.get("status") != "ACTIVE":
                row = await self._do("member-update", row["id"], {"status": "ACTIVE", "revision": row["revision"]})
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1
            if key not in ours:
                self._save("MEMBER", key, row["id"])
        for subject, row in current.items():
            if subject in wanted or row.get("status") != "ACTIVE":
                continue
            # a withdrawn or cancelled student; a lecturer this job had added and who no longer teaches the section
            if (row.get("role") == "STUDENT" and subject in gone) or f"{section.id}:{subject}" in ours:
                await self._do("member-update", row["id"], {"status": "INACTIVE", "revision": row["revision"]})
                counts["deactivated"] += 1

    @staticmethod
    def _session_text(course_name: str, s) -> tuple[str, str]:
        local_start, local_end = s.starts_at.astimezone(ICT), s.ends_at.astimezone(ICT)
        return (f"{course_name} — {KIND_LABEL.get(s.kind, s.kind)} {s.day:%d/%m/%Y}",
                f"{local_start:%H:%M}–{local_end:%H:%M}, phòng {s.room_code} (theo thời khóa biểu đã chốt).")

    async def _sessions(self, section, offering: str, course_name: str, planned, meetings, counts) -> None:
        now = self.clock()
        current = {r["id"]: r for r in await self._query("sessions", offering)}
        links = self._links("SESSION", [m.id + ":" for m in meetings])
        claimed = set(links.values())
        wanted = {s.meeting_key: s for s in planned}
        for key, s in sorted(wanted.items(), key=lambda kv: kv[1].starts_at):
            if s.starts_at <= now:
                continue  # what already happened is not rewritten
            title, description = self._session_text(course_name, s)
            linked = links.get(key)
            row = current.get(linked) if linked else None
            if row is None:
                row = next((r for r in current.values() if r["id"] not in claimed and _moment(r.get("starts_at")) == s.starts_at), None)
                if row is not None:
                    claimed.add(row["id"])
                    self._save("SESSION", key, row["id"])
                    counts["linked"] += 1
            if row is None:
                row = await self._do("session-create", offering, {"title": title, "description": description, "starts_at": _z(s.starts_at)})
                current[row["id"]] = row
                claimed.add(row["id"])
                self._save("SESSION", key, row["id"])
                counts["created"] += 1
                continue
            if _moment(row.get("starts_at")) != s.starts_at or row.get("title") != title or row.get("description") != description:
                await self._do("session-update", row["id"], {"title": title, "description": description, "starts_at": _z(s.starts_at),
                                                             "revision": row["revision"]})
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1
        reasons = {m.key(c.week): c.reason for m in meetings for c in m.changes if c.cancelled}
        for key, learning_id in links.items():
            row = current.get(learning_id)
            if key in wanted or row is None or (_moment(row.get("starts_at")) or now) <= now:
                continue
            title = row["title"] if str(row.get("title", "")).startswith("Nghỉ — ") else "Nghỉ — " + str(row.get("title", ""))
            description = f"Buổi này được hủy theo điều chỉnh của Phòng Đào tạo. Lý do: {reasons.get(key) or 'không ghi'}."
            if row.get("title") != title or row.get("description") != description:
                await self._do("session-update", learning_id, {"title": title, "description": description, "revision": row["revision"]})
                counts["updated"] += 1

    # ------------------------------------------------------------------------------- link existing (import)
    async def link_existing(self, term_ids: Sequence[str]) -> dict[str, Any]:
        """Plan §8.1 step 5: attach learning offerings and sessions that already exist (the demo seed) to sections and
        meeting keys, so the next sync creates nothing twice. Offerings match on course code and section code (or the
        section's administrative class); sessions on offering, date and start time. Nothing in the learning store
        changes; what does not match goes into the receipt."""
        snapshot = await asyncio.to_thread(load_snapshot, self.store, list(term_ids))
        courses = {c["id"]: c for c in await self._query("courses")}
        offerings = await self._query("admin_offerings")
        sessions_of = snapshot_sessions(snapshot)
        receipt: dict[str, Any] = {"offerings_linked": 0, "sessions_linked": 0, "unmatched_sections": [], "unmatched_learning_sessions": [],
                                   "unmatched_timetable_sessions": 0, "learning_offerings_unused": []}
        used: set[str] = set()
        for section in snapshot.sections:
            if section.status == "CANCELLED":
                continue
            names = {section.section_code, *section.target_classes}
            match = next((o for o in offerings if o["id"] not in used and courses.get(o.get("course_id"), {}).get("code") == section.course_code
                          and o.get("section_code") in names), None)
            if match is None:
                receipt["unmatched_sections"].append(section.section_code)
                continue
            used.add(match["id"])
            self._save("OFFERING", section.id, match["id"])
            self._save("COURSE", section.course_code, match["course_id"])
            if not self._link("TERM", section.term_id):
                self._save("TERM", section.term_id, match["term_id"])
            receipt["offerings_linked"] += 1
            existing = await self._query("sessions", match["id"])
            free = {r["id"]: r for r in existing}
            for s in sessions_of.get(section.id, []):
                hit = next((r for r in free.values() if _moment(r.get("starts_at")) == s.starts_at), None)
                if hit is None:
                    receipt["unmatched_timetable_sessions"] += 1
                    continue
                del free[hit["id"]]
                self._save("SESSION", s.meeting_key, hit["id"])
                receipt["sessions_linked"] += 1
            receipt["unmatched_learning_sessions"] += [{"offering": match["id"], "section": section.section_code, "session": r["id"],
                                                        "title": r.get("title"), "starts_at": r.get("starts_at")} for r in free.values()]
        terms = {o["term_id"] for o in offerings if o["id"] in used}
        receipt["learning_offerings_unused"] = [o["id"] for o in offerings if o["id"] not in used and o.get("term_id") in terms]
        return receipt
