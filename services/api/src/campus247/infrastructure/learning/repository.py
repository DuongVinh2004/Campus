"""Durable aggregate adapter; all mutations serialize within a tenant.

Explicit aggregate storage keeps pointer, quota, receipt and outbox atomic.
It is intentionally separate from the existing actor and public-knowledge stores.
"""
import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg

from campus247.application.learning.accessible_text import OCR_COLLECTIONS, OCR_READS
from campus247.application.learning.exit_tickets import (
    EXIT_TICKET_NOTICE,
    EXIT_TICKET_READS,
)
from campus247.application.learning.own_records import OWN_COLLECTIONS, OWNERS, POINTED_AT, pointed_ids
from campus247.application.learning.practice_sets import PRACTICE_COLLECTIONS
from campus247.application.learning.tutor import TUTOR_COLLECTIONS
from campus247.application.learning.study_assistant import STUDY_COLLECTIONS
from campus247.domain.access_matrix import roles_with
from campus247.domain.learning import LearningError, require
from campus247.ports.learning_repository import COLLECTIONS, empty_state

# Above this much stored JSON, parsing moves to a worker thread: on the event loop it stalled every other request.
OFFLOAD_CHARS = 64_000


def _parse(records):
    return {r["record_key"]: json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
            for r in records}


async def _decode(records):
    if sum(len(r["payload"]) for r in records if isinstance(r["payload"], str)) < OFFLOAD_CHARS:
        return _parse(records)
    return await asyncio.to_thread(_parse, records)


def _canonical(state):
    """One canonical string per record, to find what a command changed. Many short dumps, not one long one: a single
    dump of the whole store would hold the interpreter for its whole length even from a worker thread."""
    return {name: {key: json.dumps(value, sort_keys=True, separators=(",", ":")) for key, value in records.items()}
            for name, records in state.items()}


