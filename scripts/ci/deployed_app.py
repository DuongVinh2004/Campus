"""The application that is really deployed (`make_app` in scripts/knowledge_platform.py), assembled without a server around it.

Everything the assembly wires is the real thing: routes, sign-in, permissions, middleware and the SQLite stores, in a throwaway folder.
Only what needs another process is replaced: the PostgreSQL pool answers just the two questions asked at start, no model server and no
provider is reached. So the knowledge console, course sections kept in PostgreSQL and the answers of the assistant are out of reach here
(scripts/ci/postgres_tests.py covers the database side).

  from deployed_app import assemble, ACCOUNTS      # tests/journeys
  python scripts/ci/deployed_app.py --check        # contracts/openapi/v1/runtime.json is what the application offers
  python scripts/ci/deployed_app.py --write        # after a route was added or changed
  python scripts/ci/deployed_app.py --serve 8415 --web 3415      # in front of a built web on 3415, for apps/web/e2e-ci
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for folder in ("scripts", "services/api/src", "packages/synthetic/src"):
    if str(ROOT / folder) not in sys.path:
        sys.path.insert(0, str(ROOT / folder))
CONTRACT = ROOT / "contracts/openapi/v1/runtime.json"
ALSO_ON = ("classes.workspace", "classes.attendance", "grades.book", "grades.transcript", "grades.student_record", "account.profile", "account.management",
           "grades.programme", "advising.workspace", "classes.assignments", "exams.lists", "exams.deferrals", "grades.appeals", "training.teaching_changes", "overview.weekly", "chat.source_pages")
PASSWORD = "only-for-this-throwaway-folder"  # noqa: S105 -- the accounts below exist in a temporary folder only
# name -> role; every one of them signs in with PASSWORD
ACCOUNTS = {"admin": "KNOWLEDGE_OWNER", "student": "STUDENT", "student-two": "STUDENT", "lecturer": "LECTURER", "lecturer-two": "LECTURER", "head": "LECTURER",
            "officer": "SUPPORT_OFFICER", "training": "TRAINING_OFFICER", "board": "ACADEMIC_BOARD"}
SYSTEM_ADMIN = "sysadmin"  # lives in the learning file, the one place that role comes from; signs in with PASSWORD too


def _password() -> dict:
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "password_hash": hashlib.scrypt(PASSWORD.encode(), salt=salt, n=16384, r=8, p=1).hex()}


def write_accounts(folder: Path, tenant: str) -> None:
    from campus247.domain.shared.values import generate_uuid7
    from campus247.infrastructure.identity import local_directory, local_learning, local_owner
    (folder / "owner-identity.json").write_text(json.dumps({
        "tenant": tenant, "issuer": local_owner.ISSUER, "username": "admin", "owner_id": generate_uuid7(), "agent_id": generate_uuid7(),
        "signing_key": secrets.token_hex(32), **_password()}), encoding="utf-8")
    extra = {"head": {"department_code": "CNPM", "heads_department": True}, "lecturer": {"department_code": "CNPM"}, "lecturer-two": {"department_code": "CNPM"}}
    accounts = [{"username": name, "role": role, "subject_id": generate_uuid7(), "display_name": f"Tài khoản thử {name}",
                 "student_code" if role == "STUDENT" else "staff_code": f"SIM-{index:04d}", **extra.get(name, {}), **_password()}
                for index, (name, role) in enumerate(ACCOUNTS.items()) if name != "admin"]
    (folder / "campus-directory.json").write_text(json.dumps({
        "schema": local_directory.SCHEMA, "tenant": tenant, "issuer": local_directory.ISSUER, "university_identity_verified": False,
        "simulated": True, "signing_key": secrets.token_hex(32), "accounts": accounts}), encoding="utf-8")
    (folder / "learning-identity.json").write_text(json.dumps({
        "schema": "local-learning-v1", "tenant": tenant, "issuer": local_learning.ISSUER, "university_identity_verified": False,
        "signing_key": secrets.token_hex(32), "accounts": [{
            "username": SYSTEM_ADMIN, "role": "SYSTEM_ADMIN", "subject_id": generate_uuid7(), "display_name": "Tài khoản thử sysadmin",
            "is_synthetic": True, **_password()}]}), encoding="utf-8")


class NoDatabase:
    """Stands in for the asyncpg pool. A request that needs the database fails like one whose database is away."""

    def __init__(self, database: str, revision: str) -> None:
        self.database, self.revision, self.assembled = database, revision, False

    async def fetchval(self, query, *args, **kwargs):
        if "version_num" in query:
            return self.revision
        if "current_database()" in query:
            return self.database
        raise ConnectionError("no database in this assembly")

    async def _away(self, *args, **kwargs):
        raise ConnectionError("no database in this assembly")

    execute = executemany = fetch = fetchrow = _away

    @contextlib.asynccontextmanager
    async def acquire(self, *args, **kwargs):
        if self.assembled:
            raise ConnectionRefusedError("no database in this assembly")
        yield self

    async def close(self):
        pass

    def terminate(self):
        pass


def assemble(folder: Path, environment: dict[str, str] | None = None, *, frontend_port: int | None = None, api_port: int = 8015):
    """The deployed FastAPI application with its state in `folder` (empty, inside the checkout). Changes os.environ and the module
    knowledge_platform for the rest of the process; tests put both back (tests/journeys/conftest.py)."""
    import asyncpg
    import knowledge_platform as platform
    folder.mkdir(parents=True, exist_ok=True)
    write_accounts(folder, platform.TENANT)
    os.environ.update({"CAMPUS247_PROFILE": "cloud", "CAMPUS247_RAG_ENGINE": "v1", "CAMPUS_LEARNING_ENABLED": "false",
                       "CAMPUS_LEARNING_AI_ENABLED": "false",
                       "CAMPUS247_SCANNER_PORT": "9", "CAMPUS247_SCANNER_RETRY_SECONDS": "0",  # nobody listens there: a file cannot be scanned and is refused
                       **(environment or {})})
    platform.STATE = folder
    platform.connection = lambda: {"host": "127.0.0.1", "port": platform.DB_PORT, "database": platform.DB_NAME, "user": "nobody", "password": "x"}

    pool = NoDatabase(platform.DB_NAME, platform.SCHEMA_HEAD)

    async def create_pool(**_):
        return pool
    # The class records and the accounts pages are off in the profile until the owner turns them on; the description and the
    # journeys cover them all the same.
    from campus247.infrastructure import feature_profile
    load, feature_profile.load_feature_profile = feature_profile.load_feature_profile, lambda *a, **kw: {**load(*a, **kw), **dict.fromkeys(ALSO_ON, True)}
    # The learning service needs the database, its accounts do not: the system administrator is one of them.
    from campus247.infrastructure.identity import local_learning, local_student
    whole, admins = local_student.LocalCampusIdentityAdapter, local_learning.LocalLearningIdentityAdapter(folder / "learning-identity.json", platform.TENANT)
    local_student.LocalCampusIdentityAdapter = lambda *a, learning=None, **kw: whole(*a, learning=learning or admins, **kw)
    original, asyncpg.create_pool = asyncpg.create_pool, create_pool
    try:
        return asyncio.run(platform.make_app(frontend_port=frontend_port, api_port=api_port))
    finally:
        asyncpg.create_pool, pool.assembled, feature_profile.load_feature_profile = original, True, load
        local_student.LocalCampusIdentityAdapter = whole


def answering(routes) -> list:
    """Of two routes with one address the first registered answers; FastAPI's own description would show the last."""
    kept, taken = [], set()
    for route in routes:
        address = re.sub(r"\{[^}]*\}", "{}", getattr(route, "path", ""))
        asked = {(method, address) for method in getattr(route, "methods", None) or ()}
        if asked and asked <= taken:
            continue
        taken |= asked
        kept.append(route)
    return kept


