"""Seed the simulated semester's learning area through the RUNNING runtime's own API (as real users would).

    python scripts/seed_demo_learning.py pdfs        # render the simulated lecture PDFs (local Chrome)
    python scripts/seed_demo_learning.py classes     # term, courses, class sections, members (admin, preview+confirm)
    python scripts/seed_demo_learning.py sessions    # one session per timetable meeting of every section (lecturers)
    python scripts/seed_demo_learning.py materials   # uploads (ClamAV scan), publication, attached to their session
    python scripts/seed_demo_learning.py activity    # reading progress, bookmarks, notes, class questions and replies

Each step records what it created in infra/local/seed-demo-2026hk1/learning-receipt.json and skips what is already
there, so a rerun continues where it stopped. Credentials are read from the local credentials files and never printed.
All content is simulated. Every class section of the catalog's first term HK1 (demo_semester.py: the same sections,
lecturers, rooms and hours the timetable shows; HK2 has no learning offerings yet) becomes one learning offering, in
the learning term TERM_NAME, taught by its section lecturer; its sessions are the
timetable's meetings, so a material attached to a session sits on the day the class meets. Sessions this seed created
earlier on other dates are moved onto their meeting (the only change made to existing rows).
"""
from __future__ import annotations

import argparse
import html
import json
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import os

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "services/api/src")]
from demo import campus_2026hk1 as sem  # noqa: E402

# Another runtime (the cloud server) is seeded by pointing BASE at it, with its own receipt folder so ids never mix.
BASE = os.environ.get("CAMPUS_SEED_BASE", "http://127.0.0.1:8015").rstrip("/")
RECEIPTS = ROOT / os.environ.get("CAMPUS_SEED_RECEIPTS", "infra/local/seed-demo-2026hk1")
RECEIPT = RECEIPTS / "learning-receipt.json"
PDF_DIR = ROOT / ".tooling/demo-learning-pdfs-2026hk1"
LEARNING_CREDENTIALS = ROOT / "infra/local/learning-materials-20261104-01/credentials.json"
DIRECTORY = ROOT / "infra/local/knowledge-platform-20261023/campus-directory.json"
DIRECTORY_CREDENTIALS = ROOT / "infra/local/knowledge-platform-20261023/campus-directory-credentials.json"


def load_receipt() -> dict:
    if RECEIPT.exists():
        return json.loads(RECEIPT.read_text(encoding="utf-8"))
    return {"seed_batch": sem.BATCH, "courses": {}, "offerings": {}, "members": {}, "sessions": {}, "materials": {}, "activity": {}}