async def _in_thread(function, *args):
    """Run blocking work in a worker thread and, when the caller is cancelled, still wait for it: the connection it uses is
    closed right after, which must not happen under a running statement."""
    work = asyncio.ensure_future(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        while not work.done():
            try:
                await asyncio.wait([work])
            except asyncio.CancelledError:
                pass
        raise


class ReadState(dict):
    """The collections one read asked for. A read that uses another one fails here instead of seeing it as empty."""

    def get(self, name, default=None):
        return self[name]


# Rows of these belong to one class; a read takes those of the classes the caller is an active member of.
CLASS_ROWS = {"members", "sessions", "materials", "versions", "links", "feedback_windows", "page_feedback", "page_explanations",
              "practice_sets", "practice_items", "practice_attempts", "concepts", "concept_mastery"}


class SQLiteLearningRepository:
    def __init__(self, path: Path, *, workspace: Path, tenant_id: str, create=False):
        root = workspace.resolve(strict=True)
        self.path = Path(path).absolute()
        require(self.path.parent.resolve(strict=True).is_relative_to(root), 503, "INVALID_STORAGE", "Kho học liệu nằm ngoài workspace.")
        require(not self.path.is_symlink(), 503, "INVALID_STORAGE", "Kho học liệu không được là liên kết.")
        self.tenant_id, self.lock = tenant_id, asyncio.Lock()
        require(bool(tenant_id), 503, "INVALID_TENANT", "Chưa cấu hình phạm vi học liệu.")
        if create:
            require(not self.path.exists(), 409, "STORE_EXISTS", "Kho đã tồn tại; không khởi tạo lại.")
            with self.path.open("xb"):
                pass
            with self._connect() as db:
                db.execute("CREATE TABLE learning_state (tenant_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL)")
                db.execute("INSERT INTO learning_state VALUES (?, 1, ?)", (tenant_id, json.dumps(empty_state())))
        else:
            require(self.path.is_file(), 503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa được khởi tạo.")
        with self._connect() as db:
            require(db.execute("SELECT 1 FROM learning_state WHERE tenant_id=?", (tenant_id,)).fetchone() is not None, 503, "STORAGE_UNAVAILABLE", "Kho học liệu không đúng phạm vi.")

    def _connect(self):
        # One user at a time (the lock in transaction()), but not always the same thread: see _in_thread.
        db = sqlite3.connect(str(self.path), timeout=15, isolation_level=None, check_same_thread=False)
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _load(self, db):
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revision,payload FROM learning_state WHERE tenant_id=?", (self.tenant_id,)).fetchone()
        require(row is not None, 503, "STORAGE_UNAVAILABLE", "Kho học liệu không khả dụng.")
        state = json.loads(row[1])
        return row[0], state, json.dumps(state, sort_keys=True, separators=(",", ":"))

    def _store(self, db, revision, state, before):
        after = json.dumps(state, sort_keys=True, separators=(",", ":"))
        if before != after:
            db.execute("UPDATE learning_state SET payload=?,revision=revision+1 WHERE tenant_id=? AND revision=?", (after, self.tenant_id, revision))
        db.commit()

    def _read(self):
        db = self._connect()
        try:
            row = db.execute("SELECT payload FROM learning_state WHERE tenant_id=?", (self.tenant_id,)).fetchone()
        finally:
            db.close()
        require(row is not None, 503, "STORAGE_UNAVAILABLE", "Kho học liệu không khả dụng.")
        return json.loads(row[0])

    @asynccontextmanager
    async def read_snapshot(self, actor, collections):
        """These collections as last committed, without the write lock. Changes made to them are not saved."""
        state = await _in_thread(self._read)
        yield ReadState({name: state.get(name, {}) for name in collections})

    @asynccontextmanager
    async def own_rows(self, subject):
        """What `LearningOwnRecords` picks one person's rows from (the whole store is one document here)."""
        state = await _in_thread(self._read)
        yield ReadState({name: state.get(name, {}) for name in OWN_COLLECTIONS})

    @asynccontextmanager
    async def transaction(self):
        async with self.lock:
            db = self._connect()
            try:
                revision, state, before = await _in_thread(self._load, db)
                yield state
                await _in_thread(self._store, db, revision, state, before)
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()


class PostgresLearningRepository:
    """Pool must be explicitly bound to the verified deployment database.

Provision using migration0023 and provision_tenant; reads never auto-create rows.
"""
    def __init__(self, pool, *, tenant_id: str, page_feedback_schema: bool = False, page_explanations_schema: bool = False, version_changes_schema: bool = False, exit_tickets_schema: bool = False, idea_cards_schema: bool = False, accessible_text_schema: bool = False, practice_schema: bool = False, tutor_schema: bool = False, study_schema: bool = False):
        require(bool(tenant_id), 503, "INVALID_TENANT", "Chưa cấu hình phạm vi học liệu.")
        self.pool, self.tenant_id = pool, tenant_id
        self.collections = COLLECTIONS + ("feedback_windows", "page_feedback") if page_feedback_schema else COLLECTIONS
        if page_explanations_schema:
            self.collections += ("page_explanations",)
        if version_changes_schema:
            self.collections += ("version_change_revisions",)
        if exit_tickets_schema:
            self.collections += ("exit_tickets", "exit_submissions", "exit_reviews")
        if idea_cards_schema:
            self.collections += ("idea_topics", "idea_cards", "idea_shares", "idea_grants")
        if accessible_text_schema:
            self.collections += OCR_COLLECTIONS
        if practice_schema:
            # Order matters for the write: a set is stored before its questions, a question before answers and review state.
            self.collections += PRACTICE_COLLECTIONS
        if tutor_schema:
            # After the practice collections: a hint row points at its question, a mastery row at its concept.
            require(practice_schema, 503, "INVALID_SCHEMA", "Gia sư cần bảng ôn tập.")
            self.collections += TUTOR_COLLECTIONS
        if study_schema:
            self.collections += STUDY_COLLECTIONS

    async def peek(self, collections):
        """Read-only copy of whole (small) collections without the tenant write lock: lets the background worker see
        whether anything is due before it takes the whole-tenant transaction (3 of them every 5 s otherwise)."""
        state = {}
        async with self.pool.acquire() as db:
            for collection in collections:
                if collection not in self.collections:
                    continue
                records = await db.fetch(f"SELECT record_key,payload FROM learning.{collection} WHERE tenant_id=$1", self.tenant_id)
                state[collection] = await _decode(records)
        return state

    @asynccontextmanager
    async def read_snapshot(self, actor, collections):
        """These collections as one consistent read, for the classes the caller belongs to. No tenant lock and no comparison
        afterwards: a page that only reads neither loads the whole school nor waits for its writers. Changes are not saved."""
        state = ReadState({name: {} for name in collections})
        try:
            async with self.pool.acquire() as db, db.transaction(readonly=True, isolation="repeatable_read"):
                exists = await db.fetchval("SELECT 1 FROM learning.tenant_state WHERE tenant_id=$1", self.tenant_id)
                require(exists == 1, 503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa được cấp phát.")
                classes = [r["offering_id"] for r in await db.fetch(
                    "SELECT offering_id FROM learning.members WHERE tenant_id=$1 AND actor_subject_id=$2 AND payload->>'status'='ACTIVE'",
                    self.tenant_id, actor.subject_id)]
                for name in collections:
                    if name not in self.collections:
                        continue  # the feature's migration is not applied: nothing is stored for it
                    condition, values = "", ()
                    if name == "offerings":
                        condition, values = " AND record_key=ANY($2::text[])", (classes,)
                    elif name in CLASS_ROWS:
                        condition, values = " AND payload->>'offering_id'=ANY($2::text[])", (classes,)
                    elif name == "practice_reviews":  # "<question>:<student>"
                        condition, values = " AND split_part(record_key,':',2)=$2", (actor.subject_id,)
                    state[name] = await _decode(await db.fetch(
                        f"SELECT record_key,payload FROM learning.{name} WHERE tenant_id=$1{condition} ORDER BY record_key", self.tenant_id, *values))
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None
        yield state

    @asynccontextmanager
    async def own_rows(self, subject):
        """What one person wrote, in every class they were ever in, and the rows it points at. Read-only, without the tenant lock."""
        state = ReadState({name: {} for name in OWN_COLLECTIONS})
        try:
            async with self.pool.acquire() as db, db.transaction(readonly=True, isolation="repeatable_read"):
                async def rows(name, condition, value):
                    if name not in self.collections:
                        return {}
                    return await _decode(await db.fetch(
                        f"SELECT record_key,payload FROM learning.{name} WHERE tenant_id=$1 AND {condition} ORDER BY record_key", self.tenant_id, value))
                for name, owner in OWNERS.items():
                    state[name] = await rows(name, f"payload->>'{owner}'=$2", subject)
                for name, pointers in POINTED_AT:
                    state[name] = await rows(name, "record_key=ANY($2::text[])", pointed_ids(state, pointers)) | state[name]
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None
        yield state

    async def provision_tenant(self):
        async with self.pool.acquire() as db:
            await db.execute("INSERT INTO learning.tenant_state(tenant_id,revision) VALUES($1,1) ON CONFLICT DO NOTHING", self.tenant_id)

    @asynccontextmanager
    async def read_view(self, actor, kind, target=None, params=None):
        """Read only authorized class rows without taking the tenant write lock."""
        params = params or {}
        try:
            async with self.pool.acquire() as db, db.transaction(readonly=True, isolation="repeatable_read"):
                exists = await db.fetchval("SELECT 1 FROM learning.tenant_state WHERE tenant_id=$1", self.tenant_id)
                require(exists == 1, 503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa được cấp phát.")
                state = empty_state()
                async def rows(table, condition="TRUE", *values, projection="payload"):
                    require(table in self.collections, 503, "INVALID_COLLECTION", "Kho học liệu không hợp lệ.")
                    data = await db.fetch(f"SELECT record_key,{projection} AS payload FROM learning.{table} WHERE tenant_id=$1 AND ({condition}) ORDER BY record_key", self.tenant_id, *values)
                    return await _decode(data)
                admin = any(actor.has_role(role) for role in roles_with("learning.catalog"))  # as LearningService.admin decides it
                roles = (["INSTRUCTOR"] if actor.has_role("LECTURER") else []) + (["STUDENT"] if actor.has_role("STUDENT") else [])
                state["members"] = await rows("members", "actor_subject_id=$2 AND payload->>'status'='ACTIVE' AND role=ANY($3::text[])", actor.subject_id, roles)
                allowed = sorted({r["offering_id"] for r in state["members"].values()})
                teaching = sorted({r["offering_id"] for r in state["members"].values() if r["role"] == "INSTRUCTOR"})
                if kind in {"terms", "courses", "admin_offerings"}:
                    if admin:
                        table = "offerings" if kind == "admin_offerings" else kind
                        state[table] = await rows(table)
                        if kind == "admin_offerings":
                            state["terms"] = await rows("terms")
                    yield state
                    return
                if kind in {"capabilities", "directory"}:
                    yield state
                    return
                if kind in {"offering", "offerings"}:
                    scope = allowed if kind == "offerings" else [target] if target in allowed else []
                    state["offerings"] = await rows("offerings", "record_key=ANY($2::text[])", scope)
                    term_ids = sorted({offering["term_id"] for offering in state["offerings"].values()})
                    state["terms"] = await rows("terms", "record_key=ANY($2::text[])", term_ids)
                    yield state
                    return
                if kind == "members" and admin:
                    state["members"] = await rows("members", "offering_id=$2", target)
                    yield state
                    return
                if kind == "sessions" and admin and target not in allowed:
                    # The timetable sync reads the sessions of classes it is no member of; the service refuses anyone else.
                    state["offerings"] = await rows("offerings", "record_key=$2", target)
                    state["sessions"] = await rows("sessions", "offering_id=$2", target)
                    yield state
                    return
                if kind == "session_contexts":
                    state["versions"] = await rows(
                        "versions", "record_key=$2 AND offering_id=ANY($3::text[])", target, allowed
                    )
                    version = state["versions"].get(target)
                    if version:
                        offering_id, material_id = version["offering_id"], version["material_id"]
                        state["offerings"] = await rows("offerings", "record_key=$2", offering_id)
                        state["materials"] = await rows("materials", "record_key=$2 AND offering_id=$3", material_id, offering_id)
                        state["links"] = await rows("links", "material_id=$2 AND offering_id=$3", material_id, offering_id)
                        session_ids = [link["session_id"] for link in state["links"].values() if link.get("active", True)]
                        state["sessions"] = await rows(
                            "sessions", "offering_id=$2 AND record_key=ANY($3::text[])", offering_id, session_ids
                        )
                    yield state
                    return
                if kind in EXIT_TICKET_READS:
                    column = "session_id" if kind == "exit_tickets" else "record_key"
                    state["exit_tickets"] = await rows(
                        "exit_tickets", f"{column}=$2 AND offering_id=ANY($3::text[]) "
                        "AND (offering_id=ANY($4::text[]) OR published_question_revision IS NOT NULL)", target, allowed, teaching,
                    )
                    tickets = list(state["exit_tickets"].values())
                    session_ids = sorted({row["session_id"] for row in tickets} | ({target} if kind == "exit_tickets" else set()))
                    state["sessions"] = await rows("sessions", "record_key=ANY($2::text[]) AND offering_id=ANY($3::text[])", session_ids, allowed)
                    scope = sorted({row["offering_id"] for row in state["sessions"].values()})
                    state["offerings"] = await rows("offerings", "record_key=ANY($2::text[])", scope)
                    if kind == "exit_submission" and tickets and tickets[0]["offering_id"] not in teaching:
                        state["exit_submissions"] = await rows(
                            "exit_submissions", "ticket_id=$2 AND student_id=$3", target, actor.subject_id,
                        )
                    if kind != "exit_submission" and tickets:
                        version_ids = sorted({row["version_id"] for row in tickets})
                        material_ids = sorted({row["material_id"] for row in tickets})
                        state["versions"] = await rows("versions", "record_key=ANY($2::text[]) AND offering_id=ANY($3::text[])", version_ids, scope)
                        state["materials"] = await rows("materials", "record_key=ANY($2::text[]) AND offering_id=ANY($3::text[])", material_ids, scope)
                        state["links"] = await rows("links", "session_id=ANY($2::text[]) AND material_id=ANY($3::text[]) AND offering_id=ANY($4::text[])", session_ids, material_ids, scope)
                        if kind == "exit_submissions" and tickets[0]["offering_id"] in teaching:
                            state["exit_submissions"] = await rows("exit_submissions", "ticket_id=$2 AND offering_id=ANY($3::text[])", target, teaching)
                        if kind == "exit_review":
                            state["exit_reviews"] = await rows("exit_reviews", "record_key=$2", target)
                    yield state
                    return
                if kind in OCR_READS:
                    await self._read_ocr_view(state, rows, kind, target, params, allowed, teaching)
                    yield state
                    return
                scope = list(allowed)
                direct_class = {"members", "sessions", "presentations"}
                resource_table = {"materials": "sessions", "reading-instructions": "sessions", "material": "materials", "versions": "materials", "version": "versions", "content": "versions", "reader_state": "versions", "questions": "versions", "presentation": "presentations"}
                if kind in direct_class:
                    scope = [target] if target in allowed else []
                elif kind in resource_table:
                    candidates = await rows(resource_table[kind], "record_key=$2 AND offering_id=ANY($3::text[])", target, allowed)
                    scope = sorted({r["offering_id"] for r in candidates.values()})
                state["offerings"] = await rows("offerings", "record_key=ANY($2::text[])", scope)
                state["members"] = {k: v for k, v in state["members"].items() if v["offering_id"] in scope}
                if kind == "members":
                    if target in teaching:
                        state["members"] = await rows("members", "offering_id=$2", target)
                    yield state
                    return
                if kind in {"sessions", "materials", "reading-instructions"}:
                    state["sessions"] = await rows("sessions", "offering_id=ANY($2::text[])", scope)
                state["materials"] = await rows("materials", "offering_id=ANY($2::text[]) AND (offering_id=ANY($3::text[]) OR payload->>'visibility'='VISIBLE')", scope, teaching)
                material_ids = list(state["materials"])
                state["versions"] = await rows("versions", "offering_id=ANY($2::text[]) AND material_id=ANY($3::text[]) AND (offering_id=ANY($4::text[]) OR payload->>'publication_state'='PUBLISHED')", scope, material_ids, teaching)
                version_ids = list(state["versions"])
                if kind == 'content':
                    view_ids = [row['view_blob_id'] for row in state['versions'].values() if row.get('view_blob_id')]
                    state['blobs'] = await rows('blobs', 'record_key=ANY($2::text[])', view_ids)
                if kind == "materials":
                    state["links"] = await rows("links", "session_id=$2 AND offering_id=ANY($3::text[])", target, scope)
                if kind == "sessions":
                    state["links"] = await rows("links", "offering_id=ANY($2::text[])", scope)
                if kind == "reader_state":
                    state["reader_states"] = await rows("reader_states", "record_key=$2 AND version_id=ANY($3::text[])", actor.subject_id + ":" + target, version_ids)
                if kind in {"bookmarks", "notifications", "annotations"}:
                    owner = "owner_id" if kind == "annotations" else "actor_id"
                    condition = f"payload->>'{owner}'=$2 AND version_id=ANY($3::text[])"
                    values = [actor.subject_id, version_ids]
                    if params.get("version_id"):
                        condition += " AND version_id=$4"
                        values.append(params["version_id"])
                    state[kind] = await rows(kind, condition, *values)
                    if kind == "notifications":
                        question_ids = sorted({item["question_id"] for item in state[kind].values() if item.get("question_id")})
                        if question_ids:
                            state["questions"] = await rows("questions", "record_key=ANY($2::text[]) AND version_id=ANY($3::text[])", question_ids, version_ids)
                        linked_notice_sessions = sorted({
                            item["session_id"] for item in state[kind].values()
                            if item.get("event_type") in {"PAGE_EXPLANATION_PUBLISHED", EXIT_TICKET_NOTICE}
                        })
                        if linked_notice_sessions:
                            state["sessions"] = await rows("sessions", "record_key=ANY($2::text[]) AND offering_id=ANY($3::text[])", linked_notice_sessions, scope)
                            state["links"] = await rows("links", "session_id=ANY($2::text[]) AND material_id=ANY($3::text[]) AND offering_id=ANY($4::text[])", linked_notice_sessions, material_ids, scope)
                if kind == "questions":
                    current_teaching = bool(set(scope) & set(teaching))
                    state["questions"] = await rows("questions", "version_id=$2 AND version_id=ANY($3::text[]) AND (payload->>'visibility'='CLASS' OR payload->>'author_id'=$4 OR $5::boolean)", target, version_ids, actor.subject_id, current_teaching)
                    private_access = [key for key, question in state["questions"].items() if current_teaching or question["author_id"] == actor.subject_id]
                    state["replies"] = await rows("replies", "question_id=ANY($2::text[]) AND (question_id=ANY($3::text[]) OR COALESCE(payload->>'visibility','CLASS')='CLASS')", list(state["questions"]), private_access)
                if kind == "reading-instructions":
                    state["reading_instructions"] = await rows("reading_instructions", "session_id=$2 AND offering_id=ANY($3::text[]) AND version_id=ANY($4::text[])", target, scope, version_ids)
                if kind in {"presentation", "presentations"}:
                    state["presentations"] = await rows("presentations", "offering_id=ANY($2::text[]) AND version_id=ANY($3::text[])", scope, version_ids)
                if kind == "upload":
                    state["uploads"] = await rows("uploads", "record_key=$2 AND payload->>'actor_id'=$3 AND offering_id=ANY($4::text[])", target, actor.subject_id, teaching)
                yield state
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None

    @staticmethod
    async def _read_ocr_view(state, rows, kind, target, params, allowed, teaching):
        version_id = target
        public = kind in {"accessible_text", "accessible_text_page", "accessible_text_search"}
        if kind in {"ocr_job", "ocr_release"}:
            table = "ocr_jobs" if kind == "ocr_job" else "ocr_releases"
            state[table] = await rows(table, "record_key=$2 AND version_id IN (SELECT record_key FROM "
                                      "learning.versions WHERE tenant_id=$1 AND offering_id=ANY($3::text[]))", target, allowed)
            version_id = state[table].get(target, {}).get("version_id")
        if version_id is None:
            return
        state["versions"] = await rows("versions", "record_key=$2 AND offering_id=ANY($3::text[])", version_id, allowed)
        version = state["versions"].get(version_id)
        if version is None:
            return
        offering_id = version["offering_id"]
        state["offerings"] = await rows("offerings", "record_key=$2", offering_id)
        state["materials"] = await rows("materials", "record_key=$2 AND offering_id=$3", version["material_id"], offering_id)
        if version.get("view_blob_id"):
            state["blobs"] = await rows("blobs", "record_key=$2", version["view_blob_id"])
        if public:
            release_id = version.get("accessible_text_release_id")
            material = state["materials"].get(version["material_id"], {})
            if not release_id or version["publication_state"] != "PUBLISHED" or material.get("visibility") != "VISIBLE":
                return
            state["ocr_releases"] = await rows("ocr_releases", "record_key=$2 AND version_id=$3", release_id, version_id)
            release = state["ocr_releases"].get(release_id)
            if release and release["state"] == "PUBLISHED" and kind != "accessible_text":
                pages = release.get("published_pages", [])
                if kind == "accessible_text_page":
                    pages = [params["page_no"]] if params.get("page_no") in pages else []
                state["ocr_release_pages"] = await rows("ocr_release_pages", "release_id=$2 AND page_no=ANY($3::int[])", release_id, pages)
            return
        if offering_id not in teaching:
            return
        if kind == "ocr_jobs":
            state["ocr_jobs"] = await rows("ocr_jobs", "offering_id=$2", offering_id)
            state["ocr_releases"] = await rows("ocr_releases", "version_id=$2", version_id)
        elif kind == "ocr_release":
            job_id = state["ocr_releases"][target]["job_id"]
            state["ocr_jobs"] = await rows("ocr_jobs", "record_key=$2", job_id)
            if (page := params.get("page_no")) is not None:
                state["ocr_page_results"] = await rows("ocr_page_results", "job_id=$2 AND page_no=$3", job_id, page)
        if kind in {"ocr_job", "ocr_jobs"}:
            job_ids = [job["id"] for job in state["ocr_jobs"].values() if job["version_id"] == version_id]
            state["ocr_page_results"] = await rows("ocr_page_results", "job_id=ANY($2::text[])", job_ids,
                                                    projection="jsonb_build_object('job_id', job_id)")
        release_ids = list(state.get("ocr_releases", {}))
        if release_ids:
            state["ocr_release_pages"] = await rows("ocr_release_pages", "release_id=ANY($2::text[])", release_ids,
                                                     projection="jsonb_build_object('release_id', release_id, 'page_no', page_no)")
            if kind == "ocr_release" and (page := params.get("page_no")) is not None:
                state["ocr_release_pages"].update(await rows("ocr_release_pages", "release_id=$2 AND page_no=$3", target, page))

    @asynccontextmanager
    async def transaction(self):
        try:
            async with self._write_transaction() as state:
                yield state
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None

    @asynccontextmanager
    async def exit_submission_transaction(self, actor_id, ticket_id, receipt_key):
        require("exit_tickets" in self.collections)
        try:
            async with self._write_transaction(("exit_submission", (actor_id, ticket_id, receipt_key))) as state:
                yield state
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None

    @asynccontextmanager
    async def reader_state_transaction(self, actor_id, version_id, receipt_key):
        """Save one reader's position without loading the whole tenant.

        Every page turn of every student saves a position; through the whole-tenant transaction each save read all
        learning rows of the school. Only what the reader-state command checks and writes enters this one: the version,
        its material and class, the reader's own memberships of that class, the reader's position and receipt."""
        try:
            async with self._write_transaction(("reader_state", (actor_id, version_id, receipt_key))) as state:
                yield state
        except (asyncpg.PostgresError, ConnectionError, TimeoutError):
            raise LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.") from None

    async def _load_reader_state(self, db, actor_id, version_id, receipt_key):
        # Called under the tenant lock shared (publication, retraction and enrollment hold it exclusively) and the actor lock.
        return await db.fetch("""
            WITH source AS (
                SELECT record_key, payload, material_id FROM learning.versions WHERE tenant_id=$1 AND record_key=$3
            ), material AS (
                SELECT m.record_key, m.payload, m.offering_id FROM learning.materials m
                JOIN source v ON m.record_key=v.material_id WHERE m.tenant_id=$1
            )
            SELECT 'versions' AS collection, record_key, payload FROM source
            UNION ALL SELECT 'materials', record_key, payload FROM material
            UNION ALL SELECT 'offerings', o.record_key, o.payload FROM learning.offerings o
                JOIN material m ON o.record_key=m.offering_id WHERE o.tenant_id=$1
            UNION ALL SELECT 'members', mb.record_key, mb.payload FROM learning.members mb
                JOIN material m ON mb.offering_id=m.offering_id WHERE mb.tenant_id=$1 AND mb.actor_subject_id=$2
            UNION ALL SELECT 'reader_states', record_key, payload FROM learning.reader_states
                WHERE tenant_id=$1 AND record_key=$2 || ':' || $3
            UNION ALL SELECT 'receipts', record_key, payload FROM learning.receipts
                WHERE tenant_id=$1 AND record_key=$4
            """, self.tenant_id, actor_id, version_id, receipt_key)

    async def _load_exit_submission(self, db, actor_id, ticket_id, receipt_key):
        # Called under the tenant lock shared (publication and enrollment hold it exclusively) and the actor lock.
        # Only the student's own submission and idempotency receipt enter this transaction.
        return await db.fetch("""
            WITH ticket AS (
                SELECT record_key, payload, offering_id, session_id, version_id
                FROM learning.exit_tickets WHERE tenant_id=$1 AND record_key=$3
            ), source AS (
                SELECT v.record_key, v.payload, v.material_id FROM learning.versions v
                JOIN ticket t ON v.record_key=t.version_id WHERE v.tenant_id=$1
            )
            SELECT 'exit_tickets' AS collection, record_key, payload FROM ticket
            UNION ALL SELECT 'versions', record_key, payload FROM source
            UNION ALL SELECT 'members', m.record_key, m.payload FROM learning.members m
                JOIN ticket t ON m.offering_id=t.offering_id WHERE m.tenant_id=$1 AND m.actor_subject_id=$2
            UNION ALL SELECT 'offerings', o.record_key, o.payload FROM learning.offerings o
                JOIN ticket t ON o.record_key=t.offering_id WHERE o.tenant_id=$1
            UNION ALL SELECT 'sessions', s.record_key, s.payload FROM learning.sessions s
                JOIN ticket t ON s.record_key=t.session_id WHERE s.tenant_id=$1
            UNION ALL SELECT 'materials', m.record_key, m.payload FROM learning.materials m
                JOIN source v ON m.record_key=v.material_id WHERE m.tenant_id=$1
            UNION ALL SELECT 'links', l.record_key, l.payload FROM learning.links l
                JOIN ticket t ON l.session_id=t.session_id JOIN source v ON l.material_id=v.material_id
                WHERE l.tenant_id=$1
            UNION ALL SELECT 'exit_submissions', record_key, payload FROM learning.exit_submissions
                WHERE tenant_id=$1 AND record_key=$3 || ':' || $2
            UNION ALL SELECT 'receipts', record_key, payload FROM learning.receipts
                WHERE tenant_id=$1 AND record_key=$4
            """, self.tenant_id, actor_id, ticket_id, receipt_key)

    @asynccontextmanager
    async def _write_transaction(self, scope=None):
        """The whole tenant, or with ``scope`` (kind, arguments) only the rows one narrow command reads; a scoped
        transaction may write only its own collections and fails if anything else in its state changed.

        Locks: a whole-tenant transaction holds the tenant's advisory lock exclusively (and its tenant_state row), so it
        runs alone. A scoped one holds that lock shared plus an exclusive lock of its actor, and leaves the tenant
        revision alone: scoped commands of different people run side by side, while a whole-tenant command (a lecturer
        retracting a version, an admin removing a member) still waits for those in flight and they wait for it. Every
        scoped write is the actor's own rows (position, submission, receipt) plus new audit entries."""
        loaders = {"exit_submission": (self._load_exit_submission, ("exit_tickets", "exit_submissions"),
                                       ("exit_submissions", "receipts", "audit")),
                   "reader_state": (self._load_reader_state, (), ("reader_states", "receipts", "audit"))}
        async with self.pool.acquire() as db, db.transaction():
            if scope is None:
                await db.execute("SELECT pg_advisory_xact_lock(hashtextextended('learning-tenant:' || $1, 0))", self.tenant_id)
                row = await db.fetchrow("SELECT revision FROM learning.tenant_state WHERE tenant_id=$1 FOR UPDATE", self.tenant_id)
            else:
                await db.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended('learning-tenant:' || $1, 0))", self.tenant_id)
                await db.execute("SELECT pg_advisory_xact_lock(hashtextextended('learning-actor:' || $1 || ':' || $2, 0))",
                                 self.tenant_id, scope[1][0])
                row = await db.fetchrow("SELECT revision FROM learning.tenant_state WHERE tenant_id=$1", self.tenant_id)
            require(row is not None, 503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa được cấp phát.")
            state = empty_state()
            if scope is None:
                for collection in self.collections:
                    records = await db.fetch(f"SELECT record_key,payload FROM learning.{collection} WHERE tenant_id=$1", self.tenant_id)
                    state.setdefault(collection, {}).update(await _decode(records))
            else:
                load, extra, writable = loaders[scope[0]]
                state.update({name: {} for name in extra})
                for record in await load(db, *scope[1]):
                    payload = record["payload"]
                    state[record["collection"]][record["record_key"]] = json.loads(payload) if isinstance(payload, str) else payload
            # The whole tenant is compared in a worker thread. Locks and the database transaction stay held meanwhile,
            # nothing else holds this state, and a cancelled command still rolls back before anything is written.
            snapshot = (lambda: asyncio.to_thread(_canonical, state)) if scope is None else None
            before = await snapshot() if snapshot else _canonical(state)
            yield state
            after = await snapshot() if snapshot else _canonical(state)
            if before != after:
                collections = self.collections if scope is None else writable
                if scope is not None:
                    require(all(after[name] == before.get(name) for name in state.keys() - set(collections)),
                            503, "INVALID_COLLECTION", "Thao tác ghi vượt phạm vi kho học liệu.")
                for collection in collections:
                    require(set(before[collection]).issubset(state[collection]), 409, "DATA_REMOVAL_PROHIBITED", "Không được xóa bản ghi học liệu.")
                    for key, value in state[collection].items():
                        old = before[collection].get(key)
                        if old != after[collection][key] and (old is None or json.loads(old) != value):
                            await db.execute(f"INSERT INTO learning.{collection}(tenant_id,record_key,payload) VALUES($1,$2,$3::jsonb) ON CONFLICT(tenant_id,record_key) DO UPDATE SET payload=excluded.payload", self.tenant_id, key, json.dumps(value))
                if scope is None:
                    await db.execute("UPDATE learning.tenant_state SET revision=revision+1,updated_at=clock_timestamp() WHERE tenant_id=$1 AND revision=$2", self.tenant_id, row["revision"])
