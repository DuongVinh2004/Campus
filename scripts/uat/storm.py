"""Random work of many people at the same time on a throwaway copy of the local data, then the books are checked.

The generated cases ask one thing once; people do many things in an order nobody wrote down. Every person here takes a random step,
again and again: opens something seen before, or fills in a form with values that belong together because they came from one answer,
sometimes with one of them wrong. After it:
  no answer 5xx except from the knowledge store (no PostgreSQL here) and none slower than --slow seconds; every refusal is said in Vietnamese;
  no student was shown another student's code outside the lists of a class;
  the database is whole, and what the pages count is what the rows say (books()).

  python scripts/uat/storm.py --out <dir> [--minutes 3] [--seed 7] [--people 14] [--clock 2027-01-20T09:00:00+07:00]
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import json
import logging
import os
import random
import re
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/ci"), str(ROOT / "scripts/uat")]
from run_local import passwords  # noqa: E402
from sandbox import ADDRESS, LEARNING  # noqa: E402

from tests.journeys import bodies  # noqa: E402

STATE = ROOT / "infra/local/knowledge-platform-20261023"
PEOPLE = {**{f"sv.demo{n:02d}": "student" for n in (1, 2, 3, 5, 9, 11, 21)}, "gv.demo01": "lecturer", "gv.demo02": "lecturer", "gv.demo07": "lecturer", "gv.demo08": "head",
          "gv.demo09": "head", "nv.demo01": "officer", "nv.demo02": "officer", "qldt.demo01": "training", "qldt.demo02": "training", "bgh.demo01": "board", "qt.hoctap.demo": "sysadmin"}
WHY = ("Đã đối chiếu lại với bản giấy", "Ghi nhầm khi nhập", "Theo đề nghị của khoa", "Em phải nhập viện điều trị", "=HYPERLINK(\"x\")", "x", " ", "Lý do có dấu ' và \" và 100% _", "Ghi chú dài. " * 60)
# Not part of it: signing out and passwords (they end the round for that person), locks, and what waits for a model or a document store.
LEFT_OUT = re.compile(r"/session|logout|password|/lock|:reset|/v1/knowledge|/v1/learning|messages:stream|/oidc|features/|retention|erasure|/v1/conversations/.*stream|accounts")
ACTIONS = {
    "/v1/classes": {"attendance.save": "section_id meeting_key revision marks reason", "leave.create": "section_id meeting_keys reason", "leave.cancel": "id", "leave.decide": "id approve note"},
    "/v1/grades": {"grades.scheme": "course_code term_id components reason", "grades.save": "section_id revision marks standings", "grades.share": "section_id", "grades.submit": "section_id",
                   "grades.recognise": "section_id enrolment_id recognised reason", "grades.approve": "section_id", "grades.return": "section_id reason", "grades.publish": "section_id",
                   "grades.publish_many": "section_ids", "grades.due": "term_id due_on", "grades.change_propose": "section_id enrolment_id marks standing reason origin", "grades.change_withdraw": "id",
                   "grades.change_decide": "id approve note", "grades.change_apply": "id", "grades.appeal_assign": "ticket_code examiner_subject_id reason", "grades.appeal_keep": "ticket_code reason", "grades.appeal_change": "ticket_code marks reason", "grades.appeal_confirm": "id approve note"},
    "/v1/advising": {"advising.assign": "class_code subject_id reason", "advising.end": "class_code reason", "advising.contact": "class_code contact"},
    "/v1/assignments": {"assignment.save": "section_id title instructions component_key weight due_at", "assignment.cancel": "id reason", "assignment.submit": "assignment_id body file_ids",
                        "assignment.mark": "id revision marks", "assignment.return": "id revision"},
    "/v1/exam-lists": {"exam_list.build": "exam_ids reason", "exam_list.move": "exam_id student_code room_code reason", "exam_list.proctors": "exam_id revision proctors",
                       "exam_list.publish": "exam_ids", "exam_list.presence": "exam_id room_code revision absent reason"},
    "/v1/exam-lists/requests": {"exam_request.create": "exam_id reason", "exam_request.cancel": "id", "exam_request.decide": "id approve note"},
}
HOLDERS = {"student": ("leave.create", "leave.cancel", "assignment.submit", "exam_request.create", "exam_request.cancel"),
           "lecturer": ("attendance.save", "leave.decide", "grades.save", "grades.share", "grades.submit", "grades.change_propose", "grades.change_withdraw", "grades.appeal_keep", "grades.appeal_change", "advising.contact",
                        "assignment.save", "assignment.cancel", "assignment.mark", "assignment.return", "exam_list.presence"),
           "head": ("grades.scheme", "grades.approve", "grades.return", "grades.change_decide", "grades.appeal_assign"),
           "training": ("grades.scheme", "grades.recognise", "grades.publish", "grades.publish_many", "grades.due", "grades.change_apply", "grades.appeal_confirm", "advising.assign", "advising.end",
                        "exam_list.build", "exam_list.move", "exam_list.proctors", "exam_list.publish", "exam_list.presence", "exam_request.decide")}
HOLDERS["head"] += HOLDERS["lecturer"]


@contextlib.contextmanager
def school():
    """The deployed application on a copy of the local state, and the errors it logs."""
    import deployed_app
    deployed_app.write_accounts = lambda folder, tenant: None  # the accounts are the copied ones
    folder = ROOT / f".ci-evidence/storm-{os.getpid()}"
    folder.mkdir(parents=True)
    for item in STATE.iterdir():
        if item.suffix == ".sqlite3":
            with sqlite3.connect(f"file:{item.as_posix()}?mode=ro", uri=True) as source, sqlite3.connect(folder / item.name) as copy:
                source.backup(copy)
        elif item.suffix in (".json", ".key"):
            shutil.copy(item, folder / item.name)
        elif item.name in ("assignment-files", "ticket-attachments"):
            shutil.copytree(item, folder / item.name)
    shutil.copy(LEARNING / "identity.json", folder / "learning-identity.json")
    index = sorted((ROOT / "data/rag_v2_index").glob("*/manifest.json"))
    if index:
        os.environ.setdefault("CAMPUS247_RAG_V2_INDEX", str(index[-1].parent))
    app = deployed_app.assemble(folder)
    if os.environ.get("CAMPUS_AUDIT_CLOCK"):  # another day of the term: after the exams the marks and the seats can be written
        sys.path.insert(0, str(ROOT / "scripts/qa/audit_20261217"))
        import shift_clock_plugin as clock
        clock._patch_loaded()
        globals()["datetime"] = clock.ShiftedDatetime
    from campus247.presentation.middleware import abuse_limits
    abuse_limits.InMemoryRateLimiterStore.check_and_increment = lambda self, key, max_requests, window_seconds: (True, max_requests, 0)
    try:
        yield app, folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class Memory:
    """What the answers said: whole records, so that values used together belong together, and every value by its name."""

    def __init__(self):
        self.records, self.values, self.lock = collections.deque(maxlen=6000), collections.defaultdict(lambda: collections.deque(maxlen=300)), threading.Lock()

    def learn(self, path: str, value, above=None) -> None:
        if isinstance(value, dict):
            flat = {**{k: v for k, v in (above or {}).items() if k.endswith(("_id", "_key", "code"))}, **{k: v for k, v in value.items() if isinstance(v, (str, int, float, bool)) and len(str(v)) < 200}}
            with self.lock:
                if len(flat) > 1:
                    self.records.append((path, flat))
                for name, v in flat.items():
                    self.values[name].append(v)
            for v in value.values():
                self.learn(path, v, flat)
        elif isinstance(value, list):
            for v in value[:25]:
                self.learn(path, v, above)

    def record(self, rng, *names) -> dict:
        """A record that has most of these names."""
        with self.lock:
            some = rng.sample(self.records, min(40, len(self.records)))
        return max((flat for _, flat in some), key=lambda flat: sum(n in flat for n in names) + rng.random() / 2, default={})

    def value(self, rng, name, default=None):
        with self.lock:
            seen = list(self.values.get(name, ()))
        return rng.choice(seen) if seen else default


class Person:
    def __init__(self, storm, name: str, seed: int):
        from fastapi.testclient import TestClient
        self.storm, self.name, self.role, self.rng = storm, name, PEOPLE[name], random.Random(f"{seed}-{name}")
        self.client = TestClient(storm.app, base_url=ADDRESS, headers={"Origin": ADDRESS}, raise_server_exceptions=False)
        answer = self.client.post("/v1/knowledge/platform/session", json={"username": name, "password": passwords()[name]})
        if answer.status_code != 200:
            raise RuntimeError(f"{name} cannot sign in: {answer.status_code} {answer.text[:200]}")
        self.memory, self.previews = Memory(), []

    def call(self, method, path, template=None, **kw):
        kw.setdefault("headers", {"Idempotency-Key": uuid.uuid4().hex} if method != "GET" else {})
        started = time.perf_counter()
        answer = self.client.request(method, path, **kw)
        self.storm.note(self, method, path, template or path, kw, answer, time.perf_counter() - started)
        if answer.status_code < 300 and "json" in answer.headers.get("content-type", ""):
            self.memory.learn(template or path, answer.json())
        return answer

    # -- the steps
    def look(self):
        path, operation = self.rng.choice(self.storm.reads[self.role])
        record = self.memory.record(self.rng, *re.findall(r"{(\w+)}", path))
        address = re.sub(r"{(\w+)}", lambda m: str(self.fill(m[1], {}, record)).replace("/", "%2F")[:120], path)
        query = {p["name"]: self.fill(p["name"], p["schema"], record) for p in operation.get("parameters", [])
                 if p["in"] == "query" and (p.get("required") or self.rng.random() < 0.25)}
        self.call("GET", address, path, params={k: v for k, v in query.items() if not isinstance(v, (list, dict))})

    def write(self):
        path, method, operation = self.rng.choice(self.storm.writes[self.role])
        shared = self.storm.document["components"]["schemas"]
        address, request = bodies.fitting(self.storm.document, path, method)
        record = self.memory.record(self.rng, *re.findall(r"{(\w+)}", path), *(request.get("json") or {}))
        address = re.sub(r"{(\w+)}", lambda m: str(self.fill(m[1], {}, record)).replace("/", "%2F")[:120], path)
        if isinstance(request.get("json"), dict):
            schema = operation["requestBody"]["content"]["application/json"]["schema"]
            schema = shared[schema["$ref"].rsplit("/", 1)[1]] if "$ref" in schema else schema
            for name, field in (schema.get("properties") or {}).items():
                if name in request["json"] or self.rng.random() < 0.4:
                    got = self.fill(name, field, record)
                    if got is not None:
                        request["json"][name] = got
        request["headers"] = {"Idempotency-Key": uuid.uuid4().hex}
        answer = self.call(method.upper(), address, path, **request)
        if self.rng.random() < 0.06:  # the button pressed twice
            again = self.call(method.upper(), address, path, **request)
            if answer.status_code < 300 and again.status_code >= 500:
                self.storm.fault("repeat", self, path, again.text[:300])

    def act(self):
        """A step of the study records: seen before it is confirmed."""
        mine = HOLDERS.get(self.role) or HOLDERS["student"]
        if self.rng.random() < 0.05:
            mine = [a for some in HOLDERS.values() for a in some]
        action = self.rng.choice(mine)
        area = next(a for a, names in ACTIONS.items() if action in names)
        names = ACTIONS[area][action].split()
        record = self.memory.record(self.rng, *names, *(["exam_id", "seats"] if "exam" in action else ["section_id"]))
        payload = self.true(action) if self.rng.random() < 0.8 else None
        if payload is None:
            payload = {n: self.fill(n, {}, record, action) for n in names if n not in ("reason", "note", "approve") or self.rng.random() < 0.9}
        elif self.rng.random() < 0.15:
            spoilt = self.rng.choice(names)
            payload[spoilt] = self.fill(spoilt, {}, record, action)
        seen = self.call("POST", f"{area}/previews", json={"action": action, "payload": payload})
        if seen.status_code == 200 and seen.json().get("preview_id"):
            self.previews.append((area, action, seen.json()["preview_id"]))
        if self.previews and self.rng.random() < 0.85:
            area, action, preview = self.previews.pop(self.rng.randrange(len(self.previews)) if self.rng.random() < 0.2 else -1)
            key = {"Idempotency-Key": uuid.uuid4().hex}
            done = self.call("POST", f"{area}/previews/{preview}:confirm", f"{area}/previews/{{preview_id}}:confirm", json={}, headers=key)
            self.storm.done[action if done.status_code == 200 else f"{action} refused"] += 1
            if self.rng.random() < 0.1:
                self.call("POST", f"{area}/previews/{preview}:confirm", f"{area}/previews/{{preview_id}}:confirm", json={}, headers=key)

    def true(self, action) -> dict | None:
        """What a person would send who has the page open now, or None when there is nothing to do."""
        rng, got = self.rng, lambda path: self.call("GET", path, re.sub(r"[0-9a-f-]{36}(:W\d+)?", "{id}", path)).json()
        some = lambda rows: rng.choice(rows) if rows else None  # noqa: E731
        why = {"reason": rng.choice(WHY[:4])}
        mine = [x for x in got("/v1/classes").get("items", []) if x["relation"] in ("TEACHES", "STUDIES")]
        if action.startswith(("attendance", "leave")):
            if action in ("leave.cancel", "leave.decide"):
                row = some([x for x in got("/v1/classes/leave-requests").get("items", []) if x["status"] == "PENDING"])
                return row and {"id": row["id"], **({"approve": rng.random() < 0.7, "note": "Đã xem"} if action == "leave.decide" else {})}
            if not (section := some(mine)):
                return None
            now, lessons = datetime.now().astimezone(), got(f"/v1/classes/{section['id']}/sessions").get("items", [])
            ahead = lambda x: datetime.fromisoformat(x["starts_at"]) > now  # noqa: E731
            lesson = some([x for x in lessons if not x["cancelled"] and ahead(x) == (action == "leave.create")])
            if lesson is None:
                return None
            if action == "leave.create":
                return {"section_id": section["id"], "meeting_keys": [lesson["key"]], **why}
            sheet = got(f"/v1/classes/{section['id']}/sessions/{lesson['key']}/attendance")
            rows = got(f"/v1/classes/{section['id']}/students").get("items", [])
            return {"section_id": section["id"], "meeting_key": lesson["key"], "revision": sheet.get("revision", 0), **why, "marks": [
                {"enrolment_id": x["enrolment_id"], "state": (state := rng.choice(("PRESENT", "PRESENT", "UNEXCUSED", "EXCUSED", "LATE"))), **({"minutes_missed": rng.choice((5, 20, 45))} if state == "LATE" else {})} for x in rows]}
        if action.startswith("grades"):
            queue = got("/v1/grades/queue") if self.role in ("head", "training") else {}
            if action == "grades.due":
                return {"term_id": queue["term_id"], "due_on": (datetime.now() + timedelta(days=rng.randint(5, 60))).date().isoformat()} if queue.get("term_id") else None
            if action in ("grades.approve", "grades.return", "grades.publish", "grades.publish_many"):
                row = some(queue.get("to_publish" if "publish" in action else "to_approve", []))
                return row and ({"section_ids": [row["id"]]} if action == "grades.publish_many" else {"section_id": row["id"], **(why if action == "grades.return" else {})})
            if action in ("grades.change_decide", "grades.change_apply"):
                row = some(queue.get("changes", []))
                return row and {"id": row["id"], **({"approve": rng.random() < 0.7, "note": "Đã đối chiếu bài thi"} if "decide" in action else {})}
            if action.startswith("grades.appeal"):
                right = {"grades.appeal_assign": "can_assign", "grades.appeal_confirm": "can_confirm"}.get(action, "can_answer")
                row = some([x for x in got("/v1/grades/appeals").get("items", []) if x[right]])
                if row and action in ("grades.appeal_assign", "grades.appeal_change"):
                    whom = some(row["candidates"])
                    return {"ticket_code": row["ticket_code"], **why, **({"marks": [{"component_key": x["key"], "value": rng.choice(("7", "8,5", "9"))} for x in row["exam"]]} if "change" in action
                                                                        else {"examiner_subject_id": whom["subject_id"] if whom else ""})}
                return row and ({"ticket_code": row["ticket_code"], **why} if "keep" in action else {"id": (row.get("answer") or {}).get("id") or row.get("id"), "approve": rng.random() < 0.7, "note": "Đã xem"})
            section = some([x for x in mine if x["relation"] == "TEACHES"] or [{"id": x["id"]} for x in queue.get("progress", [])])
            if section is None or action == "grades.change_withdraw":
                return None
            book = got(f"/v1/grades/sections/{section['id']}")
            rows, parts = book.get("items", []), [x["key"] for x in (book.get("scheme") or {}).get("components", [])]
            if action == "grades.scheme":
                return {"course_code": book.get("section", {}).get("course_code"), "term_id": queue.get("term_id"), "components": self.fill("components", {}, {}), **why}
            if action in ("grades.share", "grades.submit"):
                return {"section_id": section["id"]}
            if not rows or not parts:
                return None
            if action == "grades.save":
                return {"section_id": section["id"], "revision": book.get("revision", 0), "standings": [], "marks": [{"enrolment_id": x["enrolment_id"], "component_key": k, "value": rng.choice(("0", "4", "5.5", "7", "8.5", "10"))} for x in rows for k in parts]}
            row = rng.choice(rows)
            if action == "grades.recognise":
                return {"section_id": section["id"], "enrolment_id": row["enrolment_id"], "recognised": rng.random() < 0.7, **why}
            return {"section_id": section["id"], "enrolment_id": row["enrolment_id"], "origin": "ERROR", **why, "marks": [{"component_key": rng.choice(parts), "value": rng.choice(("3", "6.5", "9"))}]}
        if action.startswith("assignment"):
            tasks = got("/v1/assignments").get("items", [])
            if action == "assignment.save":
                section = some([x for x in mine if x["relation"] == "TEACHES"])
                return section and {"section_id": section["id"], "title": f"Bài tập {rng.randint(1, 99)}", "instructions": "Làm câu 1 và 2.", "component_key": "QT", "weight": rng.choice((1, 2)),
                                    "due_at": (datetime.now().astimezone() + timedelta(days=rng.randint(1, 20))).isoformat(timespec="seconds")}
            task = some([x for x in tasks if x["status"] == "OPEN"])
            if task is None:
                return None
            if action == "assignment.submit":
                return {"assignment_id": task["id"], "body": f"Bài làm của em, lần {rng.randint(1, 9)}", "file_ids": []}
            if action == "assignment.cancel":
                return {"id": task["id"], **why}
            work = got(f"/v1/assignments/{task['id']}/submissions")
            rows = work.get("items", [])
            return {"id": task["id"], "revision": work.get("revision", task["revision"])} | ({"marks": [{"student_code": x["student_code"], "value": rng.choice(("4", "7.5", "10")), "feedback": "Đạt"} for x in rows]} if action == "assignment.mark" else {})
        if action.startswith("exam_request"):
            asked = got("/v1/exam-lists/requests")
            if action == "exam_request.create":
                row = some(asked.get("can_ask", []))
                return row and {"exam_id": row["exam_id"], **why}
            row = some([x for x in asked.get("items", []) if x["status"] in ("PENDING", "APPROVED")])
            return row and {"id": row["id"], **({"approve": rng.random() < 0.7, "note": "Đã xem giấy tờ"} if "decide" in action else {})}
        if action.startswith("exam_list"):
            exam = some(got("/v1/exam-lists").get("items", []))
            if exam is None:
                return None
            if action in ("exam_list.build", "exam_list.publish"):
                return {"exam_ids": [exam["exam_id"]], **(why if "build" in action else {})}
            sheet = got(f"/v1/exam-lists/{exam['exam_id']}")
            rooms = [x for x in sheet.get("rooms", []) if isinstance(x, dict) and x.get("room_code")]
            room = some(rooms)
            if room is None:
                return None
            seats = room.get("items") or []
            if action == "exam_list.proctors":
                return {"exam_id": exam["exam_id"], "revision": sheet.get("revision", 0), "proctors": [{"subject_id": self.storm.lecturer(rng), "room_code": x["room_code"], "duty": "CHIEF"} for x in rooms]}
            if action == "exam_list.presence":
                return {"exam_id": exam["exam_id"], "room_code": room["room_code"], "revision": room.get("revision", 0), "absent": [{"student_code": x["student_code"]} for x in seats if rng.random() < 0.2], **why}
            return seats and {"exam_id": exam["exam_id"], "student_code": rng.choice(seats)["student_code"], "room_code": rng.choice(rooms)["room_code"], **why} or None
        home = some(got("/v1/advising/classes").get("items", []))
        if home is None:
            return None
        return {"class_code": home["class_code"], **({"contact": "Thứ Tư 14:00, phòng A1-301"} if action == "advising.contact" else {**why, **({"subject_id": self.storm.lecturer(rng)} if action == "advising.assign" else {})})}

    def fill(self, name, schema, record, action=""):
        rng, section = self.rng, record.get("section_id") or record.get("id")
        if rng.random() < 0.03:
            return rng.choice((None, "", "khong-co", -1, 10**9, [], "2027-02-30", str(uuid.uuid4())))
        if name in ("reason", "note", "comment", "body", "instructions", "contact", "message", "content", "description"):
            return rng.choice(WHY)
        if name in ("approve", "recognised"):
            return rng.random() < 0.7
        if name == "marks" and action == "attendance.save":
            return [{"enrolment_id": self.enrolled(section), "state": s, **({"minutes_missed": rng.choice((5, 20, 45, 400))} if s in ("LATE", "LEFT_EARLY") else {})}
                    for s in rng.choices(("PRESENT", "UNEXCUSED", "EXCUSED", "LATE"), k=rng.randint(1, 4))]
        if name == "marks" and action == "assignment.mark":
            return [{"student_code": self.memory.value(rng, "student_code", "x"), "value": self.mark(), "feedback": rng.choice(("", *WHY))}]
        if name == "marks":
            return [{**({} if "change" in action else {"enrolment_id": self.enrolled(section)}), "component_key": self.memory.value(rng, "key", "QT"), "value": self.mark()} for _ in range(rng.randint(1, 5))]
        if name == "standings":
            return [{"enrolment_id": self.enrolled(section), "standing": rng.choice(("ABSENT", "BANNED", "DEFERRED", "NORMAL"))}] if rng.random() < 0.15 else []
        if name == "components":
            share = rng.choice((30, 40, 50, 100))
            return [{"key": "QT", "label": "Điểm quá trình", "kind": "PROCESS", "weight_pct": share}, {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 100 - share, "exam_form": "WRITTEN"}]
        if name == "meeting_keys":
            return [self.memory.value(rng, "meeting_key", "x") for _ in range(rng.randint(1, 2))]
        if name in ("exam_ids", "section_ids"):
            return [record.get(name[:-1]) or self.memory.value(rng, name[:-1], "x") for _ in range(rng.randint(1, 2))]
        if name == "proctors":
            return [{"subject_id": self.storm.lecturer(rng), "room_code": self.memory.value(rng, "room_code", "H1-101"), "duty": "CHIEF"}]
        if name == "absent":
            return [{"student_code": self.memory.value(rng, "student_code", "x")}] if rng.random() < 0.5 else []
        if name in ("file_ids", "cc"):
            return []
        if name == "origin":
            return "ERROR"
        if name in ("due_on", "due_at", "expires_at", "starts_at", "ends_at", "effective_from", "date", "from", "to", "from_date", "to_date", "start", "end"):
            when = datetime.now().astimezone() + timedelta(days=rng.randint(-20, 60), hours=rng.randint(0, 12))
            return when.date().isoformat() if name in ("due_on", "date", "from_date", "to_date") or schema.get("format") == "date" else when.isoformat(timespec="seconds")
        if name == "revision":
            return record.get("revision", 0) if rng.random() < 0.8 else rng.randint(0, 3)
        if name in record and record[name] is not None and rng.random() < 0.8:
            return record[name]
        if name.endswith("_id") and "id" in record and rng.random() < 0.5:
            return record["id"]
        known = self.memory.value(rng, name)
        if known is not None:
            return known
        try:
            return bodies.example(schema or {"type": "string"}, self.storm.document["components"]["schemas"])
        except (KeyError, StopIteration, TypeError):
            return "a"

    def enrolled(self, section):
        here = [flat["enrolment_id"] for _, flat in list(self.memory.records) if flat.get("section_id") == section and flat.get("enrolment_id")]
        return self.rng.choice(here) if here else self.memory.value(self.rng, "enrolment_id", "x")

    def mark(self):
        return self.rng.choice(("0", "4", "5.5", "7", "8.25", "10", "10.5", "-1", "7,5", "", "chín"))

    def live(self, until: float) -> None:
        for path in ("/v1/classes", "/v1/grades/me", "/v1/grades/queue", "/v1/exam-lists", "/v1/exam-lists/me", "/v1/exam-lists/requests", "/v1/tickets", "/v1/staff/tickets", "/v1/rooms", "/v1/advising/classes", "/v1/assignments"):
            self.call("GET", path)
        self.wander()
        while time.monotonic() < until:
            step = self.rng.choices((self.look, self.write, self.act, self.wander), (4, 2, 4 if self.role in HOLDERS else 0, 1))[0]
            try:
                step()
            except Exception as error:  # noqa: BLE001 -- a fault of this tool must not end the person's round unseen
                self.storm.fault("tool", self, step.__name__, repr(error)[:300])

    def wander(self):
        """One class of mine with everything in it, so that the next steps have true material."""
        section = self.memory.value(self.rng, "section_id")
        if section:
            for tail in ("", "/students", "/sessions", "/attendance", "/attendance/me"):
                self.call("GET", f"/v1/classes/{section}{tail}", "/v1/classes/{section_id}" + tail)
            for path in (f"/v1/grades/sections/{section}", f"/v1/assignments?section_id={section}"):
                self.call("GET", path, "/v1/grades/sections/{section_id}" if "grades" in path else "/v1/assignments")
        exam = self.memory.value(self.rng, "exam_id")
        if exam:
            self.call("GET", f"/v1/exam-lists/{exam}", "/v1/exam-lists/{exam_id}")


class Storm:
    def __init__(self, app, slow: float):
        self.app, self.slow, self.document = app, slow, app.openapi()
        self.faults, self.done, self.statuses, self.steps, self.log, self.lock = [], collections.Counter(), collections.Counter(), collections.deque(maxlen=40000), [], threading.Lock()
        self.reads, self.writes = collections.defaultdict(list), collections.defaultdict(list)
        import rights
        for path, operations in self.document["paths"].items():
            for method, operation in operations.items():
                if LEFT_OUT.search(path) or method not in ("get", "post", "put", "patch", "delete") or ":confirm" in path or path.endswith("/previews"):
                    continue
                for role in set(PEOPLE.values()):
                    if rights.expected(method, path, role) == "allow":
                        (self.reads[role].append((path, operation)) if method == "get" else self.writes[role].append((path, method, operation)))
        self.codes = {}

    def lecturer(self, rng):
        return rng.choice([p["subject_id"] for p in self.people if p["role"] == "LECTURER"])

    def fault(self, kind, person, where, got):
        with self.lock:
            self.faults.append({"kind": kind, "who": person.name, "where": where, "got": got})

    def note(self, person, method, path, template, request, answer, seconds):
        with self.lock:
            self.statuses[answer.status_code] += 1
            self.steps.append({"who": person.name, "do": f"{method} {path}", "body": request.get("json"), "status": answer.status_code})
        text = answer.text if "json" in answer.headers.get("content-type", "") else ""
        what = f"{method} {template}"
        if answer.status_code >= 500 and not (answer.status_code == 503 and re.search(r"KNOWLEDGE|DATABASE|DEPENDENCY|_UNAVAILABLE|NOT_CONFIGURED|SCAN", text)):
            self.fault("5xx", person, what, {"status": answer.status_code, "body": request.get("json"), "path": path, "query": request.get("params"), "text": text[:300]})
        if seconds > self.slow:
            self.fault("slow", person, what, f"{seconds:.1f} s {path}")
        if 400 <= answer.status_code < 500:
            detail = str((answer.json() if text else {}).get("detail", ""))
            if not re.search(r"[À-ỹ]", detail):
                self.fault("words", person, what, {"status": answer.status_code, "text": text[:300], "body": request.get("json")})
            if re.search(r"Traceback|sqlite3|psycopg|asyncpg|\.py\b|<class|NoneType", text):
                self.fault("inside", person, what, text[:300])
        if person.role == "student" and answer.status_code < 300 and not template.endswith("/students"):
            others = {code for code in re.findall(r"\b\d{7}\b", text) if self.codes.get(code) not in (None, person.name)}
            if others:
                self.fault("privacy", person, what, {"others": sorted(others)[:5], "path": path})


def books(folder: Path) -> list[str]:
    """What must be true of the rows whatever people did."""
    wrong = []
    with sqlite3.connect(folder / "campus-ops.sqlite3") as c:
        c.row_factory = sqlite3.Row

        def none(title, sql):
            rows = [dict(r) for r in c.execute(sql).fetchmany(5)]
            if rows:
                wrong.append(f"{title}: {json.dumps(rows, ensure_ascii=False, default=str)[:500]}")
        none("the file is damaged", "SELECT * FROM pragma_integrity_check WHERE integrity_check <> 'ok'")
        none("a reference to nothing", "SELECT * FROM pragma_foreign_key_check")
        none("two marks of one student in one attendance sheet", "SELECT sheet_id, enrolment_id, count(*) n FROM rec_attendance_marks GROUP BY 1, 2 HAVING n > 1")
        none("a student twice in a class", "SELECT section_id, student_code, count(*) n FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL GROUP BY 1, 2 HAVING n > 1")
        none("a free seat while somebody waits for it", """SELECT w.section_id, count(*) n FROM trn_waitlist w JOIN trn_sections s ON s.id = w.section_id WHERE w.status = 'WAITING' AND s.status = 'OPEN' AND s.capacity >
                                                                 (SELECT count(*) FROM trn_enrolments e WHERE e.section_id = s.id AND e.status = 'ACTIVE' AND e.deleted_at IS NULL) GROUP BY 1""")
        none("two seats of one student in one exam", "SELECT list_id, student_code, count(*) n FROM rec_exam_seats GROUP BY 1, 2 HAVING n > 1")
        none("one number for two students of an exam", "SELECT list_id, candidate_no, count(*) n FROM rec_exam_seats WHERE candidate_no IS NOT NULL GROUP BY 1, 2 HAVING n > 1")
        none("two open requests of a student for one exam", "SELECT exam_id, student_code, count(*) n FROM rec_exam_requests WHERE status IN ('PENDING','APPROVED') GROUP BY 1, 2 HAVING n > 1")
        none("two grade sheets of a class", "SELECT section_id, count(*) n FROM rec_grade_sheets GROUP BY 1 HAVING n > 1")
        none("two results in force of one student in a class", "SELECT sheet_id, enrolment_id, count(*) n FROM rec_results WHERE superseded_by IS NULL GROUP BY 1, 2 HAVING n > 1")
        none("two marks of one part", "SELECT sheet_id, enrolment_id, component_key, count(*) n FROM rec_scores GROUP BY 1, 2, 3 HAVING n > 1")
        none("a mark outside 0 to 10", "SELECT id, score_x10 FROM rec_scores WHERE score_x10 NOT BETWEEN 0 AND 100")
        none("published marks without a result for everybody", """SELECT s.section_id, count(e.id) n FROM rec_grade_sheets s JOIN trn_enrolments e ON e.section_id = s.section_id AND e.status = 'ACTIVE' AND e.deleted_at IS NULL
                                                                   WHERE s.status = 'PUBLISHED' AND NOT EXISTS (SELECT 1 FROM rec_results r WHERE r.sheet_id = s.id AND r.student_code = e.student_code) GROUP BY 1""")
        none("two bookings of a room at one time", """SELECT a.id, b.id AS other FROM ops_room_bookings a JOIN ops_room_bookings b ON a.room_id = b.room_id AND a.id < b.id AND a.starts_at < b.ends_at AND b.starts_at < a.ends_at
                                                       WHERE a.status = 'CONFIRMED' AND b.status = 'CONFIRMED' AND a.ends_at > strftime('%Y-%m-%dT%H:%M:%S','now')""")
        none("a case without its history", "SELECT id, code FROM ops_tickets t WHERE NOT EXISTS (SELECT 1 FROM ops_ticket_events e WHERE e.ticket_id = t.id)")
        none("two cases with one code", "SELECT code, count(*) n FROM ops_tickets GROUP BY 1 HAVING n > 1")
        none("a rating of a case without a result", "SELECT r.ticket_id, t.status FROM ops_ticket_ratings r JOIN ops_tickets t ON t.id = r.ticket_id WHERE t.status NOT IN ('RESOLVED','REJECTED','CANCELLED') OR r.score NOT BETWEEN 1 AND 5")
        none("more than one adviser of a class", "SELECT class_code, count(*) n FROM rec_advisors WHERE ended_at IS NULL GROUP BY 1 HAVING n > 1")
    return wrong


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--minutes", type=float, default=3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--people", type=int, default=len(PEOPLE))
    parser.add_argument("--clock", help="the moment the application believes it is, e.g. 2027-01-20T09:00:00+07:00")
    parser.add_argument("--slow", type=float, default=8)
    args = parser.parse_args()
    if args.clock:
        os.environ["CAMPUS_AUDIT_CLOCK"] = args.clock
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    traces: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record):
            if record.exc_info:
                traces.append(self.format(record)[-1800:])
    logging.getLogger().addHandler(Keep(level=logging.WARNING))
    with school() as (app, folder):
        storm = Storm(app, args.slow)
        directory = json.loads((folder / "campus-directory.json").read_text(encoding="utf-8"))["accounts"]
        storm.people = [a for a in directory if a.get("subject_id")] or [{**a, "subject_id": a.get("id")} for a in directory]
        storm.codes = {a["student_code"]: a["username"] for a in directory if a.get("student_code")}
        people = [Person(storm, name, args.seed) for name in list(PEOPLE)[:args.people]]
        before = books(folder)
        until = time.monotonic() + args.minutes * 60
        threads = [threading.Thread(target=person.live, args=(until,), daemon=True) for person in people]
        for t in threads:
            t.start()
        for t in threads:
            t.join(args.minutes * 60 + 60)
        stuck = [p.name for p, t in zip(people, threads) if t.is_alive()]
        after = [x for x in books(folder) if x not in before]
        grouped = collections.Counter((f["kind"], f["where"]) for f in storm.faults)
        report = {"seed": args.seed, "answers": sum(storm.statuses.values()), "statuses": dict(sorted(storm.statuses.items())), "confirmed": dict(storm.done.most_common()), "stuck": stuck,
                  "books_before": before, "books": after, "faults": [{"kind": k, "where": w, "times": n, "example": next(f for f in storm.faults if (f["kind"], f["where"]) == (k, w))} for (k, w), n in grouped.most_common()],
                  "traces": [t for i, t in enumerate(traces) if t not in traces[:i]][:20]}
        (out / f"storm-{args.seed}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        with (out / f"storm-{args.seed}-steps.jsonl").open("w", encoding="utf-8") as f:
            f.writelines(json.dumps(s, ensure_ascii=False, default=str) + "\n" for s in storm.steps)
    print(json.dumps({k: report[k] for k in ("answers", "statuses", "confirmed", "stuck", "books")}, ensure_ascii=False)[:3000])
    for f in report["faults"][:40]:
        print(f["times"], f["kind"], f["where"], json.dumps(f["example"]["got"], ensure_ascii=False, default=str)[:260])
    return 1 if storm.faults or after or stuck else 0


if __name__ == "__main__":
    raise SystemExit(main())
