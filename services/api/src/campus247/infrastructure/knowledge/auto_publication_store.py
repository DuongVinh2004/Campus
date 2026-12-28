"""Durable state of the automatic publication pipeline (additive tables, created idempotently).

No Alembic revision: the serving runtime accepts a fixed set of schema revisions, and these tables are additive,
tenant-scoped and independent of the knowledge tables (they only point at them).
"""
from __future__ import annotations

import json

from campus247.application.knowledge.release_members import member_reads
from campus247.domain.shared.values import generate_uuid7

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS knowledge_auto_publication (
        tenant_id text NOT NULL, version_id uuid NOT NULL, source_id uuid NOT NULL,
        mode text NOT NULL CHECK (mode IN ('DIRECT','REVIEW')),
        state text NOT NULL CHECK (state IN ('PROCESSING','AWAITING_REVIEW','READY_TO_PUBLISH','WAITING_EFFECTIVE',
            'INDEXING','ACTIVE','NEEDS_ATTENTION','REJECTED')),
        origin text NOT NULL DEFAULT 'UPLOAD', author_id uuid NOT NULL, author_role text NOT NULL,
        attestation jsonb, checks jsonb, flags jsonb NOT NULL DEFAULT '[]'::jsonb,
        reviewer_id uuid, review_note text, release_id uuid, resume_state text,
        error_code text, error_detail text, not_before timestamptz, attempts integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        state_changed_at timestamptz NOT NULL DEFAULT clock_timestamp(), published_at timestamptz, usable_at timestamptz,
        PRIMARY KEY (tenant_id, version_id))""",
    "CREATE INDEX IF NOT EXISTS knowledge_auto_publication_state ON knowledge_auto_publication (tenant_id, state)",
    """CREATE TABLE IF NOT EXISTS knowledge_auto_publication_event (
        id uuid PRIMARY KEY, tenant_id text NOT NULL, version_id uuid NOT NULL,
        at timestamptz NOT NULL DEFAULT clock_timestamp(), from_state text, to_state text NOT NULL,
        actor_id text, detail jsonb)""",
    "CREATE INDEX IF NOT EXISTS knowledge_auto_publication_event_version ON knowledge_auto_publication_event (tenant_id, version_id, at)",
    """CREATE TABLE IF NOT EXISTS knowledge_service_identity (
        tenant_id text NOT NULL, name text NOT NULL, subject_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY (tenant_id, name))""",
    """CREATE TABLE IF NOT EXISTS rag_v2_index_registry (
        id uuid PRIMARY KEY, tenant_id text NOT NULL, path text NOT NULL, release_id uuid NOT NULL,
        generation integer NOT NULL, policy_generation integer NOT NULL,
        state text NOT NULL CHECK (state IN ('BUILDING','READY','FAILED')), detail text,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), ready_at timestamptz)""",
    "CREATE INDEX IF NOT EXISTS rag_v2_index_registry_tenant ON rag_v2_index_registry (tenant_id, created_at DESC)",
    """CREATE TABLE IF NOT EXISTS rag_v2_index_ack (
        tenant_id text NOT NULL, instance_id text NOT NULL, registry_id uuid, loaded_path text,
        valid_until timestamptz NOT NULL, heartbeat_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (tenant_id, instance_id))""",
    # The background worker is a process of its own: without this row the pages cannot tell "still working" from "not running".
    """CREATE TABLE IF NOT EXISTS knowledge_worker_status (
        tenant_id text PRIMARY KEY, instance_id text NOT NULL, state text NOT NULL,
        started_at timestamptz NOT NULL DEFAULT clock_timestamp(), heartbeat_at timestamptz NOT NULL DEFAULT clock_timestamp())""",
)

# The set of states grew after the first version of the table. Changing the constraint locks the table and reads all of it, so it
# happens once and not at every start of every process.
STATES = ("PROCESSING", "AWAITING_REVIEW", "READY_TO_PUBLISH", "WAITING_EFFECTIVE", "INDEXING", "ACTIVE", "NEEDS_ATTENTION", "REJECTED", "REVOKED", "SUPERSEDED")
STATE_CHECK = "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid='knowledge_auto_publication'::regclass AND conname='knowledge_auto_publication_state_check'"
WIDEN_STATES = (
    "ALTER TABLE knowledge_auto_publication DROP CONSTRAINT IF EXISTS knowledge_auto_publication_state_check",
    f"ALTER TABLE knowledge_auto_publication ADD CONSTRAINT knowledge_auto_publication_state_check CHECK (state IN ({','.join(map(repr, STATES))}))")

JSON_COLUMNS = ("flags", "checks", "attestation")


def _pipeline_row(record) -> dict:
    """asyncpg gives jsonb as text. Read here, once: until 2026-12-22 every flag was lost on its way to the page."""
    row = dict(record)
    return row | {name: json.loads(row[name]) for name in JSON_COLUMNS if isinstance(row.get(name), str)}


FOR_A_PERSON = ["AWAITING_REVIEW", "NEEDS_ATTENTION"]
RUNNING = ["PROCESSING", "READY_TO_PUBLISH", "WAITING_EFFECTIVE", "INDEXING"]


class AutoPublicationStore:
    def __init__(self, repo):
        self.repo, self._ready = repo, False

    @property
    def tenant(self):
        return self.repo.tenant

    async def ensure(self):
        if self._ready:
            return
        async with self.repo.pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext('campus247:auto_publication_schema'))")
                for statement in SCHEMA:
                    await conn.execute(statement)
                allowed = await conn.fetchval(STATE_CHECK) or ""
                if any(f"'{state}'" not in allowed for state in STATES):
                    for statement in WIDEN_STATES:
                        await conn.execute(statement)
        self._ready = True

    def check_again(self):
        """After a failure that nobody expected: a process of the previous release may have put its own set of states back."""
        self._ready = False

    async def service_identity(self, conn, name):
        """Stable id of a service principal (auto-publisher, crawler); created once per tenant."""
        row = await conn.fetchval("SELECT subject_id FROM knowledge_service_identity WHERE tenant_id=$1 AND name=$2", self.tenant, name)
        if row:
            return str(row)
        await conn.execute("INSERT INTO knowledge_service_identity(tenant_id,name,subject_id) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
                           self.tenant, name, generate_uuid7())
        return str(await conn.fetchval("SELECT subject_id FROM knowledge_service_identity WHERE tenant_id=$1 AND name=$2", self.tenant, name))

    async def create(self, conn, *, version_id, source_id, mode, state, author_id, author_role, origin="UPLOAD",
                     attestation=None, flags=(), not_before=None):
        inserted = await conn.fetchval("""INSERT INTO knowledge_auto_publication
            (tenant_id,version_id,source_id,mode,state,author_id,author_role,origin,attestation,flags,not_before)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10::jsonb,$11) ON CONFLICT DO NOTHING RETURNING version_id""",
            self.tenant, version_id, source_id, mode, state, author_id, author_role, origin,
            json.dumps(attestation) if attestation is not None else None, json.dumps(list(flags)), not_before)
        if inserted:
            await self._event(conn, version_id, None, state, author_id, {"mode": mode, "origin": origin})
        return bool(inserted)

    async def _event(self, conn, version_id, from_state, to_state, actor_id, detail):
        await conn.execute("""INSERT INTO knowledge_auto_publication_event(id,tenant_id,version_id,from_state,to_state,actor_id,detail)
            VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb)""", generate_uuid7(), self.tenant, version_id, from_state, to_state,
            actor_id, json.dumps(detail or {}, default=str))

    async def get(self, conn, version_id, *, lock=False):
        row = await conn.fetchrow("SELECT * FROM knowledge_auto_publication WHERE tenant_id=$1 AND version_id=$2"
                                  + (" FOR UPDATE" if lock else ""), self.tenant, version_id)
        return _pipeline_row(row) if row else None

    async def in_states(self, conn, states, *, limit=200, skip=()):
        rows = await conn.fetch("""SELECT * FROM knowledge_auto_publication WHERE tenant_id=$1 AND state=ANY($2::text[])
            AND NOT version_id=ANY($4::uuid[]) ORDER BY state_changed_at, version_id LIMIT $3""", self.tenant, list(states), limit, list(skip))
        return [_pipeline_row(r) for r in rows]

    async def read_documents(self, conn, *, limit=200):
        """Documents whose file the worker is done with, well or badly. After a crawl hundreds wait for their turn: those are left out here."""
        rows = await conn.fetch("""SELECT p.* FROM knowledge_auto_publication p
            WHERE p.tenant_id=$1 AND p.state='PROCESSING' AND NOT EXISTS (SELECT 1 FROM knowledge_ingestion_job j
                WHERE j.tenant_id=p.tenant_id AND j.version_id=p.version_id AND j.state IN ('QUEUED','RUNNING','RETRY_WAIT'))
            ORDER BY p.state_changed_at, p.version_id LIMIT $2""", self.tenant, limit)
        return [_pipeline_row(r) for r in rows]

    async def totals(self, conn, *, author_id=None):
        """{state: number of documents}, also of those a long list leaves out."""
        return {row["state"]: row["total"] for row in await conn.fetch("""SELECT state,count(*) AS total FROM knowledge_auto_publication
            WHERE tenant_id=$1 AND ($2::uuid IS NULL OR author_id=$2) GROUP BY state""", self.tenant, author_id)}

    async def listing(self, conn, *, author_id=None, limit=200, only=None):
        """What waits for a person comes first, then what is still running, then the rest, the newest of each. One crawl can bring more
        documents than a page shows: each kind keeps a share of the places, so that a document added just now, or one that is to be
        withdrawn, is not pushed out by those that wait. `only`: these versions (a search)."""
        rows = await conn.fetch("""WITH mine AS (SELECT p.*, x.filename, x.rendition_id, s.title, s.canonical_uri, v.effective_from,
                CASE WHEN p.state=ANY($4::text[]) THEN 0 WHEN p.state=ANY($5::text[]) THEN 1 ELSE 2 END AS kind
                FROM knowledge_auto_publication p
                JOIN knowledge_ingest_version x ON x.tenant_id=p.tenant_id AND x.version_id=p.version_id
                JOIN document_version v ON v.id=p.version_id JOIN knowledge_source s ON s.id=p.source_id
                WHERE p.tenant_id=$1 AND ($2::uuid IS NULL OR p.author_id=$2)
                AND ($6::uuid[] IS NULL OR p.version_id=ANY($6))),
            ranked AS (SELECT mine.*, row_number() OVER (PARTITION BY kind ORDER BY created_at DESC, version_id)>$3/4 AS spare FROM mine),
            shown AS (SELECT * FROM ranked ORDER BY spare, kind, created_at DESC, version_id LIMIT $3)
            SELECT p.*, job.stage AS job_stage, job.progress AS job_progress, job.state AS job_state,
            EXISTS (SELECT 1 FROM document_version older JOIN knowledge_ingest_version read ON read.version_id=older.id JOIN document_version v ON v.id=p.version_id
                WHERE older.knowledge_source_id=p.source_id AND older.created_at<v.created_at AND read.rendition_id IS NOT NULL) AS has_previous,
            p.state='WAITING_EFFECTIVE' AND EXISTS (SELECT 1 FROM knowledge_auto_publication later WHERE later.tenant_id=p.tenant_id AND later.source_id=p.source_id
                AND later.created_at>p.created_at AND later.state IN ('READY_TO_PUBLISH','INDEXING','ACTIVE')) AS replaces_newer
            FROM shown p LEFT JOIN LATERAL (SELECT j.stage, j.progress, j.state FROM knowledge_ingestion_job j
                WHERE p.state='PROCESSING' AND j.tenant_id=p.tenant_id AND j.version_id=p.version_id
                ORDER BY j.created_at DESC LIMIT 1) job ON true
            ORDER BY p.kind, p.created_at DESC, p.version_id""", self.tenant, author_id, limit, FOR_A_PERSON, RUNNING, only)
        return [_pipeline_row(r) for r in rows]

    async def names(self, conn, *, author_id=None):
        """[(version_id, title, file name, address)] of every document, for a search: how a database compares Vietnamese letters depends on
        the settings it was created with."""
        rows = await conn.fetch("""SELECT p.version_id,s.title,x.filename,s.canonical_uri FROM knowledge_auto_publication p
            JOIN knowledge_ingest_version x ON x.tenant_id=p.tenant_id AND x.version_id=p.version_id JOIN knowledge_source s ON s.id=p.source_id
            WHERE p.tenant_id=$1 AND ($2::uuid IS NULL OR p.author_id=$2)""", self.tenant, author_id)
        return [tuple(row) for row in rows]

    async def count_attempt(self, conn, version_id, state):
        """One more unexpected failure of a document in `state`; the number of them, or None when it is no longer there."""
        return await conn.fetchval("""UPDATE knowledge_auto_publication SET attempts=attempts+1, updated_at=clock_timestamp()
            WHERE tenant_id=$1 AND version_id=$2 AND state=$3 RETURNING attempts""", self.tenant, version_id, state)

    # --- versions of one document
    async def by_editions(self, conn, source_id):
        """A source whose versions were matched to editions by hand. They stand side by side: none replaces another."""
        return await conn.fetchval("SELECT to_regclass('knowledge_version_lineage') IS NOT NULL") and await conn.fetchval(
            """SELECT EXISTS(SELECT 1 FROM knowledge_version_lineage l JOIN document_version v ON v.id=l.version_id
                WHERE l.tenant_id=$1 AND v.knowledge_source_id=$2)""", self.tenant, source_id)

    async def other_versions(self, conn, version_id, release_id):
        """The other versions of the same document that were not withdrawn, newest first: {version_id, state, author_id, newer, in_force, serving}.
        One that was published by hand on the page Nguồn tri thức has no `state`: only `serving` tells that the chatbot uses it."""
        rows = await conn.fetch(member_reads("""SELECT v.id AS version_id,v.knowledge_source_id AS source_id,p.state,p.author_id,v.created_at>own.created_at AS newer,
            (v.effective_from IS NULL OR v.effective_from<=clock_timestamp()) AS in_force,
            EXISTS(SELECT 1 FROM knowledge_release_member member WHERE member.release_id=$3 AND member.version_id=v.id) AS serving
            FROM document_version own JOIN document_version v ON v.knowledge_source_id=own.knowledge_source_id AND v.id<>own.id
            JOIN knowledge_ingest_version x ON x.version_id=v.id AND x.tenant_id=$1 AND x.revoked_at IS NULL
            LEFT JOIN knowledge_auto_publication p ON p.tenant_id=$1 AND p.version_id=v.id
            WHERE own.id=$2 ORDER BY v.created_at DESC"""), self.tenant, version_id, release_id)
        return [] if not rows or await self.by_editions(conn, rows[0]["source_id"]) else [dict(r) for r in rows]

    async def undated(self, conn, version_id):
        """The version this one is the dated copy of, or None."""
        found = await conn.fetchval("""SELECT detail->>'dated_from' FROM knowledge_auto_publication_event WHERE tenant_id=$1 AND version_id=$2
            AND detail ? 'dated_from' LIMIT 1""", self.tenant, version_id)
        return str(found) if found else None

    async def source_states(self, conn, source_id):
        """The states of the versions of a document, newest first."""
        return [row["state"] for row in await conn.fetch("""SELECT state FROM knowledge_auto_publication WHERE tenant_id=$1 AND source_id=$2
            ORDER BY created_at DESC""", self.tenant, source_id)]

    async def previous_version(self, conn, version_id, release_id):
        """The version to compare a new one with: the one in the present release, else the last one that was used, else the last one read before it."""
        row = await conn.fetchrow(member_reads("""SELECT x.version_id,x.filename,older.created_at,EXISTS(SELECT 1 FROM knowledge_release_member member
                WHERE member.release_id=$3 AND member.version_id=x.version_id) AND x.revoked_at IS NULL AS serving
            FROM document_version own JOIN document_version older ON older.knowledge_source_id=own.knowledge_source_id AND older.created_at<own.created_at
            JOIN knowledge_ingest_version x ON x.version_id=older.id AND x.tenant_id=$1 AND x.rendition_id IS NOT NULL
            WHERE own.id=$2 ORDER BY serving DESC, older.published_at IS NOT NULL DESC, older.created_at DESC LIMIT 1"""), self.tenant, version_id, release_id)
        return dict(row) if row else None

    async def release_differences(self, conn, release_id):
        """(versions shown as used that are not in this release any more, replaced versions that are in it again)."""
        rows = await conn.fetch(member_reads("""SELECT p.version_id,p.state,
            EXISTS(SELECT 1 FROM knowledge_release_member member WHERE member.release_id=$2 AND member.version_id=p.version_id) AS serving
            FROM knowledge_auto_publication p JOIN knowledge_ingest_version x ON x.tenant_id=p.tenant_id AND x.version_id=p.version_id
            WHERE p.tenant_id=$1 AND p.state IN ('INDEXING','ACTIVE','SUPERSEDED') AND x.revoked_at IS NULL"""), self.tenant, release_id)
        return ([r["version_id"] for r in rows if r["state"] != "SUPERSEDED" and not r["serving"]],
                [r["version_id"] for r in rows if r["state"] == "SUPERSEDED" and r["serving"]])

    async def decided_elsewhere(self, conn, release_id):
        """Documents whose state here is behind what was decided about them outside this pipeline: [{version_id, state, to_state}].
        A withdrawal counts at once; so does a no while the document still waits; one that was published by hand only needs its index."""
        rows = await conn.fetch(member_reads("""SELECT p.version_id,p.state,CASE WHEN x.revoked_at IS NOT NULL THEN 'REVOKED'
                WHEN v.status='PUBLISHED' THEN 'INDEXING' ELSE 'REJECTED' END AS to_state
            FROM knowledge_auto_publication p JOIN knowledge_ingest_version x ON x.tenant_id=p.tenant_id AND x.version_id=p.version_id
            JOIN document_version v ON v.id=p.version_id
            WHERE p.tenant_id=$1 AND p.state<>ALL(ARRAY['REVOKED','SUPERSEDED']) AND (
                (x.revoked_at IS NOT NULL AND p.state<>'REJECTED')
                OR (x.revoked_at IS NULL AND x.review_state='REJECTED' AND v.status<>'PUBLISHED'
                    AND p.state=ANY(ARRAY['AWAITING_REVIEW','NEEDS_ATTENTION','READY_TO_PUBLISH','WAITING_EFFECTIVE']))
                OR (x.revoked_at IS NULL AND v.status='PUBLISHED' AND p.state<>ALL(ARRAY['INDEXING','ACTIVE'])
                    AND EXISTS(SELECT 1 FROM knowledge_release_member member WHERE member.release_id=$2 AND member.version_id=p.version_id)))
            ORDER BY p.created_at LIMIT 200"""), self.tenant, release_id)
        return [dict(row) for row in rows]

    async def worker_beat(self, conn, instance_id, state):
        await conn.execute("""INSERT INTO knowledge_worker_status(tenant_id,instance_id,state) VALUES ($1,$2,$3)
            ON CONFLICT (tenant_id) DO UPDATE SET state=EXCLUDED.state, heartbeat_at=clock_timestamp(),
            started_at=CASE WHEN knowledge_worker_status.instance_id=EXCLUDED.instance_id THEN knowledge_worker_status.started_at
                ELSE clock_timestamp() END, instance_id=EXCLUDED.instance_id""", self.tenant, instance_id, state)

    async def worker_status(self, conn):
        """{state, age_seconds, heartbeat_at} of the background worker, or None when none has ever reported."""
        row = await conn.fetchrow("""SELECT state, heartbeat_at, extract(epoch FROM clock_timestamp()-heartbeat_at)::float8 AS age_seconds
            FROM knowledge_worker_status WHERE tenant_id=$1""", self.tenant)
        if row is not None:
            return dict(row)
        # None ever reported although a document has been waiting for minutes: it does not run, which on a new server means that
        # it cannot start. Without any document there is nothing to tell.
        waiting = await conn.fetchval("""SELECT min(created_at) FROM knowledge_ingestion_job WHERE tenant_id=$1 AND state='QUEUED'
            AND created_at<clock_timestamp()-interval '5 minutes'""", self.tenant)
        return {"state": "STOPPED", "heartbeat_at": waiting, "age_seconds": 0.0} if waiting else None

    # --- RAG v2 index registry (built by the worker, loaded by every API process) and per-process acknowledgements
    async def registry_latest_ready(self, conn):
        row = await conn.fetchrow("""SELECT * FROM rag_v2_index_registry WHERE tenant_id=$1 AND state='READY'
            ORDER BY created_at DESC, id DESC LIMIT 1""", self.tenant)
        return dict(row) if row else None

    async def registry_ready_builds(self, conn):
        """Folder and generation of the finished builds, newest first."""
        return [dict(row) for row in await conn.fetch("""SELECT path,generation FROM rag_v2_index_registry WHERE tenant_id=$1 AND state='READY'
            ORDER BY created_at DESC, id DESC LIMIT 50""", self.tenant)]

    async def registry_lost(self, conn, identifier):
        """The folder of this build is not on this machine, for example after the database came back from a backup."""
        await conn.execute("UPDATE rag_v2_index_registry SET state='FAILED', detail='MISSING: the index folder is not on this machine' WHERE id=$1", identifier)

    async def registry_removable(self, conn, keep):
        """Builds of the worker that nothing needs any more: older than the newest `keep` finished ones and read by no API process. One that
        still loads the next index names only the folder it reads, not a build it is up to date with."""
        return [row["id"] for row in await conn.fetch("""WITH kept AS (SELECT id, created_at FROM rag_v2_index_registry
                WHERE tenant_id=$1 AND state='READY' ORDER BY created_at DESC, id DESC LIMIT $2)
            SELECT r.id FROM rag_v2_index_registry r WHERE r.tenant_id=$1 AND r.state IN ('READY','FAILED') AND COALESCE(r.detail,'') NOT LIKE 'REMOVED%'
              AND COALESCE(r.detail,'')<>'baseline' AND (SELECT count(*) FROM kept)>=$2 AND r.created_at < (SELECT min(created_at) FROM kept)
              AND NOT EXISTS(SELECT 1 FROM rag_v2_index_ack a WHERE a.tenant_id=$1 AND a.valid_until>clock_timestamp()-interval '10 minutes'
                  AND (a.registry_id=r.id OR right(a.loaded_path,22)='embedded-'||left(r.id::text,13)))
            ORDER BY r.created_at LIMIT 20""", self.tenant, keep)]

    async def registry_removed(self, conn, identifier):
        await conn.execute("UPDATE rag_v2_index_registry SET state='FAILED', detail='REMOVED: an old build, its folder was deleted' WHERE id=$1", identifier)

    async def registry_for(self, conn, release_id, generation, policy_generation):
        row = await conn.fetchrow("""SELECT * FROM rag_v2_index_registry WHERE tenant_id=$1 AND state='READY'
            AND release_id=$2 AND generation=$3 AND policy_generation=$4 ORDER BY created_at DESC LIMIT 1""",
            self.tenant, release_id, generation, policy_generation)
        return dict(row) if row else None

    async def registry_failures(self, conn, release_id, generation, policy_generation):
        """(failed builds of this release, seconds since the last one started or None). A build that a shutdown ended or whose folder
        was lost or removed later did not fail."""
        row = await conn.fetchrow("""SELECT count(*) AS failures, extract(epoch FROM clock_timestamp()-max(created_at))::float8 AS age
            FROM rag_v2_index_registry WHERE tenant_id=$1 AND state='FAILED' AND COALESCE(detail,'') !~ '^(STOPPED|MISSING|REMOVED)'
            AND release_id=$2 AND generation=$3 AND policy_generation=$4""",
            self.tenant, release_id, generation, policy_generation)
        return row["failures"], row["age"]

    async def registry_building(self, conn, *, within_seconds):
        """A build is running, or was cut off no longer than `within_seconds` ago."""
        return await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM rag_v2_index_registry WHERE tenant_id=$1 AND state='BUILDING'
            AND created_at>clock_timestamp()-make_interval(secs => $2))""", self.tenant, float(within_seconds))

    async def registry_abandon(self, conn):
        """Builds whose process ended before it could report (a restart, a power cut). Call only while no build is running."""
        return await conn.fetchval("""WITH gone AS (UPDATE rag_v2_index_registry SET state='FAILED', detail='INTERRUPTED: the worker stopped during the build'
            WHERE tenant_id=$1 AND state='BUILDING' RETURNING id) SELECT count(*) FROM gone""", self.tenant)

    async def registry_start(self, conn, *, release_id, generation, policy_generation, path):
        identifier = generate_uuid7()
        await conn.execute("""INSERT INTO rag_v2_index_registry(id,tenant_id,path,release_id,generation,policy_generation,state)
            VALUES ($1,$2,$3,$4,$5,$6,'BUILDING')""", identifier, self.tenant, path, release_id, generation, policy_generation)
        return identifier

    async def registry_finish(self, conn, identifier, state, detail=None, *, path=None, built=None):
        """`built`: the release the index was made from. It is a later one than asked for when something was published meanwhile."""
        built = built or {}
        await conn.execute("""UPDATE rag_v2_index_registry SET state=$2, detail=$3, path=COALESCE($4,path), release_id=COALESCE($5::uuid,release_id),
            generation=COALESCE($6,generation), policy_generation=COALESCE($7,policy_generation),
            ready_at=CASE WHEN $2='READY' THEN clock_timestamp() ELSE ready_at END WHERE id=$1""",
            identifier, state, detail, path, built.get("release_id"), built.get("generation"), built.get("policy_generation"))

    async def registry_adopt_baseline(self, conn, *, release_id, generation, policy_generation, path):
        """Record the index the runtime was started with, once, when it provably matches the serving release."""
        if await conn.fetchval("SELECT count(*) FROM rag_v2_index_registry WHERE tenant_id=$1", self.tenant):
            return None
        identifier = generate_uuid7()
        await conn.execute("""INSERT INTO rag_v2_index_registry(id,tenant_id,path,release_id,generation,policy_generation,state,detail,ready_at)
            VALUES ($1,$2,$3,$4,$5,$6,'READY','baseline',clock_timestamp())""", identifier, self.tenant, path, release_id,
            generation, policy_generation)
        return identifier

    async def ack_instance(self, conn, instance_id, registry_id, loaded_path, *, ttl_seconds=30):
        await conn.execute("""INSERT INTO rag_v2_index_ack(tenant_id,instance_id,registry_id,loaded_path,valid_until)
            VALUES ($1,$2,$3,$4,clock_timestamp() + make_interval(secs => $5))
            ON CONFLICT (tenant_id,instance_id) DO UPDATE SET registry_id=EXCLUDED.registry_id,
            loaded_path=EXCLUDED.loaded_path, valid_until=EXCLUDED.valid_until, heartbeat_at=clock_timestamp()""",
            self.tenant, instance_id, registry_id, loaded_path, float(ttl_seconds))

    async def acks(self, conn):
        """(ever_seen, live) acknowledgements: no row ever means no v2 API is attached to this tenant."""
        rows = await conn.fetch("""SELECT instance_id, registry_id, loaded_path, valid_until > clock_timestamp() AS live
            FROM rag_v2_index_ack WHERE tenant_id=$1""", self.tenant)
        return [dict(r) for r in rows]

    async def transition(self, conn, version_id, to_state, *, from_states=None, actor_id=None, detail=None, **fields):
        """Guarded state change plus an event row; returns False when the row is not in an expected state."""
        current = await self.get(conn, version_id, lock=True)
        if not current or (from_states is not None and current["state"] not in from_states):
            return False
        assignments, values = ["state=$3", "updated_at=clock_timestamp()"], [self.tenant, version_id, to_state]
        if to_state != current["state"]:
            assignments.append("state_changed_at=clock_timestamp()")
        for name, value in fields.items():
            values.append(json.dumps(value, default=str) if name in {"checks", "flags", "attestation"} else value)
            assignments.append(f"{name}=${len(values)}" + ("::jsonb" if name in {"checks", "flags", "attestation"} else ""))
        await conn.execute(f"UPDATE knowledge_auto_publication SET {', '.join(assignments)} WHERE tenant_id=$1 AND version_id=$2", *values)
        await self._event(conn, version_id, current["state"], to_state, actor_id, detail)
        return True
