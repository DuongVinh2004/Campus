"""Explicit local entrypoint: inventory, fresh portable DB, API and durable worker.

Never selects a database from an application default. The local connection
record is created exclusively by bootstrap-local; no production target accepted.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "services/api/src"),
    str(ROOT / "services/worker/src"), str(ROOT / "packages/synthetic/src"),
    str(ROOT / ".tooling/knowledge-platform-20261023/site-packages")]
from campus247.infrastructure.knowledge.storage import FileKnowledgeStorage, ReadThroughKnowledgeStorage, checked_path
from knowledge_parser_runtime import resolve_parser_python
from runtime_routes import api_path_allowed, apply_security_headers, foreign_origin_write, is_served_path, not_found_response

STATE = checked_path(ROOT / "infra/local/knowledge-platform-20261023", ROOT)
PGROOT = checked_path(ROOT / ".tooling/knowledge-postgres-20261023/pgsql", ROOT)
CLUSTER = checked_path(ROOT / ".tooling/knowledge-postgres-20261023/cluster", ROOT)
CONNECTION = checked_path(STATE / "local-connection.json", ROOT)
DB_NAME, DB_PORT, TENANT = "campus247_knowledge_local_20261023", 55437, "huce-local-public"


def shared_secret(name):
    """A secret every API process of this runtime shares (a random value per process could not be verified by the
    others): created once with exclusive create, then read by all. Lives in the runtime state directory."""
    path = checked_path(STATE / name, ROOT)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        for _ in range(100):  # another process is still writing it
            value = path.read_text(encoding="ascii").strip()
            if len(value) == 64:
                return value
            time.sleep(0.05)
        raise RuntimeError("shared secret file is incomplete")
    value = secrets.token_hex(32)
    with os.fdopen(descriptor, "w", encoding="ascii") as stream:
        stream.write(value)
    return value


def retain(path, value):
    path = checked_path(path, ROOT)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)


def connection():
    value = json.loads(CONNECTION.read_text(encoding="utf-8"))
    if (value["host"], value["port"], value["database"], value["user"]) != (
        "127.0.0.1", DB_PORT, DB_NAME, "knowledge_owner"):
        raise ValueError("Only the task-owned loopback database is accepted")
    return value


def rehearsal_connection(manifest):
    """Explicit new test DB only; never replaces the retained/default connection."""
    import re
    manifest = checked_path(Path(manifest).absolute(), ROOT)
    value = json.loads(manifest.read_text(encoding="utf-8"))
    if (manifest.parent != ROOT / "infra/local/knowledge-automation-20261026"
        or value.get("status") != "passed" or value.get("revision") not in {"0020", "0021", "0022", "0023", "0024"}
        or not re.fullmatch(r"campus247_automation_20261026_[0-9a-f]{12}", value.get("database", ""))
        or value.get("host") != "127.0.0.1" or value.get("port") != DB_PORT):
        raise ValueError("Only an exact successful local rehearsal database manifest is accepted")
    return connection() | {"database": value["database"]}


def rehearsal_bundle_paths(manifest):
    """A complete explicit bundle never falls back to current actor/artifact data."""
    if not manifest:
        return None
    import re
    manifest = checked_path(Path(manifest).absolute(), ROOT)
    value = json.loads(manifest.read_text(encoding="utf-8"))
    if "restored_sqlite" not in value and "restored_artifact_store" not in value:
        return None
    rehearsal_connection(manifest)
    folder = checked_path(Path(value["backup_directory"]), ROOT)
    if (folder.parent != ROOT / "infra/local/knowledge-automation-20261026"
        or not re.fullmatch(r"restore-bundle-\d{8}T\d{12}", folder.name)
        or value.get("cross_store_capture_verified") is not True
        or value.get("restored_operational_artifacts_hash_checked") is not True
        or value.get("artifact_scope_tenant") != TENANT):
        raise ValueError("Only a verified complete scoped restore bundle is accepted")
    artifact_root = checked_path(Path(value["restored_artifact_store"]), ROOT)
    if artifact_root != folder / "artifact-restored" or not artifact_root.is_dir():
        raise ValueError("Restored artifact root is missing or outside the exact bundle")
    names = ("actor-state.sqlite3", "action-idempotency.sqlite3", "conversations.sqlite3")
    if set(value["restored_sqlite"]) != set(names):
        raise ValueError("All restored SQLite stores must be explicitly bound")
    paths = {}
    for name in names:
        path = checked_path(Path(value["restored_sqlite"][name]), ROOT)
        if path != folder / ("restored-"+name) or not path.is_file():
            raise ValueError("Restored SQLite file is missing or outside the exact bundle")
        paths[name] = path
    return {"artifacts":artifact_root, **paths}


def inventory():
    rows = []
    for directory in ("huce-public-20261013", "huce-faq-20261013", "huce-document-pipeline", "huce-discovery-20261020"):
        base = checked_path(ROOT / "data" / directory, ROOT)
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            checked_path(path, ROOT)
            if path.is_file():
                checksum = hashlib.sha256()
                with path.open("rb") as stream:
                    while block := stream.read(1024*1024):
                        checksum.update(block)
                rows.append({"path": str(path.relative_to(ROOT)), "sha256": checksum.hexdigest(), "bytes": path.stat().st_size})
    ports = {}
    for port in (5432, 5433, DB_PORT, 8000, 8001, 8015, 3000, 3001, 3015, 18081, 18082):
        with socket.socket() as client:
            client.settimeout(.3)
            ports[port] = client.connect_ex(("127.0.0.1", port)) == 0
    from campus247_worker.knowledge import available_memory
    report = {"at": datetime.now(UTC).isoformat(), "workspace": str(ROOT), "python": sys.version,
        "ports": ports, "available_memory_bytes": available_memory(), "files": rows,
        "input_file_count": len(rows), "input_byte_count": sum(r["bytes"] for r in rows),
        "legacy_binding": "sources UI -> synthetic service catalog; advanced chat -> file PublicHybridKnowledgeStore",
        "target_binding": f"sources UI -> platform API -> {DB_NAME} PostgreSQL releases -> shared BGE -> existing chat graph",
        "git_status": subprocess.run(["git", "status", "--short"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout,
        "model_smoke": "not measured by inventory", "active_citation_baseline": "no legacy API listener at initial inspection"}
    target = STATE / ("inventory-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f") + ".json")
    retain(target, report)
    print(json.dumps({"inventory": str(target), "files": len(rows), "bytes": report["input_byte_count"], "ports": ports}))


def set_first_password(postgres, cluster, password):
    """Give a new cluster its owner's password before it ever listens, so no copy of it is left in a file for initdb.

    initdb made the cluster refuse everyone; single-user mode reads the password from the pipe, then logins need it.
    """
    subprocess.run([str(postgres), "--single", "-D", str(cluster), "postgres"], cwd=ROOT, check=True,
        input=f"ALTER ROLE knowledge_owner PASSWORD '{password}'\n".encode(), stdout=subprocess.DEVNULL)
    rules = Path(cluster) / "pg_hba.conf"
    rules.write_text("".join(line if line.startswith("#") else re.sub(r"\breject\s*$", "scram-sha-256\n", line)
        for line in rules.read_text(encoding="utf-8").splitlines(keepends=True)), encoding="utf-8")


async def bootstrap_local():
    if CONNECTION.exists() or CLUSTER.exists():
        raise ValueError("Fresh database targets required; retained state is never reinitialized")
    if not (PGROOT / "bin/initdb.exe").is_file():
        raise ValueError("Run the optional portable acquisition/build first")
    # Install exactly three newly built extension files, never a wildcard install/overwrite.
    extension = checked_path(ROOT / ".tooling/knowledge-postgres-20261023/pgvector-0.8.7", ROOT)
    for source, destination in (
        (extension / "vector.dll", PGROOT / "lib/vector.dll"),
        (extension / "vector.control", PGROOT / "share/extension/vector.control"),
        (extension / "sql/vector--0.8.7.sql", PGROOT / "share/extension/vector--0.8.7.sql"),
    ):
        source, destination = checked_path(source, ROOT), checked_path(destination, ROOT)
        content = source.read_bytes()
        with destination.open("xb") as stream:
            stream.write(content)
    STATE.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(36)
    subprocess.run([str(PGROOT / "bin/initdb.exe"), "-D", str(CLUSTER), "--no-clean", "--encoding=UTF8",
        "--locale=C", "--username=knowledge_owner", "--auth=reject"], cwd=ROOT, check=True)
    set_first_password(PGROOT / "bin/postgres.exe", CLUSTER, password)
    with socket.socket() as client:
        if client.connect_ex(("127.0.0.1", DB_PORT)) == 0:
            raise ValueError("Target port already occupied; existing listener preserved")
    subprocess.run([str(PGROOT / "bin/pg_ctl.exe"), "-D", str(CLUSTER), "-l", str(STATE / "postgres-first-start.log"),
        "-o", f"-h 127.0.0.1 -p {DB_PORT} -c shared_buffers=128MB -c max_connections=20 -c log_min_error_statement=panic", "start"], cwd=ROOT, check=True)
    import asyncpg
    parameters = {"host": "127.0.0.1", "port": DB_PORT, "user": "knowledge_owner", "password": password}
    conn = await asyncpg.connect(**parameters, database="postgres")
    try:
        if await conn.fetchval("SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname=$1)", DB_NAME):
            raise ValueError("Database name already exists; no existing data will be changed")
        await conn.execute('CREATE DATABASE "campus247_knowledge_local_20261023"')
    finally:
        await conn.close()
    parameters["database"] = DB_NAME
    conn = await asyncpg.connect(**parameters)
    try:
        await conn.execute("CREATE EXTENSION vector")
        await conn.execute("CREATE EXTENSION btree_gist")
    finally:
        await conn.close()
    retain(CONNECTION, parameters)
    print(json.dumps({"database_created": DB_NAME, "port": DB_PORT, "cluster": str(CLUSTER), "credentials_printed": False}))


# The newest schema, the one this code is written for. `migrate --revision latest` goes there (infra/cloud/deploy.py runs it after the
# backup); tests/operations/test_deploy.py keeps it equal to the head of the migration files. A migration only adds, so that the
# release before it still starts when a deploy is taken back.
SCHEMA_HEAD = "0034"
MIGRATION_TARGETS = ("0018", "0022", "0023", "0024", SCHEMA_HEAD)


def migrate(revision="0018"):
    if revision not in MIGRATION_TARGETS:
        raise ValueError("Explicit reviewed local migration revision required")
    value = connection()
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.engine import URL
    url = URL.create("postgresql+asyncpg", username=value["user"], password=value["password"],
                     host=value["host"], port=value["port"], database=value["database"])
    config = Config(str(ROOT / "services/api/alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
    command.upgrade(config, revision)
    if revision == "0018":
        asyncio.run(backfill_known_inputs())
    print(json.dumps({"migration": revision, "database": DB_NAME, "destructive": False}))


async def backfill_known_inputs():
    """Add metadata only for this task's known normalized-text processor, never infer legacy inputs."""
    import asyncpg
    from campus247.application.knowledge.platform_models import PROCESSOR, EMBED_MODEL, EMBED_REVISION, digest
    from campus247.infrastructure.retrieval.public_knowledge import normalized
    conn = await asyncpg.connect(**connection())
    try:
        rows = await conn.fetch("""SELECT c.id,c.content_text FROM knowledge_chunk c
            JOIN knowledge_ingest_version x ON x.version_id=c.document_version_id
            WHERE x.processor_profile=$1 AND c.embedding_model_version=$2
            AND NOT EXISTS(SELECT 1 FROM knowledge_chunk_input i WHERE i.chunk_id=c.id)""", PROCESSOR, EMBED_MODEL+"@"+EMBED_REVISION)
        async with conn.transaction():
            for row in rows:
                value = normalized(row["content_text"])
                await conn.execute("""INSERT INTO knowledge_chunk_input
                    (chunk_id,index_text,input_sha256,processor_profile,provenance)
                    VALUES ($1,$2,$3,$4,'{"binding":"known processor input retained additively"}'::jsonb) ON CONFLICT DO NOTHING""",
                    row["id"],value,digest(value.encode()),PROCESSOR)
    finally:
        await conn.close()


