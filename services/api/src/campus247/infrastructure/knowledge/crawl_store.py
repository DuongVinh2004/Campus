"""Durable state of crawl sources, pages and runs (additive tables, created idempotently like the pipeline tables)."""
from __future__ import annotations

import json

from campus247.domain.shared.values import generate_uuid7

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS knowledge_crawl_source (
        id uuid PRIMARY KEY, tenant_id text NOT NULL, name text NOT NULL CHECK (length(name) BETWEEN 3 AND 160),
        seed_urls jsonb NOT NULL, kind text NOT NULL DEFAULT 'LIST' CHECK (kind IN ('LIST','SITEMAP','PAGE')),
        include jsonb NOT NULL DEFAULT '[]'::jsonb, exclude jsonb NOT NULL DEFAULT '[]'::jsonb,
        max_depth integer NOT NULL DEFAULT 2 CHECK (max_depth BETWEEN 0 AND 4),
        max_pages integer NOT NULL DEFAULT 200 CHECK (max_pages BETWEEN 1 AND 1000),
        interval_hours integer NOT NULL DEFAULT 24 CHECK (interval_hours BETWEEN 1 AND 720),
        owner_unit text NOT NULL, programs jsonb NOT NULL DEFAULT '["PUBLIC"]'::jsonb,
        audiences jsonb NOT NULL DEFAULT '["STUDENT","KNOWLEDGE_ADMIN","SYSTEM_ADMIN"]'::jsonb,
        mode text NOT NULL DEFAULT 'REVIEW' CHECK (mode IN ('REVIEW','DIRECT')),
        active boolean NOT NULL DEFAULT true, ingest_enabled boolean NOT NULL DEFAULT false,
        pending_run text CHECK (pending_run IN ('DRY','RUN')), configured_by uuid NOT NULL, next_run_at timestamptz, last_run_at timestamptz, last_status text,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT clock_timestamp())""",
    """CREATE TABLE IF NOT EXISTS knowledge_crawl_page (
        source_id uuid NOT NULL, tenant_id text NOT NULL, url text NOT NULL, kind text NOT NULL, content_sha text,
        etag text, last_modified text, status text NOT NULL, reason text, version_id uuid, knowledge_source_id uuid, title text,
        first_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(), last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (source_id, url))""",
    """CREATE TABLE IF NOT EXISTS knowledge_crawl_run (
        id uuid PRIMARY KEY, tenant_id text NOT NULL, source_id uuid NOT NULL, trigger text NOT NULL, dry_run boolean NOT NULL,
        state text NOT NULL CHECK (state IN ('RUNNING','DONE','FAILED')), counts jsonb, decisions jsonb, error text,
        started_at timestamptz NOT NULL DEFAULT clock_timestamp(), finished_at timestamptz)""",
    "CREATE INDEX IF NOT EXISTS knowledge_crawl_run_source ON knowledge_crawl_run (tenant_id, source_id, started_at DESC)",
)


class CrawlStore:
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
                await conn.execute("SELECT pg_advisory_xact_lock(hashtext('campus247:crawl_schema'))")
                for statement in SCHEMA:
                    await conn.execute(statement)
        self._ready = True

    async def create_source(self, conn, *, name, seed_urls, kind, include, exclude, max_depth, max_pages, interval_hours, owner_unit,
                            programs, audiences, mode, configured_by):
        identifier = generate_uuid7()
        await conn.execute("""INSERT INTO knowledge_crawl_source(id,tenant_id,name,seed_urls,kind,include,exclude,max_depth,max_pages,
            interval_hours,owner_unit,programs,audiences,mode,configured_by,next_run_at)
            VALUES ($1,$2,$3,$4::jsonb,$5,$6::jsonb,$7::jsonb,$8,$9,$10,$11,$12::jsonb,$13::jsonb,$14,$15,clock_timestamp())""",
            identifier, self.tenant, name, json.dumps(seed_urls), kind, json.dumps(include), json.dumps(exclude), max_depth, max_pages,
            interval_hours, owner_unit, json.dumps(programs), json.dumps(audiences), mode, configured_by)
        return identifier

    @staticmethod
    def _source(row):
        if row is None:
            return None
        value = dict(row)
        for name in ("seed_urls", "include", "exclude", "programs", "audiences"):
            if isinstance(value[name], str):
                value[name] = json.loads(value[name])
        return value

    async def source(self, conn, identifier):
        return self._source(await conn.fetchrow("SELECT * FROM knowledge_crawl_source WHERE tenant_id=$1 AND id=$2", self.tenant, identifier))

    async def sources(self, conn):
        return [self._source(r) for r in await conn.fetch("SELECT * FROM knowledge_crawl_source WHERE tenant_id=$1 ORDER BY created_at", self.tenant)]

    async def due(self, conn):
        # A run a person asked for goes ahead on a paused source too: only the schedule is paused.
        return [self._source(r) for r in await conn.fetch("""SELECT * FROM knowledge_crawl_source WHERE tenant_id=$1 AND (active OR pending_run IS NOT NULL)
            AND next_run_at IS NOT NULL AND next_run_at <= clock_timestamp() ORDER BY next_run_at LIMIT 5""", self.tenant)]

    async def update_source(self, conn, identifier, **fields):
        lists = {"seed_urls", "include", "exclude"}
        allowed = {"active", "ingest_enabled", "mode", "interval_hours", "max_pages", "max_depth", "name", "owner_unit", "kind", "next_run_at", "last_run_at",
                   "last_status", "pending_run"} | lists
        assignments, values = ["updated_at=clock_timestamp()"], [self.tenant, identifier]
        for name, value in fields.items():
            if name not in allowed:
                raise ValueError("field not updatable: " + name)
            values.append(json.dumps(value) if name in lists else value)
            assignments.append(f"{name}=${len(values)}" + ("::jsonb" if name in lists else ""))
        await conn.execute(f"UPDATE knowledge_crawl_source SET {', '.join(assignments)} WHERE tenant_id=$1 AND id=$2", *values)

    async def finish_source(self, conn, source, *, status, next_run_at):
        """The run is over. A run that a person asked for while this one was at work stays in line."""
        await conn.execute("""UPDATE knowledge_crawl_source SET last_run_at=clock_timestamp(), last_status=$3, updated_at=clock_timestamp(),
            next_run_at=CASE WHEN next_run_at IS NOT DISTINCT FROM $5 THEN $4 ELSE next_run_at END,
            pending_run=CASE WHEN next_run_at IS NOT DISTINCT FROM $5 THEN NULL ELSE pending_run END
            WHERE tenant_id=$1 AND id=$2""", self.tenant, source["id"], status, next_run_at, source["next_run_at"])

    async def page(self, conn, source_id, urls):
        """What this source knows about a page, whichever of its addresses it was met under; the first address goes first."""
        rows = await conn.fetch("""SELECT p.*, x.filename FROM knowledge_crawl_page p LEFT JOIN knowledge_ingest_version x ON x.version_id=p.version_id
            WHERE p.source_id=$1 AND p.url=ANY($2::text[])""", source_id, urls)
        return dict(min(rows, key=lambda row: (row["version_id"] is None, urls.index(row["url"])))) if rows else None

    async def visits(self, conn, source_id):
        """What earlier runs read. `version_id`: the document the page became, or None for a page that was only passed through."""
        return [dict(r) for r in await conn.fetch("SELECT url,status,version_id,last_seen_at,title,reason FROM knowledge_crawl_page WHERE source_id=$1 ORDER BY last_seen_at", source_id)]

    async def visited(self, conn, source_id, url, *, kind, listing):
        """Remembers that a run read this address. What is known about a document stays as it is."""
        await conn.execute("""INSERT INTO knowledge_crawl_page(source_id,tenant_id,url,kind,status) VALUES ($1,$2,$3,$4,$5)
            ON CONFLICT (source_id,url) DO UPDATE SET last_seen_at=clock_timestamp(),
              status=CASE WHEN knowledge_crawl_page.version_id IS NULL THEN EXCLUDED.status ELSE knowledge_crawl_page.status END""",
            source_id, self.tenant, url, kind, "LISTING" if listing else "VISITED")

    async def named(self, conn, source_id, files):
        """Files that an article names and the run had no time for: [(address, kind, words of the link, about the article)]. The next run
        begins with them. An address that is known already keeps what is known about it."""
        await conn.executemany("""INSERT INTO knowledge_crawl_page(source_id,tenant_id,url,kind,status,title,reason) VALUES ($1,$2,$3,$4,'NAMED',$5,$6)
            ON CONFLICT (source_id,url) DO UPDATE SET status='NAMED', title=EXCLUDED.title, reason=EXCLUDED.reason WHERE knowledge_crawl_page.version_id IS NULL""",
            [(source_id, self.tenant, *file) for file in files])

    async def same_content(self, conn, content_sha, *, besides):
        """(address or title, "page" or "document") of what already holds these bytes: a page another address gave, or a stored file."""
        page = await conn.fetchval("""SELECT url FROM knowledge_crawl_page WHERE tenant_id=$1 AND content_sha=$2 AND version_id IS NOT NULL
            AND url<>ALL($3::text[]) LIMIT 1""", self.tenant, content_sha, besides)
        if page:
            return page, "page"
        title = await conn.fetchval("""SELECT s.title FROM knowledge_ingest_version x JOIN knowledge_artifact a ON a.id=x.original_id AND a.tenant_id=x.tenant_id
            JOIN document_version v ON v.id=x.version_id JOIN knowledge_source s ON s.id=v.knowledge_source_id
            WHERE x.tenant_id=$1 AND a.sha256=$2 AND x.revoked_at IS NULL AND x.review_state<>'REJECTED' AND s.canonical_uri<>ALL($3::text[]) LIMIT 1""",
            self.tenant, content_sha, besides)
        return (title, "document") if title else None

    async def registered(self, conn, source_id, urls, crawler_id):
        """The document already registered under one of these addresses, or None. `unfinished`: the crawler stored it, but its run
        stopped before it wrote that down; `version` is then what it stored."""
        row = await conn.fetchrow("""SELECT s.id, x.created_by, CASE WHEN x.source_id IS NOT NULL THEN s.title END AS title,
              (SELECT c.name FROM knowledge_crawl_page p JOIN knowledge_crawl_source c ON c.id=p.source_id
               WHERE p.tenant_id=$1 AND p.knowledge_source_id=s.id AND p.source_id<>$3 LIMIT 1) AS followed_by
            FROM knowledge_source s LEFT JOIN knowledge_source_scope x ON x.source_id=s.id AND x.tenant_id=$1
            WHERE s.canonical_uri=ANY($2::text[]) LIMIT 1""", self.tenant, urls, source_id)
        if row is None:
            return None
        value = {**dict(row), "unfinished": str(row["created_by"]) == str(crawler_id) and row["followed_by"] is None, "version": None}
        if value["unfinished"]:
            version = await conn.fetchrow("""SELECT x.version_id, a.sha256, EXISTS(SELECT 1 FROM knowledge_auto_publication p
                  WHERE p.tenant_id=x.tenant_id AND p.version_id=x.version_id) AS in_pipeline
                FROM knowledge_ingest_version x JOIN document_version v ON v.id=x.version_id JOIN knowledge_artifact a ON a.id=x.original_id
                WHERE x.tenant_id=$1 AND v.knowledge_source_id=$2 ORDER BY x.version_id DESC LIMIT 1""", self.tenant, row["id"])
            value["version"] = dict(version) if version else None
        return value

    async def added_by_a_person(self, conn, address):
        """The title of a document that somebody added by hand and whose source holds this address, or this id of a file; None otherwise."""
        return await conn.fetchval("""SELECT s.title FROM knowledge_source s JOIN knowledge_source_scope x ON x.source_id=s.id AND x.tenant_id=$1
            WHERE strpos(s.canonical_uri,$2)>0 AND NOT EXISTS (SELECT 1 FROM knowledge_crawl_page p WHERE p.tenant_id=$1 AND p.knowledge_source_id=s.id) LIMIT 1""",
            self.tenant, address)

    async def pages(self, conn, source_id, *, limit=500):
        return [dict(r) for r in await conn.fetch("SELECT * FROM knowledge_crawl_page WHERE source_id=$1 ORDER BY last_seen_at DESC LIMIT $2", source_id, limit)]

    async def save_page(self, conn, source_id, url, *, kind, status, reason=None, content_sha=None, etag=None, last_modified=None,
                        version_id=None, knowledge_source_id=None, title=None):
        await conn.execute("""INSERT INTO knowledge_crawl_page(source_id,tenant_id,url,kind,content_sha,etag,last_modified,status,reason,version_id,knowledge_source_id,title)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
            ON CONFLICT (source_id,url) DO UPDATE SET kind=EXCLUDED.kind, status=EXCLUDED.status, reason=EXCLUDED.reason, last_seen_at=clock_timestamp(),
              content_sha=COALESCE(EXCLUDED.content_sha, knowledge_crawl_page.content_sha), etag=COALESCE(EXCLUDED.etag, knowledge_crawl_page.etag),
              last_modified=COALESCE(EXCLUDED.last_modified, knowledge_crawl_page.last_modified),
              version_id=COALESCE(EXCLUDED.version_id, knowledge_crawl_page.version_id),
              knowledge_source_id=COALESCE(EXCLUDED.knowledge_source_id, knowledge_crawl_page.knowledge_source_id),
              title=COALESCE(EXCLUDED.title, knowledge_crawl_page.title)""",
            source_id, self.tenant, url, kind, content_sha, etag, last_modified, status, reason, version_id, knowledge_source_id, title)

    async def start_run(self, conn, source_id, *, trigger, dry_run):
        identifier = generate_uuid7()
        await conn.execute("INSERT INTO knowledge_crawl_run(id,tenant_id,source_id,trigger,dry_run,state) VALUES ($1,$2,$3,$4,$5,'RUNNING')",
                           identifier, self.tenant, source_id, trigger, dry_run)
        return identifier

    async def progress_run(self, conn, identifier, counts):
        await conn.execute("UPDATE knowledge_crawl_run SET counts=$2::jsonb WHERE id=$1 AND state='RUNNING'", identifier, json.dumps(counts))

    async def finish_run(self, conn, identifier, state, counts, decisions, error=None):
        await conn.execute("""UPDATE knowledge_crawl_run SET state=$2, counts=$3::jsonb, decisions=$4::jsonb, error=$5, finished_at=clock_timestamp() WHERE id=$1""",
                           identifier, state, json.dumps(counts), json.dumps(decisions, default=str), error)

    async def runs(self, conn, source_id, *, limit=20):
        rows = await conn.fetch("SELECT * FROM knowledge_crawl_run WHERE tenant_id=$1 AND source_id=$2 ORDER BY started_at DESC LIMIT $3", self.tenant, source_id, limit)
        result = []
        for row in rows:
            value = dict(row)
            for name in ("counts", "decisions"):
                if isinstance(value[name], str):
                    value[name] = json.loads(value[name])
            result.append(value)
        return result

    async def close_interrupted(self, conn, source_id):
        """Runs that never ended. The caller holds the lock of the source, so none of them is still at work."""
        await conn.execute("""UPDATE knowledge_crawl_run SET state='FAILED', error='INTERRUPTED', finished_at=clock_timestamp()
            WHERE tenant_id=$1 AND source_id=$2 AND state='RUNNING'""", self.tenant, source_id)
