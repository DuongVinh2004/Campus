"""Seed one demo class in the cloud learning store and turn its per-class features on.

  runuser -u campus247 -g campus247 -G clamav -- env CAMPUS247_PROFILE=cloud .venv/bin/python -B infra/cloud/seed_learning_demo.py \
      --config infra/local/learning-cloud-20261208/config.json

(the clamav group opens the scanner socket, as the API unit's SupplementaryGroups does)

Run once after infra/cloud/install_learning.sh, with the API stopped or restarted afterwards (it reads the config at start).
It creates a term, a course, one class with the synthetic lecturer and both synthetic students, a session and a published
lecture (the synthetic fixture PDF, scanned by clamd like every upload), then lists that class in the per-class feature lists.
Accessible text stays off: it needs the OCR sandbox, a Windows/WSL build. Accounts act through their synthetic identities
directly; no password is used. It refuses to run twice.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]
TENANT = "huce-local-public"
FLAGS = ("page_feedback_offerings", "version_change_offerings", "exit_ticket_offerings", "idea_card_offerings", "practice_offerings")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--finish", nargs=2, metavar=("OFFERING", "VERSION"),
                        help="complete an earlier run that stopped before publishing: wait for the scan, publish, list the class")
    args = parser.parse_args()
    config_path = (ROOT / args.config) if not args.config.is_absolute() else args.config
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if any(config.get(flag) for flag in FLAGS):
        raise SystemExit("a demo class is already listed in this config; nothing done")

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from starlette.middleware.base import BaseHTTPMiddleware

    from campus247.bootstrap.learning import load_local_learning
    from campus247.infrastructure.identity.local_learning import ISSUER
    from campus247.ports.identity import IdentityContext, IdentityRole
    from campus247.presentation.learning import create_learning_router

    service, adapter = load_local_learning(config_path, workspace=ROOT, tenant_id=TENANT)
    accounts = adapter.directory()["accounts"]
    students = [a for a in accounts if a["role"] == "STUDENT"]
    by_role = {"SYSTEM_ADMIN": next(a for a in accounts if a["role"] == "SYSTEM_ADMIN"),
               "LECTURER": next(a for a in accounts if a["role"] == "LECTURER"), "STUDENT": students[0], "STUDENT_2": students[1]}

    def identity(account):
        now = datetime.now(UTC)
        return IdentityContext(account["subject_id"], "local-learning:" + account["subject_id"], ISSUER,
            (IdentityRole(account["role"]),), account["display_name"], now, now + timedelta(minutes=30),
            tenant_id=TENANT, session_id=str(uuid4()), is_synthetic=True,
            student_code="SYN-LEARNING-" + account["subject_id"][-8:] if account["role"] == "STUDENT" else None)

    # One session per account for the whole run: a confirmation preview is bound to the session that asked for it.
    sessions = {role: identity(account) for role, account in by_role.items()}

    class As(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            request.state.identity = sessions[request.headers["x-as"]]
            return await call_next(request)

    app = FastAPI()
    app.add_middleware(As)
    app.include_router(create_learning_router(service))

    def call(client, method, path, who, **kw):
        extra = {"Idempotency-Key": str(uuid4())} if method in {"POST", "PUT", "PATCH"} else {}
        response = client.request(method, "/v1/learning" + path, headers={"x-as": who} | extra, **kw)
        if response.status_code >= 300:
            raise SystemExit(f"{method} {path}: {response.status_code} {response.text[:300]}")
        return response.json()

    def confirmed(client, action, target, payload):
        preview = call(client, "POST", "/action-previews", "SYSTEM_ADMIN", json={"action": action, "target_id": target, "payload": payload})
        return payload | {k: preview[k] for k in ("preview_id", "confirmation_token")}

    def publish_when_scanned(client, version):
        # The scan (clamd) and page preparation run in service.tick; a busy scanner can take a few rounds.
        for _ in range(30):
            client.portal.call(service.tick)
            preview = call(client, "POST", f"/versions/{version}/publication-preview", "LECTURER", json={"action": "publish"})
            published = client.post(f"/v1/learning/versions/{version}/publish",
                                    json={k: preview[k] for k in ("preview_id", "confirmation_token")},
                                    headers={"x-as": "LECTURER", "Idempotency-Key": str(uuid4())})
            if published.status_code == 200:
                return published.json()
            if "FILE_NOT_READY" not in published.text:
                raise SystemExit(f"publish {version}: {published.status_code} {published.text[:300]}")
            time.sleep(2)
        raise SystemExit(f"version {version} did not pass the scan: {published.text[:300]}")

    fixture = ROOT / "infra/local/learning-cloud-fixture.pdf"
    data = fixture.read_bytes()
    if args.finish:
        offering, version = args.finish
        with TestClient(app) as client:
            publish_when_scanned(client, version)
        for flag in FLAGS:
            config[flag] = [offering]
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        print(json.dumps({"offering": offering, "features": list(FLAGS), "finished": True}))
        return
    with TestClient(app) as client:
        term = call(client, "POST", "/terms", "SYSTEM_ADMIN", json=confirmed(client, "term-create", None,
            {"name": "Học kỳ 1 năm 2026-2027 (thử)", "start_date": "2026-09-01", "end_date": "2027-01-31"}))
        course = call(client, "POST", "/courses", "SYSTEM_ADMIN", json=confirmed(client, "course-create", None,
            {"code": "DEMO101", "name": "Lớp thử học liệu Campus 24/7"}))
        offering = call(client, "POST", "/offerings", "SYSTEM_ADMIN", json=confirmed(client, "offering-create", None,
            {"course_id": course["id"], "term_id": term["id"], "section_code": "A"}))["id"]
        for role, member in (("LECTURER", "INSTRUCTOR"), ("STUDENT", "STUDENT"), ("STUDENT_2", "STUDENT")):
            call(client, "POST", f"/offerings/{offering}/members", "SYSTEM_ADMIN",
                 json=confirmed(client, "member-create", offering, {"actor_subject_id": by_role[role]["subject_id"], "role": member}))
        session = call(client, "POST", f"/offerings/{offering}/sessions", "LECTURER", json={"title": "Buổi 1"})["id"]
        material = call(client, "POST", f"/offerings/{offering}/materials", "LECTURER",
                        json={"title": "Bài giảng thử (tài liệu tổng hợp)", "session_id": session})["id"]
        intent = call(client, "POST", f"/materials/{material}/upload-intents", "LECTURER",
                      json={"filename": "bai-giang-thu.pdf", "byte_size": len(data), "content_type": "application/pdf"})
        sent = client.put(f"/v1/learning/upload-intents/{intent['id']}/content", content=data,
                          headers={"x-as": "LECTURER", "Content-Type": "application/pdf"})
        if sent.status_code != 200:
            raise SystemExit(f"upload: {sent.status_code} {sent.text[:300]}")
        version = call(client, "POST", f"/upload-intents/{intent['id']}/complete", "LECTURER", json={})["id"]
        print(json.dumps({"offering": offering, "version": version}), flush=True)   # for --finish if the scan never passes
        publish_when_scanned(client, version)
    for flag in FLAGS:
        config[flag] = [offering]
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(json.dumps({"offering": offering, "features": list(FLAGS)}))


if __name__ == "__main__":
    main()