def models():
    import httpx
    from campus247.application.knowledge.platform_models import EMBED_MODEL, EMBED_REVISION, RERANK_MODEL, RERANK_REVISION
    from campus247.infrastructure.retrieval.tei import TEIEmbeddingAdapter, TEIRerankerAdapter
    from campus247.ports.embedding import EmbeddingProfile
    from campus247.ports.reranker import RerankerProfile
    embedding = TEIEmbeddingAdapter(EmbeddingProfile(EMBED_MODEL, EMBED_REVISION, 1024, batch_limit=1, timeout_ms=30000),
        # Plain HTTP on loopback: no TLS, so no certificate store to load for every client.
        lambda: httpx.AsyncClient(base_url="http://127.0.0.1:18081", trust_env=False, follow_redirects=False, verify=False))
    reranker = TEIRerankerAdapter(RerankerProfile(RERANK_MODEL, RERANK_REVISION, 6, 10000),
        lambda: httpx.AsyncClient(base_url="http://127.0.0.1:18082", trust_env=False, follow_redirects=False))
    return embedding, reranker


# Accounting-only snapshots per namespace: (monotonic time, value). Every chat turn asks for the budget, and reading it
# lists the model server's record folder (tens of thousands of files, one more per inference) on the event loop: about
# 1 s per call on the cloud copy (load test 2026-12-16). In accounting-only mode the answer never limits a turn
# (remaining_inferences is None), so a snapshot at most this old is used; the binding check reruns with each refresh.
BUDGET_SNAPSHOT_SECONDS = 60
ANNOUNCEMENT_PATH = re.compile(r"announcements/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")
_budget_snapshots: dict[str, tuple[float, dict]] = {}
_budget_refreshing: set[str] = set()


def _read_budget(namespace, policy):
    from model_usage_accounting import native_snapshot
    latest=native_snapshot(namespace, lambda p: checked_path(p, ROOT))
    if policy["aggregate_limits"]!="removed" or any(v is not None for v in latest["caps"].values()):
        raise ValueError("Accounting-only runtime binding mismatch")
    value={"remaining_inferences":None,"inference_cap":None,"status":"ACCOUNTING_ONLY",
        "usage_counts":latest["counts"]}
    _budget_snapshots[str(namespace)]=(time.monotonic(), value)
    return value


def _refresh_budget_beside(loop, namespace, policy):
    """One rescan at a time in a worker thread. A failed one drops the snapshot, so the next caller reads in place and
    gets the error."""
    key=str(namespace)
    if key in _budget_refreshing:
        return
    _budget_refreshing.add(key)

    def refresh():
        try:
            _read_budget(namespace, policy)
        except Exception as error:  # noqa: BLE001 -- reported again to the next caller
            import logging
            _budget_snapshots.pop(key, None)
            logging.getLogger("campus247.models").warning("model_budget_refresh_failed kind=%s", type(error).__name__)
        finally:
            _budget_refreshing.discard(key)

    loop.run_in_executor(None, refresh)


def model_budget():
    policy_path=checked_path(STATE / "model-accounting.json", ROOT)
    if policy_path.is_file():
        policy=json.loads(policy_path.read_text(encoding="utf-8"))
        namespace=checked_path(ROOT / policy["native_namespace"], ROOT)
        if not namespace.is_dir():
            # A restored policy can name a directory of another machine. The model server writes its records to the
            # newest infra/local/campus-run-*/models (infra/cloud/start_models.sh picks its predecessor the same way).
            live=sorted((ROOT / "infra/local").glob("campus-run-*/models"))
            if live:
                namespace=checked_path(live[-1], ROOT)
        cached=_budget_snapshots.get(str(namespace))
        if cached is not None:
            loop=None
            if time.monotonic()-cached[0]>=BUDGET_SNAPSHOT_SECONDS:
                try:
                    loop=asyncio.get_running_loop()
                except RuntimeError:  # a script: read the current numbers below
                    return json.loads(json.dumps(_read_budget(namespace, policy)))
                # On the API's event loop the old snapshot is answered and the folder is listed beside it.
                _refresh_budget_beside(loop, namespace, policy)
            return json.loads(json.dumps(cached[1]))
        return json.loads(json.dumps(_read_budget(namespace, policy)))
    namespace=checked_path(ROOT / "infra/local/rag-advanced-models-20261013-18", ROOT)
    reservations=sorted(namespace.glob("native-*-reservation.json"))
    if not reservations:
        return {"remaining_inferences":0,"status":"UNKNOWN"}
    latest=json.loads(checked_path(reservations[-1],ROOT).read_text(encoding="utf-8"))
    return {"remaining_inferences":max(0,latest["caps"]["inference"]-latest["counts"]["inference"]),
        "inference_cap":latest["caps"]["inference"],"status":"BOUNDED_EXISTING_LEDGER"}


async def components(*, rehearsal=None, learning_rehearsal=None):
    import asyncpg
    from campus247.application.knowledge.platform import KnowledgePlatform
    from campus247.bootstrap.settings import Settings
    from campus247.domain.action.confirmation import ConfirmationTokenService
    from campus247.infrastructure.knowledge.repository import KnowledgeRepository
    from campus247.infrastructure.knowledge.runtime import KnowledgeReleaseRuntime
    value = (learning_rehearsal.connection() if learning_rehearsal else
             rehearsal_connection(rehearsal) if rehearsal else connection())
    pool = await asyncpg.create_pool(**value, min_size=1, max_size=5, command_timeout=15,
        init=learning_rehearsal.verify_connection if learning_rehearsal else None)
    async with pool.acquire() as conn:
        revision = await conn.fetchval("SELECT version_num FROM alembic_version")
        accepted_revisions = {"0025", "0026", "0027", "0028", "0029", "0030", "0031", "0032", "0033", "0034"} if learning_rehearsal else ({"0020", "0021", "0022", "0023", "0024"} if rehearsal else {"0017", *MIGRATION_TARGETS})
        if revision not in accepted_revisions:
            raise ValueError("Apply additive platform migrations before running services")
        if rehearsal and revision != json.loads(Path(rehearsal).read_text(encoding="utf-8"))["revision"]:
            raise ValueError("Rehearsal schema differs from the explicit receipt")
        if await conn.fetchval("SELECT current_database()") != value["database"]:
            raise ValueError("Database identity mismatch")
    scoped_settings = ({"rag_engine": "v1", "parallel_classify": False, "AGENT_RUN_STORAGE_MODE": "disabled",
                        "AGENT_RUN_SQLITE_PATH": None, "CONVERSATION_STORAGE_MODE": "ephemeral",
                        "CONVERSATION_SQLITE_PATH": None, "CONFIRMATION_SIGNING_KEY": secrets.token_hex(32),
                        "IDENTITY_SECRET_KEY": secrets.token_hex(32)}
                       if learning_rehearsal else {})
    settings = Settings(_env_file=None, ENVIRONMENT="development", DEMO_MODE=True,
        OPENAI_API_KEY=None, GEMINI_API_KEY=None, DEEPSEEK_API_KEY=None,
        DATABASE_URL=__import__("sqlalchemy").engine.URL.create("postgresql+asyncpg", username=value["user"],
            password=value["password"], host=value["host"], port=value["port"], database=value["database"]).render_as_string(hide_password=False),
        # Every API process of the runtime must verify the confirmation tokens any other minted, so the key is one
        # persistent random secret in the runtime state directory (the built-in default is a fixed public string).
        **{"CONFIRMATION_SIGNING_KEY": shared_secret("confirmation-signing.key"),
           "IDENTITY_SECRET_KEY": shared_secret("identity-secret.key"), **scoped_settings})
    settings.refuse_default_keys()
    repository = KnowledgeRepository(pool, TENANT)
    bundle = ({"artifacts": learning_rehearsal.directory / "artifacts"} if learning_rehearsal
              else rehearsal_bundle_paths(rehearsal))
    storage = (FileKnowledgeStorage(ROOT, bundle["artifacts"]) if bundle else
        ReadThroughKnowledgeStorage(ROOT, STATE / "rehearsals" / value["database"] / "artifacts", STATE / "artifacts") if rehearsal else FileKnowledgeStorage(ROOT, STATE / "artifacts"))
    from campus247.bootstrap.scanner import scanner_from_environment
    storage.scanner = scanner_from_environment()  # every original is scanned before it is registered (None: not configured)
    platform = KnowledgePlatform(repository, storage, ConfirmationTokenService(settings.CONFIRMATION_SIGNING_KEY))
    # Several API processes: share the agent write-flow's signing key (derived for that purpose only) and its previews.
    from campus247.agent.tools.write_flow import configure_shared_state
    configure_shared_state(checked_path(STATE / "write-previews.sqlite3", ROOT), hashlib.sha256(
        b"write-flow:" + bytes.fromhex(settings.CONFIRMATION_SIGNING_KEY)).digest())
    platform.operational = True
    platform.runtime_environment = "rehearsal" if rehearsal or learning_rehearsal else "operational"
    platform.model_budget = model_budget
    # The first reading lists the whole record folder: take it now, off the loop, so that no request pays for it.
    with contextlib.suppress(Exception):  # a broken binding is still reported by the request that reads it
        await asyncio.to_thread(model_budget)
    embedding, reranker = models()
    runtime = KnowledgeReleaseRuntime(platform, embedding, reranker, instance_id="knowledge-local-api")
    return pool, settings, platform, runtime


def worker_feature_service(state=None):
    """Read-only view of the API's feature flags for the ingestion worker (no admin actions run here)."""
    from campus247.application.features.service import FeatureService
    from campus247.infrastructure.feature_profile import load_feature_profile
    from campus247.infrastructure.repositories.sqlite_feature_flags import FeatureStore
    profile = os.environ.get("CAMPUS247_PROFILE", "local")
    return FeatureService(store=FeatureStore(checked_path((state or STATE) / "feature-flags.sqlite3", ROOT)),
        profile_values=load_feature_profile(profile, ROOT / "infra/profiles"), env=dict(os.environ), profile=profile)


def ocr_adapter(storage):
    """The Vietnamese text recognition installed on this machine: the bundled Node.js engine on Windows, the `tesseract` program
    elsewhere. None when there is none: the worker still handles every file that carries its own text."""
    log = logging.getLogger("campus247.worker")
    try:
        if os.name == "nt":
            from campus247_worker.knowledge_ocr import LocalOcrAdapter
            from advanced_rag_frontend import NODE
            return LocalOcrAdapter(storage, node=NODE, package_root=NODE.parents[1] / "package.json")
        from campus247_worker.knowledge_ocr_tesseract import TesseractOcr, find_tesseract
        program = find_tesseract()
        if program is not None:
            return TesseractOcr(storage, executable=program)
        log.warning("ocr_unavailable reason=NOT_INSTALLED scanned documents will ask for a file with text")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        log.warning("ocr_unavailable reason=%s scanned documents will ask for a file with text", type(error).__name__)
    return None


def models_probe(url="http://127.0.0.1:18081/info", *, keep_seconds=15.0):
    """Whether the embedding server answers. A yes is kept for a while, a no is asked again every time."""
    import httpx
    last_yes = [float("-inf")]

    async def ready():
        if time.monotonic() - last_yes[0] < keep_seconds:
            return True
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=3, verify=False) as client:  # loopback, plain HTTP
                answered = (await client.get(url)).status_code == 200
        except httpx.HTTPError:
            answered = False
        if answered:
            last_yes[0] = time.monotonic()
        return answered
    return ready


