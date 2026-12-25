"""The lecture assistant on a server that has the demo classes: allow it, publish the sample lectures, switch it on for them.

  R="runuser -u campus247 -g campus247 -G clamav -- .venv/bin/python -B infra/cloud/enable_lecture_assistant.py"
  $R allow                                  # the learning config: lecturer files may use the assistant (each still needs its lecturer)
  systemctl restart campus247-api           # the config is read at start
  $R lectures --pdfs <folder>               # the PDFs of `evals/lecture_tutor/run_live.py render --publish`
  $R open-practice                          # the learning config: practice questions, hints and the mastery map for those classes
  systemctl restart campus247-api
  $R practice                               # a set of questions a lecture (lecture_practice.json), concepts, and the class's tutor on
  $R ask --questions 1                      # as a student of each class, through the routes; paid model calls
  $R read-files                             # the learning config: scanned pages and PowerPoint, in every class (after install_reader.sh)
  systemctl restart campus247-api
  $R status

`allow` keeps the config it replaces beside it (config.json.before-lecture-assistant-<time>); `forbid` puts the permission back to off,
after which no lecturer file can be asked about, whatever its switch says. `stop-reading` takes the reader of `read-files` out again;
text that a lecturer has already reviewed and published stays.
`lectures` acts as the lecturer of each class through the application's own routes: upload, the clamd scan and page preparation,
publication with its preview, then the assistant's switch with its confirmation; every step is in the audit log under that lecturer.
Only the sample lectures are switched on, unless `--also "Bài "` names more; a document or a class whose lecturer has set the
switch, on or off, is left alone. It can be run again. Nobody's password is used. All of it is simulated and says so.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(os.environ.get("CAMPUS247_ROOT") or Path(__file__).resolve().parents[2])
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "services/worker/src"), str(ROOT / "scripts")]
TENANT = "huce-local-public"
STATE = ROOT / "infra/local/knowledge-platform-20261023"
READER = "/run/campus247-reader.sock"
MODES = ["ask", "explain", "example", "summary", "quiz", "check", "hint"]
ABOUT = "Tài liệu mô phỏng. Đọc rồi bấm “Hỏi AI” để hỏi trợ giảng."
# file -> (course, title); each goes to every class of the course that has a lecturer
LECTURES = {"it3080-ipv4": ("IT3080", "Bài 5: Địa chỉ IPv4, chia mạng con và định tuyến tĩnh"),
            "it3090-chuan-hoa": ("IT3090", "Bài 5: Phụ thuộc hàm và chuẩn hóa lược đồ"),
            "mi2020-phan-phoi": ("MI2020", "Bài 5: Biến ngẫu nhiên và các phân phối thường gặp"),
            "kx3030-so-do-mang": ("KX3030", "Bài 5: Tính toán sơ đồ mạng và đường găng")}
PROVIDER = "DeepSeek, nhà cung cấp mô hình ngôn ngữ (đừng bật cho tệp có danh sách sinh viên, mã số hay số điện thoại)"
TRY = {"it3080-ipv4": (3, "mạng /26 dùng được bao nhiêu máy?"), "it3090-chuan-hoa": (2, "3NF là gì?"),
       "mi2020-phan-phoi": (2, "phuong sai cua phan phoi poisson la gi"), "kx3030-so-do-mang": (2, "đường găng là gì?")}


def config_path(args) -> Path:
    given = args.config or os.environ.get("CAMPUS_LEARNING_CONFIG") or "infra/local/learning-cloud-20261208/config.json"
    return ROOT / given


def write_config(path: Path, change: dict) -> None:
    before = path.read_bytes()
    kept = path.with_name(f"{path.name}.before-lecture-assistant-{datetime.now(UTC):%Y%m%dT%H%M%SZ}")
    kept.write_bytes(before)
    os.chmod(kept, 0o600)
    config = json.loads(before) | change
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps({k: v for k, v in config.items() if v is not None}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temporary, path.stat().st_mode & 0o777)
    os.replace(temporary, path)
    print(json.dumps({"config": str(path), "kept": kept.name, "changed": change}, ensure_ascii=False))


class Classes:
    """The learning service of this server, spoken to through its routes as the people of its classes."""

    def __init__(self, args):
        self.args, self.sessions, self.service = args, {}, None

    @asynccontextmanager
    async def lifespan(self, app):
        import asyncpg
        from campus247.bootstrap.learning import load_local_learning
        from campus247.presentation.learning import create_learning_router
        path = config_path(self.args)
        config = json.loads(path.read_text(encoding="utf-8"))
        pool = None
        if config["storage"] == "postgres":
            value = json.loads((STATE / "local-connection.json").read_text(encoding="utf-8")) if not self.args.connection else json.loads(Path(self.args.connection).read_text(encoding="utf-8"))
            pool = await asyncpg.create_pool(host=value["host"], port=value["port"], user=value["user"], password=value["password"], database=config["database_name"],
                                             min_size=1, max_size=3, command_timeout=30)
        try:
            self.service, _ = load_local_learning(path, workspace=ROOT, tenant_id=TENANT, postgres_pool=pool, verified_database_name=config.get("database_name"),
                                                  verified_schema_revision=await pool.fetchval("SELECT version_num FROM alembic_version") if pool else None)
            if self.args.command not in {"ask", "try-practice"}:   # switching on is refused where no model is configured; nothing is asked here
                self.service.ai_gateway = self.service.ai_verifier = object()
            else:
                self.with_model()
            app.include_router(create_learning_router(self.service))
            yield
        finally:
            if pool:
                await pool.close()

    def with_model(self):
        import httpx
        from campus247.application.knowledge.platform_models import EMBED_MODEL, EMBED_REVISION
        from campus247.infrastructure.learning.lecture_embeddings import LectureEmbedder
        from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
        from campus247.infrastructure.retrieval.tei import TEIEmbeddingAdapter
        from campus247.ports.embedding import EmbeddingProfile
        self.service.ai_gateway = RemoteGateway("http://127.0.0.1:8025", read_token(ROOT / "infra/local/public-rag-20261013/gateway-sidecar.token"))
        self.service.ai_verifier = object()
        self.service.study_embedder = LectureEmbedder(TEIEmbeddingAdapter(EmbeddingProfile(EMBED_MODEL, EMBED_REVISION, 1024, batch_limit=1, timeout_ms=30000),
            lambda: httpx.AsyncClient(base_url="http://127.0.0.1:18081", trust_env=False, follow_redirects=False, verify=False)), self.service.blobs.root.parent / "lecture-index")

    def app(self):
        from fastapi import FastAPI
        from starlette.middleware.base import BaseHTTPMiddleware
        people = self.sessions

        class As(BaseHTTPMiddleware):
            async def dispatch(self, request, call_next):
                request.state.identity = people[request.headers["x-as"]]
                return await call_next(request)
        app = FastAPI(lifespan=self.lifespan)
        app.add_middleware(As)
        return app

    def person(self, subject: str, role: str, name: str = "-") -> str:
        """The header value that stands for this member; the same session through the run (a preview is bound to it)."""
        from campus247.ports.identity import IdentityContext, IdentityRole
        if subject not in self.sessions:
            now = datetime.now(UTC)
            self.sessions[subject] = IdentityContext(subject, "server-console:" + subject, "campus247-server-console", (IdentityRole(role),), name, now,
                now + timedelta(hours=1), tenant_id=TENANT, session_id=str(uuid4()), is_synthetic=False,
                student_code="SYN-" + subject[-8:] if role == "STUDENT" else None)
        return subject


def call(client, method, path, who, *, ok=(200, 201), **kw):
    headers = {"x-as": who} | ({"Idempotency-Key": str(uuid4())} if method in {"POST", "PUT", "PATCH"} else {}) | kw.pop("headers", {})
    reply = client.request(method, "/v1/learning" + path, headers=headers, **kw)
    if reply.status_code not in ok:
        raise SystemExit(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
    return reply.json() if reply.content else {}


def rows(value):
    return value["items"] if isinstance(value, dict) and "items" in value else value


async def overview(service):
    """{course code: [(offering, lecturer, students)]} of the active classes."""
    async with service.repository.transaction() as s:
        found: dict[str, list] = {}
        for offering in s["offerings"].values():
            members = [m for m in s["members"].values() if m["offering_id"] == offering["id"] and m["status"] == "ACTIVE"]
            teacher = next((m["actor_subject_id"] for m in members if m["role"] == "INSTRUCTOR"), None)
            if offering["status"] == "ACTIVE" and teacher:
                found.setdefault(s["courses"][offering["course_id"]]["code"], []).append(
                    (dict(offering), teacher, [m["actor_subject_id"] for m in members if m["role"] == "STUDENT"]))
        return found


def published(client, who, version, limit_s=240):
    """Publish when the scan and the page preparation are done (by the API's own worker, or by the tick here)."""
    until = time.monotonic() + limit_s
    while time.monotonic() < until:
        client.portal.call(client.app.state.classes.service.tick)
        value = call(client, "GET", f"/versions/{version}", who)
        state = value.get("version", value)["processing_state"]
        if state in {"REJECTED", "FAILED"}:
            raise SystemExit(f"version {version}: {state}")
        if state == "READY":
            preview = call(client, "POST", f"/versions/{version}/publication-preview", who, json={"action": "publish"})
            return call(client, "POST", f"/versions/{version}/publish", who, json={k: preview[k] for k in ("preview_id", "confirmation_token")})
        time.sleep(2)
    raise SystemExit(f"version {version} did not get ready in {limit_s} s")


def switch_on(client, who, material) -> bool:
    current = material["study_assistant"]
    if current.get("revision", 0):   # somebody has set it, on or off: their choice stands
        return False
    payload = {"revision": current.get("revision", 0), "enabled": True, "modes": MODES}
    preview = call(client, "POST", "/action-previews", who, json={"action": "study-assistant-settings", "target_id": material["id"], "payload": payload})
    call(client, "PUT", f"/materials/{material['id']}/study-assistant", who, json=payload | {k: preview[k] for k in ("preview_id", "confirmation_token")})
    return True


async def materials_of(service, offering_id):
    async with service.repository.transaction() as s:
        return [{"id": m["id"], "title": m["title"], "version": m["current_published_version_id"], "study_assistant": dict(m.get("study_assistant") or {})}
                for m in s["materials"].values() if m["offering_id"] == offering_id and m["visibility"] == "VISIBLE"]


def lectures(classes, client, args):
    done = {"uploaded": 0, "switched_on": 0, "already": 0}
    offerings = client.portal.call(overview, classes.service)
    for key, (course, title) in LECTURES.items():
        data = (args.pdfs / f"{key}.pdf").read_bytes()
        for offering, teacher, _ in offerings.get(course, []):
            who = classes.person(teacher, "LECTURER")
            here = client.portal.call(materials_of, classes.service, offering["id"])
            mine = next((m for m in here if m["title"] == title), None)
            if mine is None or not mine["version"]:
                sessions = rows(call(client, "GET", f"/offerings/{offering['id']}/sessions?limit=100", who))
                begun = [x for x in sessions if x.get("starts_at") and datetime.fromisoformat(x["starts_at"].replace("Z", "+00:00")) <= datetime.now(UTC)]
                session = (begun or sessions)[-1]   # the class page opens at the last session that has begun
                material = mine["id"] if mine else call(   # left without a published file by a run that stopped
                    client, "POST", f"/offerings/{offering['id']}/materials", who, json={"title": title, "description": ABOUT, "session_id": session["id"]})["id"]
                intent = call(client, "POST", f"/materials/{material}/upload-intents", who, json={"filename": f"{key}.pdf", "byte_size": len(data), "content_type": "application/pdf"})
                call(client, "PUT", f"/upload-intents/{intent['id']}/content", who, content=data, headers={"Content-Type": "application/pdf"})
                published(client, who, call(client, "POST", f"/upload-intents/{intent['id']}/complete", who, json={})["id"])
                done["uploaded"] += 1
                here = client.portal.call(materials_of, classes.service, offering["id"])
            on = 0
            for material in here:
                if material["version"] and (material["title"] == title or any(material["title"].startswith(prefix) for prefix in args.also)):
                    on += switch_on(client, who, material)
            done["switched_on"] += on
            done["already"] += on == 0
            print(f"{course} {offering['section_code']}: {title.split(':')[0]}, assistant switched on for {on} document(s) more", flush=True)
    print(json.dumps(done))


async def class_state(service, offering_id):
    """(sets by title, concept labels, tutor settings) of a class."""
    async with service.repository.transaction() as s:
        return ({x["title"]: x["status"] for x in s["practice_sets"].values() if x["offering_id"] == offering_id},
                {x["label"] for x in s["concepts"].values() if x["offering_id"] == offering_id},
                dict(next((x for x in s["tutor_settings"].values() if x["offering_id"] == offering_id), {})))


async def place_of(service, version_id):
    async with service.repository.transaction() as s:
        material = s["versions"][version_id]["material_id"]
        return next(x["session_id"] for x in s["links"].values() if x["material_id"] == material and x.get("active", True))


def practice(classes, client, args):
    """A published set of questions for each sample lecture, the concepts they measure, and hints on."""
    wanted = json.loads(Path(__file__).with_name("lecture_practice.json").read_text(encoding="utf-8"))
    offerings, made = client.portal.call(overview, classes.service), 0
    for key, (course, title) in LECTURES.items():
        for offering, teacher, _ in offerings.get(course, []):
            who, plan = classes.person(teacher, "LECTURER"), wanted[key]
            lecture = next(m for m in client.portal.call(materials_of, classes.service, offering["id"]) if m["title"] == title)
            sets, concepts, settings = client.portal.call(class_state, classes.service, offering["id"])
            if plan["title"] in sets:
                continue
            session = client.portal.call(place_of, classes.service, lecture["version"])
            row = call(client, "POST", f"/sessions/{session}/practice-sets", who, json={"version_id": lecture["version"], "title": plan["title"]})
            items = []
            for n, item in enumerate(plan["items"]):
                texts = [*item["wrong"]]
                texts.insert((n * 2 + 1) % 4, item["right"])   # the right answer does not always stand in the same place
                options = [{"id": "ABCD"[i], "text": text} for i, text in enumerate(texts)]
                saved = call(client, "PUT", f"/practice-sets/{row['id']}/items", who, json={
                    "revision": row["revision"], "item_id": None, "kind": "single_choice", "prompt": item["prompt"], "options": options,
                    "answer": ["ABCD"[texts.index(item["right"])]], "accepted": [], "explanation": item["why"], "citations": [{"page_no": item["page"], "quote": item["quote"]}]})
                row = call(client, "GET", f"/practice-sets/{row['id']}", who)
                items.append(next((i["id"] for i in row["items"] if i["prompt"] == item["prompt"]), saved.get("id")))
            call(client, "POST", f"/practice-sets/{row['id']}/publication", who, json={"revision": row["revision"]})
            for label, places in plan["concepts"].items():
                if label not in concepts:
                    call(client, "POST", f"/mastery/offerings/{offering['id']}/concepts", who,
                         json={"label": label, "description": "", "links": [{"kind": "PRACTICE_ITEM", "target": items[i], "weight": 1.0} for i in places]})
            if not settings.get("revision", 0):
                call(client, "PUT", f"/tutor/offerings/{offering['id']}/settings", who,
                     json={"revision": settings.get("revision", 0), "tutor_enabled": True, "reveal_after_attempts": 3, "model_hints_enabled": True})
            made += 1
            print(f"{course} {offering['section_code']}: {len(items)} questions, {len(plan['concepts'])} concepts, tutor on", flush=True)
    print(json.dumps({"sets": made}))


def try_practice(classes, client, args):
    """A student of the first class of each course answers wrong once and asks for a hint."""
    offerings, bad = client.portal.call(overview, classes.service), 0
    for key, (course, title) in LECTURES.items():
        offering, _, students = offerings[course][0]
        who = classes.person(students[0], "STUDENT")
        lecture = next(m for m in client.portal.call(materials_of, classes.service, offering["id"]) if m["title"] == title)
        listed = rows(call(client, "GET", f"/sessions/{client.portal.call(place_of, classes.service, lecture['version'])}/practice-sets", who))
        value = call(client, "GET", f"/practice-sets/{listed[0]['id']}", who)
        plan = json.loads(Path(__file__).with_name("lecture_practice.json").read_text(encoding="utf-8"))[key]["items"][0]
        item = next(i for i in value["items"] if i["prompt"] == plan["prompt"])
        wrong = next(o["id"] for o in item["options"] if o["text"] == plan["wrong"][0])
        call(client, "POST", f"/practice-items/{item['id']}/attempts", who, json={"choices": [wrong]})
        reply = client.post(f"/v1/learning/tutor/practice-items/{item['id']}/hints", headers={"x-as": who, "Idempotency-Key": str(uuid4())}, json={})
        body = reply.json()
        bad += reply.status_code != 200 or plan["right"] == body.get("hint")
        mastery = call(client, "GET", f"/mastery/offerings/{offering['id']}/me", who)
        print(course, reply.status_code, body.get("origin") or body.get("code"), "|", (body.get("hint") or "")[:220].replace("\n", " "), "| mastery", len(mastery.get("concepts", mastery) if isinstance(mastery, dict) else mastery))
    raise SystemExit(1 if bad else 0)


def ask(classes, client, args):
    offerings, bad = client.portal.call(overview, classes.service), 0
    for key, (course, title) in LECTURES.items():
        for offering, _, students in offerings.get(course, [])[:args.questions]:
            who = classes.person(students[0], "STUDENT")
            material = next(m for m in client.portal.call(materials_of, classes.service, offering["id"]) if m["title"] == title)
            capability = call(client, "GET", f"/versions/{material['version']}", who)["capabilities"]["study_assistant"]
            page, question = TRY[key]
            started = time.monotonic()
            reply = client.post(f"/v1/learning/versions/{material['version']}/study-questions", headers={"x-as": who, "Idempotency-Key": str(uuid4())},
                                json={"mode": "ask", "question": question, "page_no": page})
            body = reply.json()
            bad += body.get("status") != "ANSWERED"
            print(course, offering["section_code"], "available", capability["available"], "|", question, "->", reply.status_code, body.get("status") or body.get("code"),
                  f"{time.monotonic() - started:.1f}s", "pages", [c["page_no"] for c in body.get("citations", [])], "|", (body.get("answer") or "")[:160].replace("\n", " "), flush=True)
    raise SystemExit(1 if bad else 0)


def read_files(offerings, path: Path) -> None:
    """Every class with a lecturer may have its scanned pages read, and PowerPoint may be uploaded. The working folders hold no more than a
    copy of the slides and their PDF; the scanned pages leave nothing there."""
    if not Path(READER).is_socket():
        raise SystemExit(f"{READER} is not there: systemctl status campus247-reader.socket")
    folders = {name: path.parent / name for name in ("reader-pages", "reader-slides")}
    for folder in folders.values():
        folder.mkdir(mode=0o700, exist_ok=True)
    listed = json.loads(path.read_text(encoding="utf-8")).get("accessible_text_offerings", [])
    ids = {offering["id"] for classes in offerings.values() for offering, _, _ in classes}
    write_config(path, {"accessible_text_offerings": sorted({*listed, *ids}),
                        "accessible_text_runtime": {"executor": "reader-socket", "socket": READER, "work_root": folders["reader-pages"].relative_to(ROOT).as_posix(), "language": "vie+eng"},
                        "pptx_converter": {"enabled": True, "executor": "reader-socket", "socket": READER, "output_root": folders["reader-slides"].relative_to(ROOT).as_posix()}})


async def state(service):
    async with service.repository.transaction() as s:
        on = [m for m in s["materials"].values() if (m.get("study_assistant") or {}).get("enabled")]
        return {"lecturer_files_allowed": service.study_real_materials, "daily_limit": service.study_daily_limit, "documents": len(s["materials"]), "assistant_on": len(on),
                "practice_sets": len(s.get("practice_sets", {})), "classes_with_it": len({m["offering_id"] for m in on}), "students_who_asked": len(s.get("study_usage", {}))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("allow", "forbid", "lectures", "open-practice", "practice", "try-practice", "ask", "read-files", "stop-reading", "status"))
    parser.add_argument("--config", help="learning config, relative to the application folder (default: CAMPUS_LEARNING_CONFIG)")
    parser.add_argument("--connection", help="another file with the database account (a rehearsal)")
    parser.add_argument("--pdfs", type=Path)
    parser.add_argument("--also", action="append", default=[], metavar="TITLE",
                        help="`lectures`: switch the assistant on for the documents of these classes whose title begins so, too (nobody set them yet)")
    parser.add_argument("--questions", type=int, default=1, help="classes of each course that ask one question")
    args = parser.parse_args()
    if args.command in {"allow", "forbid"}:
        write_config(config_path(args), {"study_assistant_lecturer_materials": args.command == "allow"} | (
            {"study_assistant_provider_label": PROVIDER} if args.command == "allow" else {}))
        return
    if args.command == "stop-reading":
        write_config(config_path(args), {"accessible_text_runtime": None, "pptx_converter": None})
        return
    from fastapi.testclient import TestClient
    classes = Classes(args)
    app = classes.app()
    app.state.classes = classes
    with TestClient(app) as client:
        if args.command == "open-practice":
            offerings = client.portal.call(overview, classes.service)
            ids = sorted(o["id"] for course, _ in LECTURES.values() for o, _, _ in offerings.get(course, []))
            listed = json.loads(config_path(args).read_text(encoding="utf-8"))
            write_config(config_path(args), {"practice_offerings": sorted({*listed.get("practice_offerings", []), *ids})})
        elif args.command == "read-files":
            read_files(client.portal.call(overview, classes.service), config_path(args))
        elif args.command == "status":
            print(json.dumps(client.portal.call(state, classes.service), ensure_ascii=False))
        else:
            {"lectures": lectures, "ask": ask, "practice": practice, "try-practice": try_practice}[args.command](classes, client, args)


if __name__ == "__main__":
    asyncio.set_event_loop_policy(None)
    main()