def save(receipt: dict) -> None:
    RECEIPTS.mkdir(parents=True, exist_ok=True)
    temporary = RECEIPT.with_suffix(".tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(RECEIPT)


class Api:
    """One signed-in person. Learning writes need the marker header the web client sends."""

    def __init__(self, username: str, password: str):
        self.username = username
        self.client = httpx.Client(base_url=BASE, trust_env=False, timeout=60,
                                   headers={"Origin": BASE, "X-Campus-Request": "learning"})
        for _ in range(8):  # sign-ins are rate limited per address
            reply = self.client.post("/v1/knowledge/platform/session", json={"username": username, "password": password})
            if reply.status_code != 429:
                break
            time.sleep(int(reply.headers.get("Retry-After", "30")) + 1)
        if reply.status_code != 200:
            raise SystemExit(f"sign-in refused for {username} (HTTP {reply.status_code})")

    def call(self, method: str, path: str, **kw) -> dict:
        headers = kw.pop("headers", {})
        if method in {"POST", "PUT", "PATCH"}:
            headers = {"Idempotency-Key": str(uuid.uuid4())} | headers
        for attempt in range(8):
            reply = self.client.request(method, "/v1/learning" + path, headers=headers, **kw)
            if reply.status_code == 429:
                time.sleep(int(reply.headers.get("Retry-After", "5")) + 1)
                continue
            if reply.status_code >= 400:
                raise RuntimeError(f"{self.username} {method} {path}: HTTP {reply.status_code} {reply.text[:300]}")
            return reply.json() if reply.content else {}
        raise RuntimeError(f"{self.username} {method} {path}: still rate limited")

    def confirmed(self, action: str, target: str | None, payload: dict) -> dict:
        preview = self.call("POST", "/action-previews", json={"action": action, "target_id": target, "payload": payload})
        return payload | {k: preview[k] for k in ("preview_id", "confirmation_token")}


def items(value):
    return value["items"] if isinstance(value, dict) and "items" in value else value


def learning_accounts() -> dict:
    return {a["username"]: a for a in json.loads(LEARNING_CREDENTIALS.read_text(encoding="utf-8"))["accounts"]}


def directory() -> tuple[dict, dict]:
    accounts = {a["username"]: a for a in json.loads(DIRECTORY.read_text(encoding="utf-8"))["accounts"]}
    passwords = {a["username"]: a["password"] for a in json.loads(DIRECTORY_CREDENTIALS.read_text(encoding="utf-8"))["accounts"]}
    return accounts, passwords


def class_students(class_code: str) -> list[dict]:
    accounts, _ = directory()
    return [a for a in accounts.values() if a.get("class_code") == class_code and a["role"] == "STUDENT"]


STUDENT_IDENTITY = ROOT / "infra/local/knowledge-platform-20261023/student-identity.json"


def local_student_subject(class_code: str) -> str | None:
    """The local student account studies in the class its timetable comes from (campus_ops_seed.LOCAL_STUDENT_CLASS)."""
    from campus247.infrastructure.repositories.campus_ops_seed import LOCAL_STUDENT_CLASS
    if class_code != LOCAL_STUDENT_CLASS or not STUDENT_IDENTITY.exists():
        return None
    return json.loads(STUDENT_IDENTITY.read_text(encoding="utf-8"))["subject_id"]


_APIS: dict[str, Api] = {}


def lecturer_api(name: str) -> Api:
    """Signed in as the lecturer the catalog names; gv.demo01-06 live in the learning identity, the others in the
    campus directory (seed_demo_campus.py lecturers)."""
    username = next(p["username"] for p in sem.instructors() if p["display_name"] == name)
    if username not in _APIS:
        creds = learning_accounts()
        password = creds[username]["password"] if username in creds else directory()[1][username]
        _APIS[username] = Api(username, password)
    return _APIS[username]


def lecturer_subject(name: str) -> str:
    username = next(p["username"] for p in sem.instructors() if p["display_name"] == name)
    creds = learning_accounts()
    return creds[username]["subject_id"] if username in creds else directory()[0][username]["subject_id"]


def meetings(code: str, class_code: str) -> list[dict]:
    return [r for r in sem.timetable(class_code) if r["kind"] == "CLASS" and r["course_code"] == code]


def local_day(row: dict):
    return datetime.fromisoformat(row["starts_at"]).astimezone(sem.ICT).date()


def week_of(row: dict) -> int:
    return (local_day(row) - sem.SEMESTER_START).days // 7 + 1


def material_plan(code: str) -> list[tuple[int | None, str]]:
    """(lecture index or None for the syllabus, title) of every material of a course, in teaching order."""
    lectures = sem.LEARNING[code][3] if code in sem.LEARNING else []
    return [(None, "Đề cương học phần " + code)] + [(i, f"Bài {i + 1}: {lectures[i][0]}") for i in range(len(lectures))]


def material_meeting(code: str, class_code: str, n: int) -> int:
    """Material n is taught at the section's first meeting of week 2n+1 (syllabus in week 1, then every other week)."""
    rows = meetings(code, class_code)
    return next(i for i, r in enumerate(rows) if week_of(r) >= 2 * n + 1)


def session_text(code: str, class_code: str, lecturer: str, i: int, row: dict) -> tuple[str, str]:
    topics = {material_meeting(code, class_code, n): (sem.LEARNING[code][3][index][0] if index is not None
                                                      else "Giới thiệu học phần và đề cương")
              for n, (index, _) in enumerate(material_plan(code))}
    title = f"Tuần {week_of(row)}: {topics.get(i, 'Học trên lớp')}"
    description = f"{sem.COURSES[code][0]} · lớp {class_code} · phòng {row['location']} · {lecturer}"
    return title, description + (f" · {row['note']}" if row["note"] else "")


# ------------------------------------------------------------------------------------------------------------ pdfs
STYLE = """<style>body{font-family:Arial,sans-serif;font-size:12.5pt;color:#1b1b1b;line-height:1.5}
h1{font-size:22pt;color:#163b67;margin:0 0 6pt}h2{font-size:15pt;color:#163b67;border-bottom:1px solid #c9d6e6;padding-bottom:3pt;margin-top:18pt}
.meta{color:#555;font-size:10.5pt}.cover{height:240mm;display:flex;flex-direction:column;justify-content:center;break-after:page}
.cover h1{font-size:28pt}.box{background:#f1f6fc;border-left:4px solid #163b67;padding:8pt 12pt;margin:10pt 0}
table{border-collapse:collapse;width:100%;font-size:11pt}td,th{border:1px solid #9aa9bb;padding:5pt 7pt;text-align:left}th{background:#e6eef8}
section{break-after:page}section:last-child{break-after:auto}.sim{color:#8a4b00;font-size:10pt}</style>"""


def page(title: str, body: str) -> str:
    return f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>{html.escape(title)}</title>{STYLE}</head><body>{body}</body></html>'


def syllabus_html(code: str) -> str:
    name, credits = sem.COURSES[code]
    sections = [(c, teacher) for c, k, teacher in sem.sections(sem.HK1) if k == code]
    classes = [c for c, _ in sections]
    teacher = "; ".join(f"{t} ({', '.join(c for c, x in sections if x == t)})" for t in dict.fromkeys(x for _, x in sections))
    if code in sem.LEARNING:
        _, _, goals, lectures = sem.LEARNING[code]
        rows = "".join(f"<tr><td>{2 * w - 1}</td><td>{html.escape(t)}</td><td>Đọc tài liệu bài {w}, làm bài tập cuối chương</td></tr>"
                       for w, (t, _) in enumerate(lectures, start=1))
    else:
        goals = [f"Nắm được kiến thức nền tảng của học phần {name}.", "Vận dụng kiến thức vào bài tập và đồ án của ngành.",
                 "Rèn kỹ năng tự học và làm việc nhóm."]
        rows = "".join(f"<tr><td>{w}</td><td>Học trên lớp theo thời khóa biểu</td><td>Ôn bài tuần {w}, làm bài tập được giao</td></tr>"
                       for w in range(1, sem.WEEKS + 1))
    goals_html = "".join(f"<li>{html.escape(g)}</li>" for g in goals)
    body = f"""<section class="cover"><p class="meta">{html.escape(sem.TERM_NAME)}</p><h1>Đề cương học phần {code}<br>{html.escape(name)}</h1>
<p>Số tín chỉ: {credits} · Giảng viên: {html.escape(teacher)}</p><p>Lớp học phần: {", ".join(classes)}</p>
<p class="sim">Tài liệu mô phỏng phục vụ chạy thử Campus 24/7; không phải đề cương chính thức của trường.</p></section>
<section><h2>1. Mục tiêu học phần</h2><ul>{goals_html}</ul>
<h2>2. Kế hoạch giảng dạy</h2><table><tr><th>Tuần</th><th>Nội dung</th><th>Chuẩn bị của sinh viên</th></tr>{rows}</table>
<h2>3. Đánh giá</h2><table><tr><th>Thành phần</th><th>Trọng số</th><th>Hình thức</th></tr>
<tr><td>Chuyên cần</td><td>10%</td><td>Điểm danh, tham gia trên lớp</td></tr><tr><td>Giữa kỳ</td><td>30%</td><td>Bài kiểm tra viết 60 phút</td></tr>
<tr><td>Cuối kỳ</td><td>60%</td><td>Thi viết 90 phút</td></tr></table>
<h2>4. Quy định lớp học</h2><p>Sinh viên vắng quá 20% số buổi không được dự thi cuối kỳ. Câu hỏi về bài giảng đặt trực tiếp trên trang tài liệu để cả lớp cùng xem.</p></section>"""
    return page(f"Đề cương {code}", body)


def lecture_html(code: str, index: int) -> str:
    _, _, _, lectures = sem.LEARNING[code]
    teachers = ", ".join(dict.fromkeys(t for _, k, t in sem.sections(sem.HK1) if k == code))
    title, points = lectures[index]
    name = sem.COURSES[code][0]
    example = next((p for p in points if p.startswith("Ví dụ")), None)
    keys = [p for p in points if p is not example][:2]
    sections = "<h2>Ghi nhớ</h2>" + "".join(f'<div class="box">{html.escape(p)}</div>' for p in keys)
    if example:
        sections += f"<h2>Ví dụ minh họa</h2><p>{html.escape(example)}</p>"
    body = f"""<section class="cover"><p class="meta">{code} · {html.escape(name)} · {html.escape(sem.TERM_NAME)}</p>
<h1>Bài {index + 1}: {html.escape(title)}</h1><p>Giảng viên: {html.escape(teachers)}</p>
<p class="sim">Tài liệu mô phỏng phục vụ chạy thử Campus 24/7.</p></section>
<section><h2>Nội dung chính</h2><ol>{"".join(f"<li>{html.escape(p)}</li>" for p in points)}</ol>{sections}</section>
<section><h2>Câu hỏi ôn tập</h2><ol>{"".join(f"<li>Giải thích bằng lời của bạn: {html.escape(p)}</li>" for p in points[:3])}</ol>
<p>Chuẩn bị cho buổi sau: đọc lại bài này và ghi câu hỏi trên trang tài liệu.</p></section>"""
    return page(f"{code} bài {index + 1}", body)


def pdf_name(code: str, index: int | None) -> str:
    return f"{code}-de-cuong.pdf" if index is None else f"{code}-bai-{index + 1:02d}.pdf"


def pdfs(_args) -> None:
    specs = []
    for code in dict.fromkeys(k for _, k, _ in sem.sections(sem.HK1)):
        specs.append({"file": pdf_name(code, None), "html": syllabus_html(code)})
        lectures = sem.LEARNING[code][3] if code in sem.LEARNING else []
        specs += [{"file": pdf_name(code, i), "html": lecture_html(code, i)} for i in range(len(lectures))]
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    spec_path = PDF_DIR / "specs.json"
    spec_path.write_text(json.dumps(specs, ensure_ascii=False), encoding="utf-8")
    subprocess.run(["node", str(ROOT / "scripts/demo/render_pdfs.mjs"), str(spec_path), str(PDF_DIR)], check=True, cwd=ROOT)


# --------------------------------------------------------------------------------------------------------- classes
def classes(_args) -> None:
    receipt = load_receipt()
    creds = learning_accounts()
    admin = Api("qt.hoctap.demo", creds["qt.hoctap.demo"]["password"])
    if "term" not in receipt:
        receipt["term"] = admin.call("POST", "/terms", json=admin.confirmed("term-create", None, {
            "name": sem.TERM_NAME, "start_date": sem.TERM_START.isoformat(), "end_date": sem.TERM_END.isoformat()}))["id"]
        save(receipt)
    for code in dict.fromkeys(k for _, k, _ in sem.sections(sem.HK1)):
        if code not in receipt["courses"]:
            receipt["courses"][code] = admin.call("POST", "/courses", json=admin.confirmed("course-create", None, {
                "code": code, "name": sem.COURSES[code][0]}))["id"]
            save(receipt)
    for class_code, code, lecturer_name in sem.sections(sem.HK1):
        key = f"{code}/{class_code}"
        if key not in receipt["offerings"]:
            payload = {"course_id": receipt["courses"][code], "term_id": receipt["term"], "section_code": class_code,
                       "title": f"{sem.COURSES[code][0]} — {class_code}"}
            receipt["offerings"][key] = admin.call("POST", "/offerings", json=admin.confirmed("offering-create", None, payload))["id"]
            save(receipt)
        offering = receipt["offerings"][key]
        people = [(lecturer_subject(lecturer_name), "INSTRUCTOR")] + [(s["subject_id"], "STUDENT") for s in class_students(class_code)]
        if local_student_subject(class_code):
            people.append((local_student_subject(class_code), "STUDENT"))
        done = set(receipt["members"].get(key, []))
        for subject, role in people:
            if subject in done:
                continue
            payload = {"actor_subject_id": subject, "role": role}
            admin.call("POST", f"/offerings/{offering}/members", json=admin.confirmed("member-create", offering, payload))
            done.add(subject)
            receipt["members"][key] = sorted(done)
            save(receipt)
    print(json.dumps({"term": 1, "courses": len(receipt["courses"]), "offerings": len(receipt["offerings"]),
                      "memberships": sum(len(v) for v in receipt["members"].values())}))


# ------------------------------------------------------------------------------------------------------- materials
def lecturer_for(code: str, class_code: str) -> Api:
    return lecturer_api(sem.section_instructor(code, class_code))


# -------------------------------------------------------------------------------------------------------- sessions
def all_sessions(api: Api, offering: str) -> list[dict]:
    value = api.call("GET", f"/offerings/{offering}/sessions", params={"limit": 100})
    if isinstance(value, dict) and (value.get("page") or {}).get("has_more"):
        raise RuntimeError(f"offering {offering} has more than 100 sessions")
    return items(value)


def sessions(_args) -> None:
    receipt = load_receipt()
    made = moved = ordered = 0
    for class_code, code, lecturer in sem.sections(sem.HK1):
        key = f"{code}/{class_code}"
        offering = receipt["offerings"][key]
        api = lecturer_api(lecturer)
        rows = meetings(code, class_code)
        # sessions an earlier run created for materials (on other dates) become the meeting their material belongs to
        for n in range(len(material_plan(code))):
            entry = receipt["materials"].get(f"{key}/{n}", {})
            if entry.get("session"):
                receipt["sessions"].setdefault(f"{key}/{material_meeting(code, class_code, n)}", entry["session"])
        current = {r["id"]: r for r in all_sessions(api, offering)}
        for i, row in enumerate(rows):
            skey = f"{key}/{i}"
            title, description = session_text(code, class_code, lecturer, i, row)
            if skey not in receipt["sessions"]:
                receipt["sessions"][skey] = api.call("POST", f"/offerings/{offering}/sessions", json={
                    "title": title, "description": description, "starts_at": row["starts_at"]})["id"]
                made += 1
                save(receipt)
                continue
            have = current.get(receipt["sessions"][skey])
            if have is None:
                raise RuntimeError(f"{skey}: session {receipt['sessions'][skey]} is not in offering {key}")
            at = have.get("starts_at")
            if (not at or datetime.fromisoformat(at.replace("Z", "+00:00")) != datetime.fromisoformat(row["starts_at"])
                    or have.get("title") != title or have.get("description") != description):
                api.call("PATCH", f"/sessions/{have['id']}", json={"title": title, "description": description,
                                                                   "starts_at": row["starts_at"], "revision": have["revision"]})
                moved += 1
        listed = all_sessions(api, offering)
        far = "9999-12-31T00:00:00+00:00"
        want = [r["id"] for r in sorted(listed, key=lambda r: (r.get("starts_at") or far, r["sequence_no"]))]
        if want != [r["id"] for r in sorted(listed, key=lambda r: r["sequence_no"])]:
            api.call("PUT", f"/offerings/{offering}/session-order", json={"session_ids": want})
            ordered += 1
        print(f"sessions {key}: {len(rows)}", flush=True)
    print(json.dumps({"sessions": len(receipt["sessions"]), "created": made, "moved": moved, "reordered_offerings": ordered}))


def wait_ready(api: Api, version_id: str, limit_s: int = 240) -> dict:
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        version = api.call("GET", f"/versions/{version_id}")
        version = version.get("version", version)
        state = version.get("processing_state")
        if state == "READY":
            return version
        if state in {"REJECTED", "FAILED", "QUARANTINED", "INFECTED"}:
            raise RuntimeError(f"version {version_id} ended in {state}")
        time.sleep(3)
    raise RuntimeError(f"version {version_id} not ready after {limit_s}s")


def materials(args) -> None:
    receipt = load_receipt()
    for class_code, code, lecturer in sem.sections(sem.HK1):
        key = f"{code}/{class_code}"
        offering = receipt["offerings"][key]
        api = lecturer_api(lecturer)
        for n, (index, material_title) in enumerate(material_plan(code)):
            mkey = f"{key}/{n}"
            entry = receipt["materials"].get(mkey, {})
            if entry.get("published"):
                continue
            if "session" not in entry:
                skey = f"{key}/{material_meeting(code, class_code, n)}"
                if skey not in receipt["sessions"]:
                    raise SystemExit("run the sessions step first")
                entry["session"] = receipt["sessions"][skey]
                receipt["materials"][mkey] = entry
                save(receipt)
            if "material" not in entry:
                entry["material"] = api.call("POST", f"/offerings/{offering}/materials", json={
                    "title": material_title, "description": "Tài liệu mô phỏng", "session_id": entry["session"]})["id"]
                save(receipt)
            for _ in range(2):
                if "version" not in entry:
                    upload_version(api, entry, code, index, mkey)
                    save(receipt)
                try:
                    wait_ready(api, entry["version"], 120)
                    break
                except RuntimeError:
                    # a version that ran out of automatic attempts never becomes ready; upload the file again
                    entry.setdefault("abandoned_versions", []).append(entry.pop("version"))
                    save(receipt)
            else:
                raise RuntimeError(f"{mkey}: no version became ready")
            preview = api.call("POST", f"/versions/{entry['version']}/publication-preview", json={"action": "publish"})
            api.call("POST", f"/versions/{entry['version']}/publish", json={k: preview[k] for k in ("preview_id", "confirmation_token")})
            entry["published"] = True
            save(receipt)
            print(f"published {mkey}", flush=True)
    print(json.dumps({"materials": len(receipt["materials"]),
                      "published": sum(1 for v in receipt["materials"].values() if v.get("published"))}))


def upload_version(api: Api, entry: dict, code: str, index: int | None, mkey: str) -> None:
    data = (PDF_DIR / pdf_name(code, index)).read_bytes()
    intent = api.call("POST", f"/materials/{entry['material']}/upload-intents", json={
        "filename": pdf_name(code, index), "byte_size": len(data), "content_type": "application/pdf"})
    sent = api.client.put(f"/v1/learning/upload-intents/{intent['id']}/content", content=data,
                          headers={"Content-Type": "application/pdf"})
    if sent.status_code != 200:
        raise RuntimeError(f"upload {mkey}: HTTP {sent.status_code} {sent.text[:200]}")
    entry["version"] = api.call("POST", f"/upload-intents/{intent['id']}/complete", json={})["id"]




# -------------------------------------------------------------------------------------------------------- activity
def activity(_args) -> None:
    receipt = load_receipt()
    rng = random.Random(1104)
    accounts, passwords = directory()
    by_subject = {a["subject_id"]: a for a in accounts.values()}
    done = receipt.setdefault("activity", {})
    sessions: dict[str, Api] = {}

    def as_student(account) -> Api:
        if account["username"] not in sessions:
            sessions[account["username"]] = Api(account["username"], passwords[account["username"]])
        return sessions[account["username"]]

    for key, offering in receipt["offerings"].items():
        code, class_code = key.split("/")
        students = [s for s in class_students(class_code)]
        versions = [(int(m.split("/")[-1]), v["version"]) for m, v in receipt["materials"].items()
                    if m.startswith(key + "/") and v.get("published")]
        for n, version in versions:
            for student in students:
                if rng.random() < 0.25:
                    continue  # not everyone has opened every file
                tag = f"read/{version}/{student['username']}"
                if tag in done:
                    continue
                api = as_student(student)
                pages = max(1, int(api.call("GET", f"/versions/{version}").get("page_count") or 1))
                page_no = rng.randint(1, pages)
                api.call("PUT", f"/me/reader-state/{version}", json={"page_no": page_no})
                if rng.random() < 0.3:
                    api.call("POST", "/me/bookmarks", json={"version_id": version, "page_no": page_no, "label": "Xem lại trước khi thi"})
                if rng.random() < 0.25:
                    api.call("POST", "/me/annotations", json={"version_id": version, "page_no": min(2, pages), "body": rng.choice([
                        "Phần này hay vào đề thi giữa kỳ.", "Cần hỏi lại ví dụ trên lớp.", "Đã hiểu, làm thêm bài tập cuối chương.",
                        "Ghi chú: so sánh với bài trước."])})
                done[tag] = True
                save(receipt)
        # Class questions with the lecturer's reply
        lecturer = lecturer_for(code, class_code)
        for index, question, reply in sem.LEARNING_QA.get(code, []):
            n = index + 1
            mkey = f"{key}/{n}"
            if mkey not in receipt["materials"] or not receipt["materials"][mkey].get("published"):
                continue
            tag = f"qa/{mkey}/{question[:30]}"
            if tag in done or not students:
                continue
            version = receipt["materials"][mkey]["version"]
            asker = as_student(students[(index + len(question)) % len(students)])
            created = asker.call("POST", f"/versions/{version}/questions", json={"page_no": 2, "body": question, "visibility": "CLASS"})
            question_id = created.get("id") or created.get("question", {}).get("id")
            revision = created.get("revision") or created.get("question", {}).get("revision", 1)
            answered = lecturer.call("POST", f"/questions/{question_id}/replies", json={"body": reply, "question_revision": revision})
            reply_id = answered.get("id") or answered.get("reply", {}).get("id")
            if reply_id and rng.random() < 0.6:
                lecturer.call("POST", f"/replies/{reply_id}/endorse", json={})
            done[tag] = True
            save(receipt)
    print(json.dumps({"activity_records": len(done)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, run in (("pdfs", pdfs), ("classes", classes), ("sessions", sessions), ("materials", materials), ("activity", activity)):
        sub.add_parser(name).set_defaults(run=run)
    parsed = parser.parse_args()
    parsed.run(parsed)