async def work(once=False, *, rehearsal=None, heartbeat_file=None):
    from campus247_worker.knowledge import KnowledgeIngestionWorker
    from knowledge_worker_loop import ErrorLog, serve_worker
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per embedded passage otherwise
    if heartbeat_file:
        heartbeat_file = checked_path(Path(heartbeat_file).absolute(), ROOT)
        if heartbeat_file.parent.parent != STATE or not heartbeat_file.parent.name.startswith("resume-") or heartbeat_file.name != "worker-health.jsonl":
            raise ValueError("Exact new retained runtime worker pulse path required")
    parser_python = resolve_parser_python(ROOT)
    pool, _, platform, runtime = await components(rehearsal=rehearsal)
    worker = KnowledgeIngestionWorker(platform.repo, platform.storage, runtime.embedding, owner="worker-" + str(uuid4()),
        parser_python=parser_python, platform=platform, ocr_adapter=ocr_adapter(platform.storage))
    worker.clear_scratch()
    from campus247.agent.guardrails.prompt_injection import PromptInjectionDetector
    from campus247.agent.prompts.composer import TrustDomain
    from campus247.application.knowledge.auto_publication import AutoPublicationService
    from campus247.infrastructure.knowledge.auto_publication_store import AutoPublicationStore
    from campus247.infrastructure.knowledge.index_builder import SubprocessIndexBuilder
    detector = PromptInjectionDetector()
    # AG1 knowledge-ops agent (CAMPUS247_AGENT_KNOWLEDGE_OPS=shadow|on): advisory review of each new document through the
    # same paid gateway sidecar and its retained bounds; it never changes a document's state.
    from campus247.application.agents.modes import mode as agent_mode
    agent_review = review_store = None
    if agent_mode("knowledge_ops") != "off" and os.environ.get("CAMPUS247_GATEWAY_URL") and os.environ.get("CAMPUS247_GATEWAY_TOKEN_FILE"):
        from campus247.application.agents.knowledge_ops import KnowledgeOpsAgent
        from campus247.infrastructure.knowledge.agent_review_store import AgentReviewStore
        from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
        try:
            agent_review = KnowledgeOpsAgent(RemoteGateway(os.environ["CAMPUS247_GATEWAY_URL"], read_token(os.environ["CAMPUS247_GATEWAY_TOKEN_FILE"])))
            review_store = AgentReviewStore(checked_path(STATE / "agent-reviews", ROOT))
        except (OSError, ValueError) as error:  # the gateway has not been started yet: documents are read without its remarks
            agent_review = review_store = None
            logging.getLogger("campus247.ingestion").warning("knowledge_ops_agent_unavailable kind=%s; restart the worker once the gateway runs", type(error).__name__)
    auto = AutoPublicationService(platform, AutoPublicationStore(platform.repo),
        scan_text=lambda text: detector.scan(text, TrustDomain.RETRIEVED_EVIDENCE).is_injection,
        index_builder=SubprocessIndexBuilder(ROOT),
        baseline_index=ROOT / os.environ.get("CAMPUS247_RAG_V2_INDEX", "data/rag_v2_index/embedded2"),
        agent_review=agent_review, review_store=review_store,
        keep_builds=int(os.environ.get("CAMPUS247_RAG_V2_KEEP_BUILDS", "0") or 0))
    from campus247.application.knowledge.crawl.service import CrawlService
    from campus247.infrastructure.knowledge.crawl_fetch import PublicPageFetcher
    from campus247.infrastructure.knowledge.crawl_store import CrawlStore
    from campus247.infrastructure.knowledge.google_drive import GoogleDriveFiles, read_key
    file_host = None  # without the key, a file that a school page shows from Google Drive is named in the report for a person
    if os.environ.get("CAMPUS247_GOOGLE_DRIVE_KEY_FILE"):
        try:
            file_host = GoogleDriveFiles(read_key(os.environ["CAMPUS247_GOOGLE_DRIVE_KEY_FILE"]))
        except (OSError, ValueError) as error:
            logging.getLogger("campus247.ingestion").warning("google_drive_key_unavailable kind=%s; files on Google Drive are left to a person", type(error).__name__)
    crawl = CrawlService(platform, auto, CrawlStore(platform.repo), PublicPageFetcher(), file_host=file_host)
    features = worker_feature_service()
    failed = ErrorLog()

    async def publish_status(state):
        await auto.store.ensure()
        async with platform.repo.pool.acquire() as conn:
            await auto.store.worker_beat(conn, worker.owner, state)

    class Ticks:
        """One entry for everything the ingestion loop does between jobs; a failing part never stops the others.
        Each part runs only while its feature (knowledge.auto_publication, knowledge.crawl) is on, read from the same
        flag store as the API, so switching a feature off on the admin page stops it here too."""
        async def tick(self):
            for job, part in (("auto_publication", auto), ("crawl", crawl)):
                try:
                    if features.job_enabled(job):
                        await part.tick()
                except Exception as error:  # noqa: BLE001 -- logged; the other part still runs and the next tick retries
                    failed(job, error)
    try:
        await serve_worker(worker, rehearsal_connection(rehearsal)["database"] if rehearsal else DB_NAME,
            heartbeat_file, once=once, auto=None if rehearsal else Ticks(), models_ready=models_probe(),
            publish_status=None if rehearsal else publish_status)
    finally:
        await crawl.stop()  # it holds a connection: the pool would wait for the end of the whole run, and so does an index build
        await auto.stop()
        await pool.close()