def described(app) -> dict:
    """What the application offers, in a stable order. The deployed one serves no /docs and no /openapi.json; this file is its reference."""
    from fastapi.openapi.utils import get_openapi
    from fastapi.routing import iter_route_contexts
    document = get_openapi(title="Campus 24/7 API", version="1", routes=answering(iter_route_contexts(app.routes)), description=(
        "Generated by scripts/ci/deployed_app.py from the application that is deployed: every route, its parameters and its request bodies. "
        "Do not edit. openapi.yaml beside it is the hand-written contract of the first services, with their answers and errors."))
    for path in document["paths"].values():
        for operation in path.values():
            operation["responses"].pop("422", None)  # FastAPI writes the same one below every operation
    for form in document["components"]["schemas"].values():
        for field in form.get("properties", {}).values():
            if "contentMediaType" in field:
                field["format"] = "binary"  # the locked FastAPI says so, an older one on a developer's machine does not
    return json.loads(json.dumps(document, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--check", action="store_true")
    choice.add_argument("--write", action="store_true")
    choice.add_argument("--serve", type=int, metavar="PORT")
    parser.add_argument("--web", type=int, metavar="PORT", help="port of the built web on this machine")
    args = parser.parse_args()
    if args.serve:
        import uvicorn
        from sample_classes import add
        folder = ROOT / f".ci-evidence/deployed-app-{os.getpid()}"
        app = assemble(folder, frontend_port=args.web, api_port=args.serve)
        add(folder)
        uvicorn.run(app, host="127.0.0.1", port=args.serve, access_log=False, log_level="warning",
                    lifespan="off")  # its background jobs need the database
        return 0
    folder = ROOT / f".ci-evidence/deployed-app-{os.getpid()}"
    try:
        document = described(assemble(folder))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    text = json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if args.write:
        CONTRACT.write_text(text, encoding="utf-8", newline="\n")
        print(f"{CONTRACT.relative_to(ROOT)}: {len(document['paths'])} paths")
        return 0
    same = CONTRACT.is_file() and CONTRACT.read_text(encoding="utf-8") == text
    print("RESULT same" if same else "RESULT the description differs from the application: run it with --write and review the difference")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