async def make_app(*, generation=False, frontend_port=None, rehearsal=None, learning_rehearsal=None, api_port=8015):
    learning_flag = os.environ.get("CAMPUS_LEARNING_ENABLED", "true").lower()
    if learning_flag not in {"true", "false"}:
        raise ValueError("CAMPUS_LEARNING_ENABLED must be true or false")
    if learning_rehearsal:
        from learning_campus_rehearsal import LearningCampusRehearsal
        if (rehearsal or generation or api_port == 8015 or frontend_port == 3015
                or os.environ.get("CAMPUS_LEARNING_AI_ENABLED", "false").lower() != "false"):
            raise ValueError("Learning rehearsal must be isolated from the retained runtime and provider")
        learning_rehearsal = LearningCampusRehearsal.load(learning_rehearsal, ROOT)
    if not learning_rehearsal and os.environ.get("CAMPUS247_RAG_ENGINE", "v1") == "v2":
        index_dir = Path(os.environ.get("CAMPUS247_RAG_V2_INDEX", "data/rag_v2_index"))
        index_dir = checked_path(index_dir if index_dir.is_absolute() else ROOT / index_dir, ROOT)
        if not index_dir.is_dir():
            raise ValueError("RAG_V2_INDEX_MISSING: configure CAMPUS247_RAG_V2_INDEX")
    from contextlib import asynccontextmanager
    from fastapi import HTTPException, Query, Request
    from pydantic import BaseModel
    from starlette.responses import JSONResponse, Response
    from campus247.bootstrap.app import create_app
    from campus247.application.retrieval.context import RetrievalContextFactory, ResolvedRetrievalScope
    from campus247.infrastructure.repositories.sqlite_conversations import SQLiteConversationRepository
    from campus247.ports.llm import LlmResponse, LlmResponseStatus
    from campus247.infrastructure.identity.local_owner import LocalOwnerIdentityAdapter
    from campus247.infrastructure.identity.local_student import LocalCampusIdentityAdapter, LocalStudentIdentityAdapter
    pool, settings, platform, runtime = await components(rehearsal=rehearsal, learning_rehearsal=learning_rehearsal)
    if learning_rehearsal:
        runtime.instance_id = f"knowledge-local-learning-rehearsal-{api_port}"
    elif settings.rag_engine == "v2":
        runtime.instance_id = f"knowledge-local-api-v2-{api_port}"
    platform.operational = True
    identity_root = learning_rehearsal.directory if learning_rehearsal else STATE
    owner_path = identity_root / ("owner/identity.json" if learning_rehearsal else "owner-identity.json")
    student_path = identity_root / ("student/identity.json" if learning_rehearsal else "student-identity.json")
    owner_adapter = LocalOwnerIdentityAdapter(checked_path(owner_path, ROOT), TENANT)
    owner_adapter.directory()  # Explicitly provisioned account required; no synthetic fallback.
    learning_service, learning_adapter = None, None
    learning_config_override = (str(identity_root / "learning/config.json") if learning_rehearsal
                                else os.environ.get("CAMPUS_LEARNING_CONFIG"))
    learning_config = Path(learning_config_override) if learning_config_override else ROOT / "infra/local/learning-materials-20261104-01/config.json"
    if learning_flag == "true" and (learning_config_override or learning_config.is_file()):
        from campus247.bootstrap.learning import load_local_learning
        verified_learning_database = await pool.fetchval("SELECT current_database()")
        verified_learning_revision = await pool.fetchval("SELECT version_num FROM alembic_version")
        learning_service, learning_adapter = load_local_learning(learning_config, workspace=ROOT, tenant_id=TENANT,
            postgres_pool=pool, verified_database_name=verified_learning_database, verified_schema_revision=verified_learning_revision)
    from campus247.infrastructure.identity.local_staff import LocalStaffIdentityAdapter
    from campus247.infrastructure.identity.login_throttle import SharedLoginThrottle
    staff_adapter = LocalStaffIdentityAdapter(checked_path(identity_root / "staff-identity.json", ROOT), TENANT)
    from campus247.infrastructure.identity.local_directory import LocalDirectoryIdentityAdapter
    # Simulated demo semester accounts (students, support officers); absent file = no extra accounts.
    directory_adapter = LocalDirectoryIdentityAdapter(checked_path(identity_root / "campus-directory.json", ROOT), TENANT)
    campus_adapter = LocalCampusIdentityAdapter(owner_adapter,
        LocalStudentIdentityAdapter(checked_path(student_path, ROOT), TENANT), learning=learning_adapter, staff=staff_adapter,
        directory=directory_adapter, throttle=SharedLoginThrottle(checked_path(identity_root / "login-throttle.sqlite3", ROOT)))
    from campus247.infrastructure.identity.sign_in_log import SignInLog
    sign_in_log = SignInLog(checked_path(identity_root / "sign-in-log.sqlite3", ROOT))
    campus_adapter.is_usual = sign_in_log.is_usual
    if learning_service is not None:
        learning_service.directory = campus_adapter.learning_directory
    from campus247.infrastructure.repositories.sqlite_actor_state import SQLiteActorStateStore
    bundle = ({name: identity_root / name for name in ("actor-state.sqlite3", "action-idempotency.sqlite3", "conversations.sqlite3")}
              if learning_rehearsal else rehearsal_bundle_paths(rehearsal))
    actor_database=bundle["actor-state.sqlite3"] if bundle else checked_path(STATE / "actor-state.sqlite3",ROOT)
    if not bundle:
        actor_marker=checked_path(STATE / "actor-storage-initialized.json",ROOT)
        if actor_marker.exists() and not actor_database.exists():
            raise RuntimeError("Durable actor storage missing; refuse an empty revocation/consent store")
        if not actor_marker.exists():
            # Exclusive creation also prevents adopting an unrelated pre-existing store.
            with actor_database.open("xb"):
                pass
        SQLiteActorStateStore(actor_database)
        if not actor_marker.exists():
            retain(actor_marker,{"database":"actor-state.sqlite3","scope":TENANT,"fallback":False})
    settings=type(settings)(_env_file=None,**(settings.model_dump() | {
        "ACTOR_STATE_STORAGE_MODE":"sqlite","ACTOR_STATE_SQLITE_PATH":actor_database,
        "CONSENT_STORAGE_MODE":"sqlite","CONSENT_SQLITE_PATH":actor_database}))

    class LocalScope:
        def resolve(self, identity):
            from campus247.application.retrieval.context import reading_audiences
            return ResolvedRetrievalScope(TENANT, "HUCE", reading_audiences(identity.roles),
                frozenset({identity.faculty_code or "FIT"}), frozenset({"PUBLIC"}))

    class UnavailableGateway:
        async def generate(self, request):
            return LlmResponse(LlmResponseStatus.FAILED, "disabled", "generation-not-enabled")

    gateway = UnavailableGateway()
    verifier = None
    if generation:
        import logging
        class GateDiagnostics(logging.Handler):
            def emit(self, record):
                value = getattr(record, "gate_diagnostic", None)
                if isinstance(value, dict):
                    print(json.dumps({"gate_diagnostic": value}), flush=True)
        gate_logger = logging.getLogger("campus247.evidence_gate")
        gate_logger.setLevel(logging.INFO)
        gate_logger.propagate = False  # its handler writes the whole line
        gate_logger.addHandler(GateDiagnostics())
        from campus247.application.retrieval.semantic_support import SemanticClaimVerifier
        if os.environ.get("CAMPUS247_GATEWAY_URL"):
            # Several API processes share one paid gateway: it runs as a sidecar that owns the credential, the ledger
            # lease, the budget and the spend cap. This process can reach the provider only through it.
            from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
            gateway = RemoteGateway(os.environ["CAMPUS247_GATEWAY_URL"], read_token(os.environ["CAMPUS247_GATEWAY_TOKEN_FILE"]))
        else:
            from run_public_rag import Gateway
            from multi_agent_live_resources import restore_paid
            class RetainedGateway(Gateway):
                json_mode = True
                def _restore_budget(self, snapshot, pending):
                    return restore_paid(snapshot, pending)
            gateway = RetainedGateway()  # Retains paid accounting, lease and egress controls.
        verifier = SemanticClaimVerifier(gateway)
    learning_ai_flag = os.environ.get("CAMPUS_LEARNING_AI_ENABLED", "false").lower()
    if learning_ai_flag not in {"true", "false"}:
        raise ValueError("CAMPUS_LEARNING_AI_ENABLED must be true or false")
    if learning_ai_flag == "true":
        if not generation:
            raise ValueError("Learning AI requires the explicitly enabled guarded generation runtime")
        from campus247.bootstrap.learning import configure_learning_ai
        configure_learning_ai(learning_service, gateway, enabled=True)
        # The lecture assistant reuses the local bge-m3 server for dense search inside one lecture; vectors stay on this
        # machine, next to the learning blobs (not inside the blob folder, whose size is the storage quota).
        from campus247.infrastructure.learning.lecture_embeddings import LectureEmbedder
        learning_service.study_embedder = LectureEmbedder(runtime.embedding, learning_service.blobs.root.parent / "lecture-index")
    factory = RetrievalContextFactory(scope_resolver=LocalScope(), configured_tenant_id=TENANT, configured_campus_id="HUCE")
    # Feature flags (F0): values from the profile file, the legacy environment variables and admin overrides saved in the state folder.
    from campus247.application.features.service import FeatureService
    from campus247.features.registry import feature_for_page
    from campus247.infrastructure.feature_profile import load_feature_profile
    from campus247.infrastructure.repositories.sqlite_feature_flags import FeatureStore
    feature_profile = os.environ.get("CAMPUS247_PROFILE", "local")
    wired_features = {"learning.core"} if learning_service is not None else set()
    if learning_ai_flag == "true":
        wired_features.add("learning.ai_explanations")
    if os.environ.get("CAMPUS247_OIDC_CONFIG"):
        wired_features.add("identity.oidc")
    feature_service = FeatureService(
        store=FeatureStore(checked_path(identity_root / "feature-flags.sqlite3", ROOT)),
        profile_values=load_feature_profile(feature_profile, ROOT / "infra/profiles"), env=dict(os.environ),
        wired=frozenset(wired_features), signing_key=settings.CONFIRMATION_SIGNING_KEY, profile=feature_profile)
    from campus247.features import runtime as feature_runtime
    feature_runtime.install(feature_service)
    os.environ["CAMPUS247_IDEMPOTENCY_DB"] = str(bundle["action-idempotency.sqlite3"] if bundle else checked_path(STATE / "action-idempotency.sqlite3", ROOT))
    conversations = SQLiteConversationRepository(bundle["conversations.sqlite3"] if bundle else checked_path(STATE / "conversations.sqlite3", ROOT))
    from campus247.infrastructure.repositories.source_read_audit import SourceReadAudit
    from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
    ops_store = CampusOpsStore(checked_path(identity_root / "campus-ops.sqlite3", ROOT))
    app = create_app(runtime_settings=settings, citation_source_audit_writer=SourceReadAudit(ops_store), synthetic_tenant_id=TENANT, retrieval_context_factory=factory,
        knowledge_runtime=runtime, llm_gateway=gateway, claim_verifier=verifier,
        conversation_repository=conversations,
        identity_adapter_override=campus_adapter, feature_service=feature_service)
    app.router.routes[:] = [route for route in app.router.routes
        if getattr(route, "path", None) not in {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}]
    app.docs_url = app.redoc_url = app.openapi_url = None
    original_lifespan = app.router.lifespan_context
    from campus247.application.document_request.local_preparation import LocalPreparationService
    from campus247.presentation.local_preparation import create_local_preparation_router
    preparation_service = LocalPreparationService(app.state.actor_state_store, platform)
    app.include_router(create_local_preparation_router(preparation_service))
    # Durable campus operations (rooms, timetable, notifications, tickets, staff queue, admin overview).
    # The older in-memory demo routes for the same paths are removed so nothing writes to a volatile store.
    from campus247.application.campus_ops.service import CampusOpsService
    from campus247.presentation.campus_ops import create_campus_ops_router, register_ops_errors
    from campus247.infrastructure.repositories.business_calendar_file import load_business_calendar
    # Business calendar (SLA_CATALOG §6): working-time SLA and room closures. A demo calendar until a unit approves one.
    ops_service = CampusOpsService(ops_store,
                                   calendar=load_business_calendar(ROOT / "config/ops/business-calendar.json"))
    # Case attachments: scanned by the shared malware scanner before they are kept; no scanner = no file accepted.
    from campus247.application.campus_ops.attachments import TicketAttachmentService
    from campus247.infrastructure.repositories.ticket_attachment_files import FileAttachmentStorage
    from campus247.bootstrap.scanner import scanner_from_environment as ops_scanner
    ticket_attachments = TicketAttachmentService(ops_service, FileAttachmentStorage(checked_path(identity_root / "ticket-attachments", ROOT)),
                                                 ops_scanner())
    # Web Push (feature notifications.web_push, off by default): the VAPID key lives in the state directory; the subject
    # (a contact URL or mailto: the push services require) comes from the environment and is never invented here.
    from campus247.application.campus_ops.push import PushDispatcher, WebPushService
    from campus247.infrastructure.notifications.webpush import HttpPushSender, VapidKey, allowed_endpoint
    push_subject = os.environ.get("CAMPUS247_WEB_PUSH_SUBJECT", "").strip()
    vapid = VapidKey(checked_path(STATE / "webpush-vapid.pem", ROOT)) if push_subject else None
    push_service = WebPushService(ops_service.store, public_key=vapid.public_key if vapid else None, endpoint_allowed=allowed_endpoint,
                                  enabled=lambda: feature_service.enabled("notifications.web_push"),
                                  reason="" if vapid else "Máy chủ chưa bật gửi thông báo đẩy. Thông báo vẫn hiện trong ứng dụng.")
    push_dispatcher = PushDispatcher(ops_service.store, HttpPushSender(vapid, push_subject)) if vapid else None

    # Accounts (docs/ACADEMIC_RECORDS_PLAN_20261224.md sections 5.2 and 6.8): the JSON files stay as they are, what the web changed is
    # laid over them. Always on, whatever the switches say: with it off, a password somebody had replaced would work again.
    from campus247.application.accounts.profile import Profiles
    from campus247.application.accounts.service import Accounts
    from campus247.infrastructure.identity.account_overlay import AccountOverlay
    from campus247.infrastructure.identity.sign_in_log import network_of
    from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
    ensure_accounts_schema(ops_service.store)
    account_overlay = AccountOverlay(ops_service.store)
    campus_adapter.use_accounts(account_overlay)

    def department_names():  # the training office's tables are there only once it has been wired
        rows = ops_service.store.query("SELECT code, name FROM trn_departments WHERE deleted_at IS NULL ORDER BY name") if app.state.training else []
        return {r["code"]: r["name"] for r in rows}

    def programme_names():  # the newest cohort's curriculum names the field
        rows = ops_service.store.query("SELECT program_code, name FROM trn_curricula WHERE deleted_at IS NULL ORDER BY cohort") if app.state.training else []
        return {str(r["program_code"]): str(r["name"]) for r in rows}

    app.state.training = None
    account_service = Accounts(ops_service.store, people=campus_adapter.people, authenticate=campus_adapter.authenticate, network_of=network_of,
                               can_create=lambda: campus_adapter.directory is not None, departments=department_names, programmes=programme_names)
    account_profiles = Profiles(account_service)
    from campus247.application.accounts.second_step import SecondStep
    from campus247.infrastructure.identity.secret_box import SecretBox, shared_key
    second_step = SecondStep(account_service, SecretBox(shared_key(checked_path(identity_root / "second-step.key", ROOT))),
                             required=lambda: feature_service.enabled("account.second_step"))
    app.state.must_set_up_second_step = second_step.must_set_up
    ops_service.on_unlock = account_service.end_sessions
    app.state.must_change_password = account_overlay.must_change
    app.state.session_closed = account_service.closed

    def session_opened(actor, request):
        account_service.opened(actor, request.client.host if request.client else "", request.headers.get("user-agent", ""), account_service.mark())
    app.state.session_opened = session_opened

    def admin_accounts():
        """Every account for the administrator page and for UAM sole_approver: names, roles and codes, never a hash or a key."""
        return [{**{key: a.get(key) for key in ("subject_id", "display_name", "username", "roles", "code", "class_code", "source")},
                 **account_service.describe(a)} for a in campus_adapter.people()]

    # Separation of duties: a sole approver may approve their own item (audited); see access_matrix.sole_approver.
    ops_service.accounts = admin_accounts
    feature_service.names = ops_service.people_names  # the history of switches names who changed them
    platform.sole_approver = lambda actor: ops_service.sole_approver("knowledge.publish", actor)
    app.state.account_locked = ops_service.is_locked
    # FastAPI nests included routers, so route.path cannot be filtered; put the durable routes first so they
    # win, and the boundary middleware below rejects the volatile demo paths that remain behind them.
    ops_count = len(app.router.routes)
    app.include_router(create_campus_ops_router(ops_service, attachments=ticket_attachments, accounts=admin_accounts, push=push_service,
                                                sign_ins=sign_in_log.recent))
    from campus247.application.campus_ops.records import RecordsService
    from campus247.presentation.admin_records import create_admin_records_router
    records_service = RecordsService(ops_service)  # announcements and the training office join it where they are wired
    app.include_router(create_admin_records_router(records_service))
    # Requests about personal data: the queue of the system administrators, and each person's copy of their own data.
    import logging

    from campus247.application.privacy.consent import ServiceUnavailableError
    from campus247.application.privacy.desk import PERMISSION as PRIVACY_PERMISSION, PrivacyDesk
    from campus247.application.privacy.export import PersonalDataExport
    from campus247.ports.identity import IdentityRole
    from campus247.presentation.privacy_desk import create_privacy_desk_router
    privacy_desk = PrivacyDesk(ops_service.store, processors=lambda asker: ops_service.approvers(PRIVACY_PERMISSION, asker),
                               sole_approver=lambda actor: ops_service.sole_approver(PRIVACY_PERMISSION, actor), accounts=admin_accounts)
    privacy_requests = getattr(app.state, "privacy_request_service", None)  # none in an app without the privacy routes
    try:
        if privacy_requests is not None:
            privacy_requests.desk = privacy_desk
            for filed in privacy_requests.every_request():  # those sent before there was a desk
                privacy_desk.file(filed)
    except ServiceUnavailableError:  # an unreadable record must not keep the whole API from starting; the next start tries again
        logging.getLogger("campus247.privacy").exception("privacy requests on file could not be handed to the desk")

    async def own_conversations(actor):
        now, rows = datetime.now(UTC), []
        for held in await conversations.list_owned_conversations(actor.subject_id):
            if held.mode == "temporary" or held.retention_expires_at <= now:
                continue
            rows.append({"created_at": held.created_at.isoformat(), "messages": [
                {"from": str(getattr(m.sender_type, "value", m.sender_type)), "text": m.content_redacted, "at": m.created_at.isoformat()}
                for m in await conversations.list_messages(held.id) if m.redacted_at is None]})
        return rows

    def own_consents(actor):
        return [{"purpose": c.purpose, "decision": c.decision, "notice_version": c.notice_version, "recorded_at": c.recorded_at.isoformat()}
                for c in app.state.privacy_consent_service.list_user_consents(actor.subject_id)]

    def own_drafts(actor):
        if not actor.has_role(IdentityRole.STUDENT):  # only students prepare cases
            return []
        return [{**row["form"], "created_at": row["created_at"], "updated_at": row["updated_at"]} for row in preparation_service.list(actor)["items"]]

    own_readers = {"conversations": ("Hội thoại với trợ lý", own_conversations), "consents": ("Lựa chọn đồng ý", own_consents),
                   "drafts": ("Bản nháp hồ sơ", own_drafts)}
    if learning_service is not None:
        own_readers["learning"] = ("Hoạt động trong lớp học số", learning_service.own_records)
        from campus247.application.campus_ops.reminders import notify_unless_off
        from campus247.application.learning.inbox import PREFERENCE

        def learning_inbox(messages):
            if feature_service.enabled("notifications.inbox"):
                notify_unless_off(ops_service.store, "LEARNING", messages, pref_kind=PREFERENCE)

        learning_service.inbox = learning_inbox

    def own_advisor(actor):
        records = getattr(app.state, "academic_records", None)
        found = records.advising.for_student(actor) if records is not None and feature_service.enabled("advising.workspace") else None
        return [found] if found else []

    own_readers["advisor"] = ("Cố vấn học tập", own_advisor)
    app.include_router(create_privacy_desk_router(privacy_desk, PersonalDataExport(
        ops_service.store, readers=own_readers, not_included=("Hội thoại tạm thời và hội thoại đã quá 30 ngày: không còn mở được trong ứng dụng.",))))
    ops_branches = app.router.routes[ops_count:]
    app.router.routes[ops_count:] = []
    app.router.routes[0:0] = ops_branches
    register_ops_errors(app)
    app.state.campus_ops = ops_service

    # Official announcements (F1): audience from the local directory accounts; all routes and jobs sit behind the announcements.* flags.
    from campus247.application.announcements.service import AnnouncementService
    from campus247.infrastructure.identity.directory_recipients import LocalRecipientDirectory
    from campus247.presentation.announcements import create_announcements_router, register_announcement_errors

    from campus247.infrastructure.training.class_sections import ClassSections

    def announcement_accounts():
        locked = ops_service.account_locks()  # nobody reads with a locked account; once unlocked, it is caught up
        return [a for a in campus_adapter.people() if a["subject_id"] not in locked]

    class_sections = ClassSections(ops_service.store, lambda: {
        a["student_code"]: a["subject_id"] for a in announcement_accounts() if a.get("student_code")})
    announcement_service = AnnouncementService(ops_service.store, LocalRecipientDirectory(announcement_accounts, sections=class_sections), enabled=feature_service.enabled,
                                               sole_approver=lambda actor: ops_service.sole_approver("announcement.approve", actor),
                                               signing_key=settings.CONFIRMATION_SIGNING_KEY)
    app.include_router(create_announcements_router(announcement_service))
    register_announcement_errors(app)
    app.state.announcements = records_service.announcements = announcement_service

    # Training office and course registration (plan TIMETABLE_BUSINESS_PLAN_20261221 §5-§6; features training.office and
    # training.registration, off by default). Wired only when the API starts with training.office on: the trn_* tables
    # and the ops_schedule link columns are created then, so the store is not touched while the switch is off, and
    # switching it on later says "restart required". The feature gate closes /v1/training and /v1/registration
    # whenever a switch is off.
    training_sync = None

    def wire_training():
        nonlocal training_sync
        from campus247.infrastructure.training.wiring import (
            training_service as build_training_service,
        )
        from campus247.ports.identity import IdentityRole
        from campus247.presentation.training import (
            build_training_routers,
            register_training_errors,
        )

        def training_lecturers():
            return [{"subject_id": a["subject_id"], "display_name": a["display_name"], "department_code": a.get("department_code")}
                    for a in campus_adapter.people() if IdentityRole.LECTURER.value in a["roles"]]

        def training_students():
            return [{key: a.get(key) for key in ("student_code", "subject_id", "display_name", "class_code", "program_code", "cohort")}
                    for a in campus_adapter.people() if a.get("student_code")]

        calendar = load_business_calendar(ROOT / "config/ops/business-calendar.json")
        # Phase 7: prerequisites and prior courses are judged on the marks published here (docs/ACADEMIC_RECORDS_PLAN_20261224.md
        # section 6.7) while the mark sheets are in use, else on a transcript simulated from the finalized earlier terms.
        from campus247.infrastructure.training.recorded_grades import grades_source
        from campus247.application.training.reads import TimetableReader, changed_lessons
        # Teaching plans (KHGD PDFs) are read from the document catalog; a worktree reads the main checkout's copy, read-only.
        roots = [ROOT] + ([ROOT.parents[2]] if ROOT.parent.name == "worktrees" else [])
        service = build_training_service(
            ops_service.store, document_roots=roots, accounts=admin_accounts, lecturers=training_lecturers, students=training_students,
            sole_approver=lambda key, actor: ops_service.sole_approver(key, actor),
            is_active=lambda subject_id: not ops_service.is_locked(subject_id),
            days_off={h.day: h.name for h in calendar.holidays} if calendar else {},
            grades_for=grades_source(ops_service.store, lambda: feature_service.enabled("grades.book")))
        for router in build_training_routers(service):
            app.include_router(router)
        register_training_errors(app)
        app.state.training = records_service.training = service
        timetable = TimetableReader()  # asked by every page that shows a timetable: the tables are read again only after a change
        ops_service.changed_lessons = lambda classes, start, end: changed_lessons(ops_service.store, classes, start, end, lambda: timetable.load(ops_service.store, None))
        if learning_service is not None:
            from campus247.application.training.learning_sync import (
                TRAINING_SYNC_SUBJECT,
                LearningSync,
            )
            learning_service.schedule_sync_subjects = frozenset({TRAINING_SYNC_SUBJECT})
            training_sync = LearningSync(ops_service.store, learning_service, tenant_id=TENANT)

    feature_service.wire_at_startup("training.office", wire_training)

    # Classes, attendance, marks (docs/ACADEMIC_RECORDS_PLAN_20261224.md): reads the timetable of the training office, writes rec_* only.
    def wire_classes():
        from campus247.infrastructure.records.wiring import academic_records
        from campus247.infrastructure.records.workbook import read_table, write_table
        from campus247.presentation.classes import create_classes_router
        from campus247.presentation.grades import create_grades_router
        from campus247.application.records.programme import rule_judge
        from campus247.presentation.assignments import create_assignments_router
        from campus247.presentation.exam_lists import create_exam_lists_router
        from campus247.presentation.study_progress import create_progress_router
        records = academic_records(
            ops_service.store, people=campus_adapter.people, is_active=lambda subject_id: not ops_service.is_locked(subject_id),
            calendar=load_business_calendar(ROOT / "config/ops/business-calendar.json"), enabled=feature_service.enabled, contact=account_profiles.contact,
            # The rules are loaded further down; they are asked when somebody opens a page.
            judge=lambda *asked: rule_judge(app.state.policy_rules.vocab, app.state.policy_rules.records)(*asked),
            published_rules=lambda: app.state.policy_rules.records(),
            storage=FileAttachmentStorage(checked_path(identity_root / "assignment-files", ROOT)), scanner=ops_scanner(), close_case=ops_service.close_from_records)
        app.include_router(create_progress_router(records, write_table))
        app.include_router(create_assignments_router(records))
        app.include_router(create_exam_lists_router(records, write_table))
        app.include_router(create_classes_router(records, write_table))
        app.include_router(create_grades_router(records, write_table, read_table))
        app.state.academic_records = records
        ops_service.exam_duties, ops_service.exams_put_off = records.exam_lists.watched, records.exam_requests.put_off
        ops_service.check_case, ops_service.case_caution = records.appeals.check, records.appeals.caution

    app.state.academic_records = None
    feature_service.wire_at_startup("classes.workspace", wire_classes)

    # Answer receipts (F4.2): the owner re-checks an answer against the current release. Writing them from the chat path waits for F4.1.
    from campus247.application.answer_evidence.receipts import AnswerReceiptService
    from campus247.infrastructure.repositories.sqlite_answer_receipts import AnswerReceiptStore
    from campus247.presentation.answer_receipts import create_answer_receipts_router
    from campus247.infrastructure.knowledge.rag_v2_units import RagV2Units

    def served_index_dir() -> Path:
        # The index the chat is answering from now: the runtime swaps in newer releases while it serves, so follow it.
        loaded = getattr(getattr(app.state, "rag_v2_node", None), "loaded_path", None)
        index = Path(loaded) if loaded else Path(os.environ.get("CAMPUS247_RAG_V2_INDEX", "data/rag_v2_index"))
        return index if index.is_absolute() else ROOT / index

    rag_units = RagV2Units(served_index_dir)

    def current_unit_sha(unit_id):  # only used for receipts that carry no document version
        body = rag_units.text(unit_id)
        return None if body is None else hashlib.sha256(body.encode("utf-8")).hexdigest()

    receipt_store = AnswerReceiptStore(checked_path(identity_root / "answer-receipts.sqlite3", ROOT))
    receipt_service = AnswerReceiptService(
        receipt_store, current_unit_sha=current_unit_sha,
        current_release=lambda: rag_units.release()["release_id"], enabled=lambda: feature_service.enabled("chat.evidence_receipts"),
        version_state=rag_units.version_state)
    app.include_router(create_answer_receipts_router(receipt_service))
    app.state.answer_receipts = receipt_service

    # Executable policy rules (F2): rules cite rag_v2 units verbatim; evaluated by pure code, no model.
    from campus247.application.policy_rules.service import PolicyRulesService
    from campus247.domain.policy_rules.variables import load_vocabulary
    from campus247.infrastructure.knowledge.rag_v2_units import RagV2Units
    from campus247.infrastructure.repositories.sqlite_policy_rules import PolicyRulesStore
    from campus247.presentation.policy_rules import create_policy_rules_router, register_policy_rule_errors
    policy_rules = PolicyRulesService(
        PolicyRulesStore(checked_path(identity_root / "policy-rules.sqlite3", ROOT)), load_vocabulary(ROOT / "config/policy/variables.toml"),
        rag_units.text, rag_units.release, signing_key=settings.CONFIRMATION_SIGNING_KEY, enabled=feature_service.enabled,
        sole_approver=lambda actor: ops_service.sole_approver("policy.review", actor),
        reviewers=lambda asker: ops_service.approvers("policy.review", asker),
        notify=lambda subject, title, body, link: ops_service.tell(subject, "POLICY_RULE", title, body, link))
    documents = getattr(app.state, "auto_publication", None)  # only where the knowledge platform itself runs
    if documents is not None:
        documents.reviewers = lambda asker: ops_service.approvers("knowledge.publish", asker)
        documents.notify = lambda subject, title, body, link: ops_service.tell(subject, "KNOWLEDGE_DOCUMENT", title, body, link)
    policy_rules.seed_from_directory(ROOT / "config/policy/rules", ROOT / "config/policy/gold")
    app.include_router(create_policy_rules_router(policy_rules))
    register_policy_rule_errors(app)
    app.state.policy_rules = policy_rules

    # Procedure agent (F5): deterministic playbooks over the ticket service; the student confirms every write.
    from campus247.application.campus_ops.service import SERVICE_KINDS
    from campus247.application.procedures.service import ProcedureService
    from campus247.domain.procedures import load_procedures
    from campus247.presentation.procedures import create_procedures_router
    procedure_service = ProcedureService(
        ops_service.store, ops_service,
        load_procedures(ROOT / "config/procedures", service_kinds=set(SERVICE_KINDS), unit_text=rag_units.text),
        signing_key=settings.CONFIRMATION_SIGNING_KEY, enabled=feature_service.enabled)
    app.include_router(create_procedures_router(procedure_service))
    app.state.procedures = procedure_service

    # AI agent layer (AG2 rule check, AG3 ask + do): CAMPUS247_AGENT_RULES / CAMPUS247_AGENT_PLANNER = off|shadow|on.
    from campus247.application.agents.layer import AgentLayer
    # Timetable answers (CAMPUS247_AGENT_TIMETABLE) read the published timetable, so they exist only when the training
    # office was wired at startup.
    from campus247.application.agents.timetable import TimetableAnswers
    from campus247.application.agents.my_records import MyRecords
    from campus247.application.agents.my_study import MyStudy, OwnRecords
    training = getattr(app.state, "training", None)
    timetable_answers = TimetableAnswers(training, ops_service.list_schedule) if training is not None else None
    class_records = app.state.academic_records
    app.state.agent_layer = AgentLayer(policy_rules=policy_rules, procedures=procedure_service,
                                       gateway=gateway if not isinstance(gateway, UnavailableGateway) else None,
                                       timetable=timetable_answers,
                                       records=(OwnRecords(MyRecords(class_records, names_other=timetable_answers.names_another_student, enabled=feature_service.enabled),
                                                           MyStudy(class_records, enabled=feature_service.enabled))
                                                if class_records is not None and timetable_answers is not None else None))
    # AG5 staff case brief and AG8 read-only MCP (CAMPUS247_AGENT_STAFF_BRIEF / CAMPUS247_AGENT_MCP).
    from campus247.application.agents import tools as agent_tools
    from campus247.application.agents.staff_brief import StaffBriefAgent
    from campus247.presentation.agents import create_agents_router

    async def run_answer_turn(turn, identity):
        return await app.state.run_trusted_agent(turn, identity)

    async def mcp_tool(identity, name, arguments):
        if name == "answer_question":
            return await agent_tools.answer_question(run_answer_turn, identity, arguments["question"])
        if name == "rule_check":
            return await agent_tools.rule_check(app.state.agent_layer, arguments["question"])
        return agent_tools.procedure_catalog(procedure_service)
    app.include_router(create_agents_router(
        staff_brief=StaffBriefAgent(ops_service, run_answer_turn, gateway=app.state.agent_layer.gateway,
                                    mode=lambda: agent_mode("staff_brief")),
        mcp_tool_runner=mcp_tool, admission=getattr(app.state, "chat_admission", None),
        chat_enabled=lambda actor: feature_service.enabled("chat.assistant", actor), turn_limit=app.state.ai_turn_limit))
    # AG1 reports written by the worker; retrieval and conflicts are checked here, against the serving index.
    from campus247.application.agents.knowledge_ops import retrieval_checker, served_documents
    from campus247.infrastructure.knowledge.agent_review_store import AgentReviewStore
    app.state.agent_review_store = AgentReviewStore(checked_path(STATE / "agent-reviews", ROOT))
    if getattr(app.state, "rag_v2_node", None) is not None:
        app.state.agent_retrieval_check = retrieval_checker(app.state.rag_v2_node)
        app.state.agent_served_documents = lambda: served_documents(app.state.rag_v2_node)

    # Image input (F8.1): one PNG -> text through a local Tesseract executable (CAMPUS247_INPUT_OCR_TESSERACT); 503 while it is not installed.
    # CAMPUS247_INPUT_OCR_WSL_RUNTIME (workspace-relative bundle) runs the pinned Linux Tesseract of the learning OCR in WSL + bubblewrap.
    from campus247.application.input_media.image_ocr import ImageOcrService, configured_engine
    from campus247.presentation.input_media import create_input_media_router
    # Voice input (F8.5): the local recognizer of scripts/serve_asr.py on loopback 18083 (503 while it is not running).
    from campus247.application.input_media.voice import VoiceService
    app.include_router(create_input_media_router(
        ImageOcrService(configured_engine(ROOT), temp_root=checked_path(STATE / "input-image-tmp", ROOT)),
        VoiceService(os.environ.get("CAMPUS247_ASR_URL", "http://127.0.0.1:18083"), STATE / "asr-sidecar.token"),
        usage=app.state.daily_usage))

    # Policy change impact (F3): per-release unit snapshots, diff, dependants, fact conflicts. Admin-only, counts and unit paths only.
    from campus247.application.policy_impact.service import ImpactService, SnapshotStore
    from campus247.presentation.policy_impact import create_policy_impact_router

    def index_facts():
        facts_file = rag_units.index_dir / "facts.jsonl"
        return [json.loads(line) for line in facts_file.read_text(encoding="utf-8").splitlines()] if facts_file.is_file() else []

    impact_service = ImpactService(
        SnapshotStore(checked_path(STATE / "release-units", ROOT)), rag_units.rows, lambda: rag_units.release()["release_id"],
        report_dir=checked_path(STATE / "release-impact", ROOT), rules_citing=policy_rules.rules_citing,
        eval_dir=ROOT / "evals" / "datasets", facts=index_facts)
    app.include_router(create_policy_impact_router(impact_service, announcement_service))
    app.state.policy_impact = impact_service

    # Proactive assistant (F6): signals of one person -> "things to do today" and inbox nudges. No model calls.
    from campus247.application.proactive.engine import ProactiveEngine
    from campus247.application.proactive.providers import (AnnouncementProvider, ExamProvider, ExitTicketProvider, PracticeDueProvider,
        ProcedureDraftProvider, TicketProvider, learning_snapshot)
    from campus247.presentation.nudges import create_nudges_router

    # Who is reminded: every student account of the directory files, without the locked ones.
    from campus247.application.campus_ops.student_accounts import active_students, cohort_resolver, student_resolver

    def reminded_students():
        accounts = list(directory_adapter.directory()["accounts"]) if directory_adapter.path.is_file() else []
        if campus_adapter.student.path.is_file():
            from campus247.infrastructure.repositories.campus_ops_seed import LOCAL_STUDENT_CLASS
            accounts.append({"class_code": LOCAL_STUDENT_CLASS, **campus_adapter.student.directory(), "role": "STUDENT"})
        return active_students(accounts, ops_service.account_locks())

    def student_subjects():
        return student_resolver(reminded_students())

    def nudge_subjects():
        return [a["subject_id"] for a in reminded_students()]

    nudge_providers = [ExamProvider(ops_service.store, student_subjects, put_off=ops_service.put_off_exams), AnnouncementProvider(ops_service.store), TicketProvider(ops_service.store),
                       ProcedureDraftProvider(ops_service.store, lambda pid: getattr(procedure_service.procedures.get(pid), "title", None))]
    # Exit tickets and practice reviews are read, read-only, from whichever learning store runs (SQLite or PostgreSQL).
    snapshot = learning_snapshot(getattr(learning_service, "repository", None), asyncio.get_running_loop())
    if snapshot is not None:
        nudge_providers += [ExitTicketProvider(snapshot), PracticeDueProvider(snapshot)]
    # AG6: important rule changes of a new release as nudges (CAMPUS247_AGENT_POLICY_EXPLAINER=on); code-written lines.
    from campus247.application.agents.modes import mode as agent_mode
    from campus247.application.agents.policy_explainer import PolicyChangeProvider, SummaryStore
    policy_change_summaries = SummaryStore(checked_path(STATE / "policy-change-summaries.json", ROOT))
    policy_change_provider = PolicyChangeProvider(impact_service, summaries=policy_change_summaries.get,
                                                  cohorts=lambda: cohort_resolver(reminded_students()),
                                                  mode=lambda: agent_mode("policy_explainer"))
    nudge_providers.append(policy_change_provider)
    proactive_engine = ProactiveEngine(ops_service.store, nudge_providers, enabled=feature_service.enabled, subjects=nudge_subjects)
    app.include_router(create_nudges_router(proactive_engine))
    app.state.proactive = proactive_engine
    from campus247.presentation.learning import create_learning_router
    app.include_router(create_learning_router(learning_service))
    app.state.learning_service = learning_service

    # Operations page: numbers from every API worker (snapshot files), probes of the services around the API.
    from campus247.observability.ops_status import OpsConfig
    from campus247.infrastructure.llm.remote_gateway import read_token
    from campus247.presentation.admin_ops import create_admin_ops_router
    gateway_url = os.environ.get("CAMPUS247_GATEWAY_URL")
    gateway_token_file = os.environ.get("CAMPUS247_GATEWAY_TOKEN_FILE")
    backup_dir = os.environ.get("CAMPUS247_BACKUP_DIR")
    ops_config = OpsConfig(
        metrics_dir=STATE / "ops-metrics", data_dir=ROOT, backup_dir=Path(backup_dir) if backup_dir else None,
        quality_dir=ROOT / "evals/results/nightly",
        model_urls={"embedding": "http://127.0.0.1:18081/info", "reranker": "http://127.0.0.1:18082/info"},
        gateway_url=gateway_url,
        gateway_token=read_token(gateway_token_file) if gateway_url and gateway_token_file else None,
        features=lambda: feature_service.summary(), sign_in=sign_in_log.summary,
        background=lambda: {"leader": bool(getattr(getattr(app.state, "background_leader", None), "is_leader", False)),
                            "learning_worker": getattr(app.state, "learning_worker_status", "disabled")})
    app.include_router(create_admin_ops_router(ops_config))

    # Freshness of the sources in the current release, for knowledge managers (reads the release pointer, writes only its own file).
    from campus247.application.knowledge.freshness_service import FreshnessService, SourceReviewStore
    from campus247.presentation.knowledge_freshness import create_freshness_router
    freshness_service = FreshnessService(pool, SourceReviewStore(STATE / "source-reviews.sqlite3"), tenant=TENANT)
    app.include_router(create_freshness_router(freshness_service))

    # Which sources are behind answers people mark "not helpful": counts per source only, no question and no person.
    from campus247.application.knowledge.answer_quality import AnswerQualityStore, attach_gap_recording, attach_quality_recording, attach_verification_recording
    from campus247.presentation.knowledge_quality import create_quality_router
    quality_store = AnswerQualityStore(STATE / "answer-quality.sqlite3")
    feedback = getattr(app.state, "feedback_service", None)  # absent in the rehearsal/learning-only apps: nothing to record then
    if feedback is not None:
        attach_quality_recording(feedback, quality_store)
    attach_verification_recording(quality_store)  # counts of kept and dropped statements per day (F4.4); no text, no person
    attach_gap_recording(quality_store)  # refusals counted under the sources they pointed at; no question, answer or person
    app.include_router(create_quality_router(quality_store, freshness_service))
    # P2 (owner approved the consent text 2026-11-21): a student's own report of missing information, redacted, kept 90 days.
    from campus247.application.knowledge.gap_reports import GapReportStore
    from campus247.presentation.knowledge_quality import create_gap_report_router
    gap_reports = GapReportStore(STATE / "gap-reports.sqlite3", sender_key=settings.CONFIRMATION_SIGNING_KEY.encode())
    app.include_router(create_gap_report_router(gap_reports, release_time=freshness_service.release_served_at))

    # Sign in with the university account: only when the owner supplied a provider configuration (CAMPUS247_OIDC_CONFIG).
    if os.environ.get("CAMPUS247_OIDC_CONFIG"):
        import httpx as oidc_httpx
        from campus247.infrastructure.identity.oidc import OidcClient, OidcConfig
        from campus247.infrastructure.identity.oidc_accounts import OidcAccountStore, validate_config as validate_oidc_config
        from campus247.infrastructure.identity.oidc_session import OidcSessionAdapter, load_or_create_key
        from campus247.presentation.oidc import create_oidc_router
        oidc_config = OidcConfig.from_dict(json.loads(Path(os.environ["CAMPUS247_OIDC_CONFIG"]).read_text(encoding="utf-8")),
                                           secret_reader=lambda name: Path(name).read_text(encoding="utf-8").strip())
        validate_oidc_config(oidc_config)  # refuses a configuration that would let the provider grant an administrator role
        oidc_sessions = OidcSessionAdapter(load_or_create_key(STATE / "oidc-session.key"), TENANT)
        campus_adapter.oidc = oidc_sessions
        app.include_router(create_oidc_router(oidc_config, OidcClient(oidc_config, oidc_httpx.AsyncClient(trust_env=False)),
                                              OidcAccountStore(STATE / "oidc.sqlite3"), oidc_sessions))

    @app.get("/health/entry", include_in_schema=False)
    async def entry_health():
        scanner_state = None
        probe = getattr(getattr(learning_service, "scanner", None), "health", None)
        if probe is not None:
            try:
                scanner_state = await asyncio.wait_for(probe(), timeout=2.0)
            except Exception:
                scanner_state = {"up": False}
        return {"entry_url": f"http://127.0.0.1:{api_port}", "api_same_origin": True,
            "authentication": "password_local", "knowledge": "current_release",
            "student_services": "owned_local_preparations", "university_connected": False,
            "synthetic_rehearsal": bool(learning_rehearsal),
            "shared_history": True, "shared_actor_storage": True,
            "learning": {"configured": learning_service is not None,
                "worker": getattr(app.state, "learning_worker_status", "starting" if learning_service else "disabled"),
                "last_success_at": getattr(app.state, "learning_worker_last_success", None),
                "scanner": scanner_state}}

    @asynccontextmanager
    async def owned_lifespan(application):
        leader_task = None
        async def learning_worker():
            import logging
            while True:
                try:
                    await learning_service.tick()
                    application.state.learning_worker_status = "ready"
                    application.state.learning_worker_last_success = datetime.now(UTC).isoformat()
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    application.state.learning_worker_status = "unavailable"
                    logging.getLogger("campus247.learning").warning("Learning worker unavailable", extra={"error_type": type(error).__name__})
                await asyncio.sleep(5)
        try:
            async with original_lifespan(application):
                # Only explicitly configured schedules with a still-valid signed
                # session can run. No token minting or authority on startup.
                # With several API processes exactly one (the holder of a Postgres advisory lock) runs the
                # background jobs; the others stand by and take over if the leader's session is lost.
                from campus247.infrastructure.leader import BackgroundLeader
                leader = application.state.background_leader = BackgroundLeader(lambda: pool)

                from campus247.application.campus_ops.reminder_job import run_reminders, run_room_request_expiry

                from campus247.application.features.jobs import run_gated

                def gated(job, make):
                    # The job runs only while its feature is on; switching it off stops it, switching it on starts it again.
                    return asyncio.create_task(run_gated(lambda: feature_service.job_enabled(job), make, name=job))

                async def start_jobs():
                    jobs = [gated("knowledge_schedules", platform.schedules.serve)]
                    from campus247.application.privacy.retention_job import run_retention
                    jobs.append(gated("retention", lambda: run_retention({
                        "gap_reports": lambda now: gap_reports.purge(now=now),
                        "answer_receipts": lambda now: receipt_store.purge_expired(now.isoformat(timespec="seconds"))})))
                    await asyncio.to_thread(ops_service.count_missed_pauses)
                    jobs.append(gated("exam_reminders", lambda: run_reminders(ops_service.store, student_subjects, put_off=ops_service.put_off_exams)))
                    jobs.append(gated("room_request_expiry", lambda: run_room_request_expiry(ops_service)))
                    if push_dispatcher is not None:
                        from campus247.application.campus_ops.push import run_push_dispatch
                        jobs.append(gated("push_dispatch", lambda: run_push_dispatch(push_dispatcher)))
                    from campus247.application.announcements.jobs import announcement_jobs
                    for job_name, job_factory in announcement_jobs(announcement_service):
                        jobs.append(gated(job_name, job_factory))
                    from campus247.application.policy_rules.jobs import run_rule_staleness
                    jobs.append(gated("policy_rule_staleness", lambda: run_rule_staleness(policy_rules)))
                    from campus247.application.policy_impact.jobs import run_impact_snapshot
                    jobs.append(gated("impact_snapshot", lambda: run_impact_snapshot(impact_service)))
                    # AG6: checked model sentences for important rule changes (only while the agent is on).
                    from campus247.application.agents.policy_explainer import run_change_summaries
                    jobs.append(gated("impact_snapshot", lambda: run_change_summaries(
                        policy_change_provider, application.state.agent_layer.gateway, policy_change_summaries,
                        mode=lambda: agent_mode("policy_explainer"))))
                    from campus247.application.policy_impact.jobs import run_answer_source_notices

                    def answer_notice(owner, title, body, link):
                        with ops_service.store.tx() as c:
                            ops_service.store.notify(c, owner, "ANSWER_SOURCE_CHANGED", title, body, link)
                    jobs.append(gated("answer_source_notices", lambda: run_answer_source_notices(receipt_service, answer_notice)))
                    from campus247.application.procedures.jobs import run_procedure_expiry
                    jobs.append(gated("procedure_expiry", lambda: run_procedure_expiry(procedure_service)))
                    from campus247.application.announcements.jobs import proactive_jobs
                    for job_name, job_factory in proactive_jobs(proactive_engine):
                        jobs.append(gated(job_name, job_factory))
                    if learning_service is not None:
                        from campus247.application.campus_ops.reminder_job import run_exit_ticket_reminders
                        jobs.append(gated("exit_ticket_reminders", lambda: run_exit_ticket_reminders(learning_service, ops_service.store)))
                    from campus247.application.knowledge.freshness_reminders import run_freshness_reminders
                    jobs.append(gated("freshness_reminders", lambda: run_freshness_reminders(
                        freshness_service, ops_service.store, lambda: [owner_adapter.directory()["owner_id"]])))
                    from campus247.application.knowledge.release_check import ReleaseWatch, run_release_watch
                    from campus247.observability.ops_metrics import OPS as release_check_ops

                    async def start_release_check():
                        # The same script the nightly timer runs, tagged as release-triggered; it skips itself when the models are down.
                        check = await asyncio.create_subprocess_exec(sys.executable, "-B", str(ROOT / "evals/runners/nightly_retrieval.py"), "run", "--trigger", "release",
                            cwd=str(ROOT), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                        asyncio.create_task(check.wait())

                    jobs.append(gated("release_check", lambda: run_release_watch(ReleaseWatch(
                        lambda: (runtime.current or {}).get("release_id"), start_release_check,
                        lambda: release_check_ops.gauges.get("in_flight", 0) > 3))))

                    from campus247.observability.alert_job import run_alerts
                    from campus247.observability.alert_notifiers import build_notifier
                    from campus247.observability.alerts import AlertManager
                    from campus247.observability.ops_status import ProbeCache, build_status
                    import httpx
                    alert_client, alert_cache = httpx.AsyncClient(trust_env=False), ProbeCache()
                    alert_manager = AlertManager(STATE / "ops-alerts", build_notifier(os.environ))
                    jobs.append(gated("alerts", lambda: run_alerts(
                        alert_manager, lambda: build_status(ops_config, client=alert_client, cache=alert_cache))))
                    if getattr(application.state, "academic_records", None) is not None:
                        from campus247.application.records.reminders import run_records_reminders
                        jobs.append(gated("records_reminders", lambda: run_records_reminders(application.state.academic_records)))
                    if getattr(application.state, "training", None) is not None:
                        # Outbox of the training office: jobs a stopped process left, then the learning sync (plan §5).
                        from campus247.application.training.outbox import run_outbox
                        jobs.append(gated("training_outbox", lambda: run_outbox(
                            ops_service.store, training_sync.run if training_sync is not None else None)))
                        from campus247.application.training.round_reminders import run_round_reminders
                        jobs.append(gated("training_round_reminders", lambda: run_round_reminders(application.state.training)))
                    if learning_service is not None:
                        jobs.append(gated("learning_worker", learning_worker))
                        if learning_service.accessible_text_pipeline is not None:
                            jobs.append(gated("accessible_text", learning_service.serve_accessible_text))
                    return jobs

                def standby():
                    if learning_service is not None:
                        application.state.learning_worker_status = "standby"

                leader_task = asyncio.create_task(leader.run(start_jobs, standby))
                from campus247.infrastructure.loop_watchdog import LoopWatchdog
                watchdog = LoopWatchdog(asyncio.get_running_loop()).start()
                from campus247.observability.ops_metrics import OPS, run_writer
                from campus247.rag_v2.observability.vector_stats import VECTOR_STATS
                ops_writer = asyncio.create_task(run_writer(OPS, ops_config.metrics_dir, retrieval=VECTOR_STATS.snapshot))
                try:
                    yield
                finally:
                    watchdog.stop()
                    ops_writer.cancel()
        finally:
            if leader_task is not None:
                leader_task.cancel()  # its own cleanup cancels the jobs and releases the lock
                try:
                    await leader_task
                except asyncio.CancelledError:
                    pass
            await pool.close()
            if hasattr(gateway, "close"):
                gateway.close()
    app.router.lifespan_context = owned_lifespan

    class LoginBody(BaseModel):
        username: str
        password: str
        code: str = ""
    # The app builds endpoint annotations at registration time under postponed annotations.
    globals().update(Request=Request, LoginBody=LoginBody)
    # Password hashing is slow on purpose (50-160 ms); on the event loop each sign-in froze every other request of this
    # process. One thread: the adapters' attempt counters are not thread safe, and a flood of guesses gets one core at most.
    from concurrent.futures import ThreadPoolExecutor
    from campus247.presentation.fair_queue import FairQueue, QueueFull
    from campus247.application.identity.sign_in import PasswordSignIn
    from campus247.ports.identity import AccountLocked, LoginRateLimited, SecondStepRequired, SecondStepWrong, TemporaryPasswordExpired
    EXPIRED_PASSWORD = "Mật khẩu tạm đã hết hạn. Liên hệ quản trị hệ thống để được cấp mật khẩu mới."  # noqa: S105 -- a message
    sign_in = FairQueue(ThreadPoolExecutor(max_workers=1, thread_name_prefix="campus-sign-in"))
    password_sign_in = PasswordSignIn(campus_adapter, ops_service.is_locked, sign_in_log, account_service, second_step)

    def too_many_sign_ins():
        return HTTPException(503, "Đang có quá nhiều người đăng nhập cùng lúc. Bạn thử lại sau ít giây.", headers={"Retry-After": "5"})

    def too_many_guesses():
        return HTTPException(429, "Tài khoản này vừa bị nhập sai nhiều lần. Chờ một phút rồi thử lại; nếu vẫn chưa được, bạn thử từ mạng vẫn thường dùng hoặc liên hệ quản trị hệ thống.",
                             headers={"Retry-After": "60"})

    def signed_in(token, actor, request):
        response = JSONResponse({"user_id": actor.subject_id, "roles": [r.value for r in actor.roles],
            "is_synthetic_identity": actor.is_synthetic, "identity_provider":"local", "university_identity_verified":False,
            "must_change_password": account_overlay.must_change(actor.subject_id), "must_set_up_second_step": second_step.must_set_up(actor)}, headers={"Cache-Control":"no-store"})
        return with_session(response, token, request)

    def with_session(response, token, request):
        # Secure whenever the request arrived over HTTPS (directly, or through the reverse proxy that sets X-Forwarded-Proto).
        response.set_cookie("auth_token", token, httponly=True, samesite="strict", max_age=3600, secure=request.url.scheme == "https")
        return response

    async def change_password(request, actor, current, new):
        """Check the current password, write the new one, and sign in again: both hash, so both wait in the sign-in queue."""
        address, agent = request.client.host if request.client else "", request.headers.get("user-agent", "")

        def change_and_enter():
            account_service.change_password(actor, current, new, address)
            return password_sign_in(account_service.sign_in_name(actor), new, address, agent, entered=True)
        try:
            return signed_in(*await sign_in.run(address, change_and_enter), request)
        except QueueFull:
            raise too_many_sign_ins() from None
        except LoginRateLimited:
            raise too_many_guesses() from None
        except TemporaryPasswordExpired:
            raise HTTPException(403, EXPIRED_PASSWORD) from None
        except ValueError:
            raise OpsError(422, "WRONG_PASSWORD", "Mật khẩu hiện tại không đúng.") from None

    from campus247.infrastructure.records.workbook import read_table as read_accounts_table, write_table as write_accounts_table
    from campus247.presentation.account import create_account_router
    from campus247.ports.campus_ops import OpsError
    app.include_router(create_account_router(account_service, account_profiles, second_step, change_password, write_accounts_table, read_accounts_table))

    @app.post("/v1/knowledge/platform/session")
    async def local_session(body: LoginBody, request: Request):
        remote = request.client is not None and request.client.host not in {"127.0.0.1", "::1", "testclient"}
        # A remote client may sign in only when the owner turned it on, and never over plain HTTP.
        if remote and not (settings.remote_password_login and request.url.scheme == "https"):
            raise HTTPException(403)
        if request.headers.get("origin", str(request.base_url).rstrip("/")).rstrip("/") != str(request.base_url).rstrip("/"):
            raise HTTPException(403)
        if len(body.username)>100 or len(body.password)>200 or len(body.code)>40:
            raise HTTPException(401)
        try:
            address = request.client.host if request.client else ""
            token, actor = await sign_in.run(address, password_sign_in, body.username, body.password, address, request.headers.get("user-agent", ""), body.code)
        except SecondStepRequired:
            raise OpsError(401, "SECOND_STEP_REQUIRED", "Nhập mã trong ứng dụng xác thực trên điện thoại của bạn.") from None
        except SecondStepWrong as told:
            raise OpsError(401, "SECOND_STEP_WRONG", str(told)) from None
        except QueueFull:
            raise too_many_sign_ins() from None
        except AccountLocked:
            raise HTTPException(403, "Tài khoản đã bị khóa. Liên hệ quản trị hệ thống nếu bạn cho rằng đây là nhầm lẫn.") from None
        except LoginRateLimited:
            raise too_many_guesses() from None
        except TemporaryPasswordExpired:
            raise HTTPException(403, EXPIRED_PASSWORD) from None
        except ValueError:
            raise HTTPException(401, "Tài khoản hoặc mật khẩu không hợp lệ.") from None
        return signed_in(token, actor, request)

    from campus247.application.assistance.state_storage import StateScope
    from campus247.presentation.identity import get_current_identity

    @app.post("/v1/auth/renew")
    def renew_session(request: Request):
        """The page asks for this while somebody works on it, so an hour does not cut them off (domain/accounts/session_life.py)."""
        actor, token = get_current_identity(request), request.cookies.get("auth_token", "")
        try:
            renewed = campus_adapter.renew(token) if token else None
            until = campus_adapter.resolve_token(renewed).expires_at if renewed else actor.expires_at
            if renewed:
                account_service.extended(actor, until)
        except ValueError:  # closed in another tab at the same moment
            raise HTTPException(401) from None
        left = max(0, int((until - datetime.now(UTC)).total_seconds()))
        response = JSONResponse({"renewed": bool(renewed), "seconds_left": left}, headers={"Cache-Control": "no-store"})
        return with_session(response, renewed, request) if renewed else response

    from campus247.application.assistance.durable_services import ConfirmedPreview
    from campus247.application.assistance.state_storage import StorageConflict, StorageCorrupt, StorageUnavailable
    from campus247.application.conversation.catalog import ConversationCatalogService
    from campus247.application.document_request.certificates import CertificateError
    from campus247.domain.action.confirmation import ConfirmationTokenService
    from campus247.domain.action.preview import ActionPreviewValue
    from campus247.application.assistance.unified_contracts import UUID
    from campus247.presentation.assistant_state import ConfirmBody, MetadataBody
    # Endpoint annotations are resolved from module globals under postponed annotations (as for LoginBody above).
    globals().update(UUID=UUID, MetadataBody=MetadataBody, ConfirmBody=ConfirmBody)

    def local_student(actor):
        if (actor.tenant_id != TENANT or not actor.is_active or not actor.session_id
            or actor.expires_at <= datetime.now(UTC) or actor.is_synthetic
            or set(actor.roles) != {IdentityRole.STUDENT}):
            raise HTTPException(403, "Cần phiên sinh viên local đang hoạt động đúng phạm vi.")

    class LocalStudentCatalog(ConversationCatalogService):
        """The shared catalog's scope accepts synthetic actors only. Local student sessions get the same contract here:
        their own history, renamed, pinned or archived through a signed preview and an explicit confirmation."""
        def scope(self, actor):
            local_student(actor)
            return StateScope(TENANT, actor.subject_id)

    history_tokens = ConfirmationTokenService(settings.CONFIRMATION_SIGNING_KEY)

    def history_catalog():
        return LocalStudentCatalog(app.state.actor_state_store, tenant=TENANT, authorize=local_student,
                                   tokens=history_tokens, conversations=conversations)

    def catalog_call(value):
        if isinstance(value, ConfirmedPreview):
            value = {"normalized_payload": value.preview.normalized_payload, "confirmation_token": value.confirmation_token,
                     "expires_at": value.preview.expires_at.isoformat(), "effect": "actor_state_only"}
        return JSONResponse(value, headers={"Cache-Control": "no-store"})

    async def guarded(work):
        try:
            return catalog_call(await work)
        except CertificateError as exc:
            raise HTTPException(exc.status, exc.detail) from None
        except StorageConflict:
            raise HTTPException(409, "Hội thoại đã được đổi ở nơi khác. Tải lại danh sách rồi thử lại.") from None
        except (StorageUnavailable, StorageCorrupt):
            raise HTTPException(503, "Chưa lưu được thay đổi; lịch sử hiện có vẫn được giữ.") from None

    history_count = len(app.router.routes)

    @app.get("/v1/assistant/conversations")
    async def conversation_list(request: Request, limit: int = Query(20, ge=1, le=100),
                                cursor: str | None = Query(None, max_length=200),
                                title: str = Query("", max_length=120), archived: bool = False):
        return await guarded(history_catalog().page(get_current_identity(request), title=title, archived=archived,
                                                cursor=cursor, limit=limit))

    @app.get("/v1/assistant/conversations/{conversation_id}")
    async def conversation_read(conversation_id: UUID, request: Request):
        return await guarded(history_catalog().read(get_current_identity(request), conversation_id))

    @app.post("/v1/assistant/conversations/{conversation_id}:preview")
    async def conversation_preview(conversation_id: UUID, body: MetadataBody, request: Request):
        async def work():
            return await history_catalog().prepare(get_current_identity(request), conversation_id,
                body.model_dump(exclude={"expected_version", "client_id"}), body.expected_version, body.client_id)
        return await guarded(work())

    @app.post("/v1/assistant/conversations:confirm")
    async def conversation_confirm(body: ConfirmBody, request: Request):
        actor = get_current_identity(request)
        catalog = history_catalog()
        scope = catalog.scope(actor)
        try:
            payload = json.loads(body.normalized_payload)
            if not isinstance(payload, dict) or payload["namespace"] != "conversation_metadata":
                raise ValueError("namespace mismatch")
            # Only the payload and its hash are rebuilt here; the signed token checks every binding and its own expiry.
            now = datetime.now(UTC)
            preview = ActionPreviewValue(id=payload["client_id"], actor_user_id=scope.owner, session_id=actor.session_id,
                conversation_id=scope.tenant, action_type="assistant.state.conversation_metadata", tool_version="state-service.v1",
                policy_version="internal-state-only.v1", normalized_payload=body.normalized_payload,
                payload_hash="sha256:" + hashlib.sha256(body.normalized_payload.encode()).hexdigest(),
                policy_decision="allow", confirmation_secret_hash="unused", created_at=now, expires_at=now + timedelta(seconds=1))
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, "Preview không hợp lệ.") from None
        async def work():
            await catalog.owned(actor, payload["key"])
            receipt = catalog.confirm(actor, ConfirmedPreview(preview, body.confirmation_token), confirmed=body.confirmed)
            return {"receipt": receipt.model_dump(mode="json"), "saved": True}
        return await guarded(work())

    # Ahead of the shared catalog's routes for the same paths, which refuse non-synthetic sessions.
    history_branches = app.router.routes[history_count:]
    app.router.routes[history_count:] = []
    app.router.routes[0:0] = history_branches

    from campus247.presentation.errors import refusal

    def refused(request, status, code, detail):
        response = refusal(request, status, code, detail)
        apply_security_headers(response.headers)
        return response

    @app.middleware("http")
    async def operational_boundary(request, call_next):
        path = request.url.path
        import re as _re
        if _re.fullmatch(r"/v1/tickets/preview|/v1/tickets/[^/]+/confirm|/v1/handovers(/.*)?|/v1/staff/handovers", path):
            return refused(request, 404, "RESOURCE_NOT_FOUND", "Chức năng này chưa kết nối dữ liệu vận hành.")
        if path.startswith("/v1/") and not api_path_allowed(path):
            return refused(request, 404, "RESOURCE_NOT_FOUND", "Chức năng này chưa kết nối dữ liệu vận hành.")
        if path in {"/v1/auth/demo-session", "/v1/knowledge/platform/local-session"}:
            return refused(request, 404, "RESOURCE_NOT_FOUND", "Đăng nhập thử không được dùng trong phiên vận hành.")
        if foreign_origin_write(request.method, path, request.headers.get("origin"), str(request.base_url)):
            return refused(request, 403, "ORIGIN_REJECTED", "Yêu cầu ghi phải được gửi từ chính trang Campus 24/7.")
        response = await call_next(request)
        if path.startswith("/v1/student-preparations"):
            response.headers["Cache-Control"] = "no-store"
        apply_security_headers(response.headers)
        return response

    if frontend_port is not None:
        from knowledge_frontend_proxy import proxy_frontend
        @app.api_route("/{page_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def frontend(page_path: str, request: Request):
            if request.method == "HEAD" and page_path.startswith(("v1/", "health/")):
                raise HTTPException(405, headers={"Allow": "GET"})  # pages answer HEAD (link previews, monitors); the API does not
            if page_path == "knowledge":
                from starlette.responses import RedirectResponse
                return RedirectResponse("/knowledge/sources")
            if old_link := ANNOUNCEMENT_PATH.fullmatch(page_path):
                from starlette.responses import RedirectResponse
                return RedirectResponse(f"/announcements?id={old_link[1]}")  # links stored in notices sent before 2026-12-22
            if not is_served_path(page_path):
                return not_found_response(request)
            page_owner = feature_for_page(page_path)
            if page_owner is not None and not feature_service.enabled(page_owner):
                return not_found_response(request)  # the feature behind this page is switched off
            return await proxy_frontend(page_path, request, frontend_port)
    return app


def _log_config():
    from campus247.observability.logs import log_config
    return log_config()


async def serve(port, generation=False, frontend_port=None, *, rehearsal=None, learning_rehearsal=None):
    import uvicorn
    app = await make_app(generation=generation, frontend_port=frontend_port, rehearsal=rehearsal,
        learning_rehearsal=learning_rehearsal, api_port=port)
    await uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_config=_log_config())).serve()


class DeferredApp:
    """ASGI app that builds the real application inside the worker's own event loop at lifespan startup.

    make_app is a coroutine (it opens the database pool), but uvicorn starts several workers from an import string and a
    synchronous factory. The first ASGI scope of a worker is its lifespan, so the real app is built there and then
    handles every scope, including that lifespan, exactly as when served by a single process.
    """

    def __init__(self, build):
        self._build, self._app = build, None

    async def __call__(self, scope, receive, send):
        if self._app is None:
            if scope["type"] != "lifespan":
                raise RuntimeError("application not started")
            try:
                self._app = await self._build()
            except BaseException:
                # Without this the cause stays hidden (uvicorn reports only "lifespan unsupported" in its default mode).
                import logging
                logging.getLogger("campus247.worker").exception("application failed to start")
                raise
        await self._app(scope, receive, send)


def _serialize_accepts_between_workers():
    """Windows only. Worker processes share one listening socket whose operating-system mode is blocking, and asyncio keeps
    calling accept() until it is told "would block". The worker that lost the race for a connection (or asked for a second
    one) therefore sat inside accept() with its whole event loop parked until the next client connected: measured stalls of
    5 to 8 s, enough for a turn on that worker to run into its 30 s budget. Here the workers take turns (an exclusive lock
    file), accept only when the socket is readable and only one connection per call, so accept() can never wait."""
    if os.name != "nt":
        return
    import asyncio.selector_events as selector_events
    import msvcrt
    import select
    original = selector_events.BaseSelectorEventLoop._accept_connection
    if getattr(original, "_campus247_serialized", False):
        return
    descriptor = os.open(str(STATE / "api-accept.lock"), os.O_RDWR | os.O_CREAT)

    class OneConnection:
        """The listening socket, but a second accept() in the same call reports "would block"."""
        def __init__(self, sock):
            self._sock, self._used = sock, False

        def __getattr__(self, name):
            return getattr(self._sock, name)

        def accept(self):
            if self._used:
                raise BlockingIOError
            self._used = True
            return self._sock.accept()

    def accept_connection(self, protocol_factory, sock, *args, **kwargs):
        try:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except OSError:
            return None          # another worker is accepting right now; the loop asks again at its next turn
        try:
            if select.select([sock], [], [], 0)[0]:
                return original(self, protocol_factory, OneConnection(sock), *args, **kwargs)
        finally:
            try:
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        return None
    accept_connection._campus247_serialized = True
    selector_events.BaseSelectorEventLoop._accept_connection = accept_connection


def worker_app():
    """Import-string factory for `uvicorn ... --workers N`; settings arrive as JSON in the environment."""
    _serialize_accepts_between_workers()
    config = json.loads(os.environ["CAMPUS247_SERVE_CONFIG"])
    return DeferredApp(lambda: make_app(**config))


def serve_workers(port, workers, generation=False, frontend_port=None):
    """Several API processes on one port. Not for rehearsals (they run a single process)."""
    import uvicorn
    os.environ["CAMPUS247_SERVE_CONFIG"] = json.dumps({"generation": generation, "frontend_port": frontend_port, "api_port": port})
    # lifespan="on": a worker whose application cannot start exits (the supervisor restarts it) instead of serving errors.
    # Health check: the default kills a worker that is silent for 5 s, with every conversation in it, and the others then carry
    # its load and go the same way (six workers in 90 s, two-hour run of 2026-12-23). 30 s is a worker that really hangs.
    uvicorn.run("knowledge_platform:worker_app", factory=True, host="127.0.0.1", port=port, workers=workers,
                access_log=False, log_config=_log_config(), lifespan="on", timeout_worker_healthcheck=30)


async def until_stopped(work):
    """Run a coroutine; `systemctl stop` (SIGTERM) cancels it, so that it can say it stopped, instead of ending the process at once."""
    task = asyncio.ensure_future(work)
    if os.name != "nt":
        import signal
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    with contextlib.suppress(asyncio.CancelledError):
        return await task


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inventory", "bootstrap-local", "migrate", "worker", "worker-once", "serve"])
    parser.add_argument("--port", type=int, default=8015)
    parser.add_argument("--workers", type=int, default=1, help="API processes sharing the port (serve only)")
    parser.add_argument("--frontend-port", type=int)
    parser.add_argument("--generation", action="store_true", help="Use the existing paid gateway only if its retained guards accept")
    parser.add_argument("--rehearsal", help="Exact successful new local test DB manifest; serving DB remains unchanged")
    parser.add_argument("--learning-rehearsal", help="Exact isolated Campus learning bundle; never uses the retained database or provider")
    parser.add_argument("--worker-heartbeat", help="Exact new worker pulse log within a retained runtime resume directory")
    parser.add_argument("--revision", choices=(*MIGRATION_TARGETS, "latest"), default="0018",
                        help=f"Explicit additive local migrate target; default is unchanged, latest is the reviewed {SCHEMA_HEAD}")
    args = parser.parse_args()
    if args.learning_rehearsal and args.command != "serve":
        parser.error("--learning-rehearsal is only valid with serve")
    if args.command == "inventory":
        inventory()
    elif args.command == "bootstrap-local":
        asyncio.run(bootstrap_local())
    elif args.command == "migrate":
        migrate(SCHEMA_HEAD if args.revision == "latest" else args.revision)
    elif args.command in {"worker", "worker-once"}:
        asyncio.run(until_stopped(work(args.command == "worker-once", rehearsal=args.rehearsal, heartbeat_file=args.worker_heartbeat)))
    elif args.workers > 1:
        if args.rehearsal or args.learning_rehearsal:
            parser.error("--workers above 1 is only for the retained runtime, not rehearsals")
        serve_workers(args.port, args.workers, args.generation, args.frontend_port)
    else:
        asyncio.run(serve(args.port, args.generation, args.frontend_port, rehearsal=args.rehearsal,
            learning_rehearsal=args.learning_rehearsal))


if __name__ == "__main__":
    main()
