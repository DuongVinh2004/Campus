"""Mixed-use load test: N signed-in people use the whole product at once, in the proportions of the load plan.

  python scripts/qa/load_mixed.py --base https://campus247.duckdns.org --accounts infra/local/loadtest/accounts.json \
      --users 100 --duration 600 --ramp 120 --out evals/results/cloud-load-<date>/mixed-100.json [--chat] [--writes]
  python scripts/qa/load_mixed.py ... --burst login --users 300 --burst-seconds 120

Plan: docs/LOAD_CAPACITY_PLAN_20261216.md (section 2). Every virtual person signs in with an account of their own
(seed_load_accounts.py makes them, on a staging copy only), so the per-account limits stay as they are in production.

Groups (students 90 %, staff 10 %): chat 40 %, learning 25 %, browse 20 %, write 5 % of all people; officers and
lecturers 10 %. Each person repeats an action of their group, then thinks for the group's pause.

Cost guards: chat runs only with --chat, and only against a runtime started with the fake provider (the staging copy
has no provider key at all). Writes run only with --writes; what they create is cancelled or deleted straight away.

Output: per action count, errors, statuses, p50/p95/p99 and per-30-s throughput; per group; the run settings.
"""
from __future__ import annotations

import argparse
import asyncio
import codecs
import json
import sys
import random
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ICT = timezone(timedelta(hours=7))
LEARNING = {"X-Campus-Request": "learning"}
TAG = "[ĐO TẢI]"
QUESTIONS = [  # ordinary academic questions; the fake provider answers them without a paid call
    "Điều kiện để được xét học bổng khuyến khích học tập là gì?", "Sinh viên nghỉ học quá bao nhiêu phần trăm thì bị cấm thi?",
    "Thủ tục xin giấy xác nhận sinh viên như thế nào?", "Học phí một tín chỉ năm nay là bao nhiêu?",
    "Khi nào thì sinh viên bị cảnh báo học tập?", "Cách tính điểm trung bình tích lũy?", "Làm sao để đăng ký học lại một học phần?",
    "Sinh viên được bảo lưu kết quả học tập tối đa bao lâu?", "Điều kiện tốt nghiệp gồm những gì?",
    "Thời hạn nộp đơn phúc khảo bài thi là bao lâu?", "Chuẩn đầu ra tiếng Anh của trường là gì?", "Xin miễn giảm học phí cần giấy tờ gì?",
]
# The API keeps the vector of a question it has seen, so twelve questions asked over and over never reach the model server.
# --distinct-questions wraps them the way people write, in words that do not change what is asked: 12 x 24 x 24 = 6912 texts.
OPENINGS = [
    "", "Cho em hỏi: ", "Cho mình hỏi: ", "Em chào thầy cô, ", "Dạ cho em hỏi với ạ: ", "Trợ lý ơi, ", "Em muốn hỏi: ", "Mình đang cần biết: ",
    "Bạn ơi cho mình hỏi: ", "Em xin phép hỏi: ", "Nhờ trợ lý giải đáp giúp em: ", "Em có thắc mắc: ", "Cho em hỏi chút ạ: ",
    "Em cần tìm hiểu: ", "Giúp em với: ", "Em chưa rõ chỗ này: ", "Mình muốn hỏi lại: ", "Thầy cô cho em hỏi: ", "Em đọc sổ tay chưa hiểu: ",
    "Bạn em nhờ hỏi: ", "Phiền trợ lý trả lời giúp: ", "Em hỏi thật nhanh: ", "Hỏi giúp cả nhóm em: ", "Em muốn chắc chắn hơn: "]
CLOSINGS = [
    "", " Em cảm ơn ạ.", " Cảm ơn nhiều.", " Mong được giải đáp.", " Trả lời ngắn gọn giúp em nhé.", " Nói rõ giúp em với.", " Em đang cần gấp.",
    " Em xin cảm ơn thầy cô.", " Giải thích dễ hiểu giúp mình.", " Cho em xin nguồn luôn ạ.", " Em chưa tìm thấy trên trang trường.",
    " Mình cảm ơn trước.", " Trả lời giúp em với ạ.", " Em hỏi để chuẩn bị trước.", " Nêu các ý chính thôi ạ.", " Em sợ hiểu nhầm.",
    " Nếu có quy định thì chỉ giúp em.", " Em cần biết trong hôm nay.", " Bạn cùng phòng em cũng hỏi câu này.", " Em ghi lại để nhớ.",
    " Mình hỏi cho chắc.", " Dạ em cảm ơn nhiều ạ.", " Em mới vào trường nên chưa rõ.", " Chỉ cần câu trả lời chính thôi."]
GROUP_WEIGHTS = {"chat": 40, "learning": 25, "browse": 20, "write": 5}  # students; staff are the other 10 %
THINK = {"chat": (45, 90), "learning": (10, 30), "browse": (5, 15), "write": (20, 40), "staff": (5, 20)}


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))], 3)


def final_status(stream: str) -> str | None:
    """How the assistant ended the turn ("answered", "refused"...), from the stream's last event; None when it never came."""
    event = stream.rfind("event: message.completed")
    data = stream.find("data:", event) if event >= 0 else -1
    if data < 0:
        return None
    try:
        return json.loads(stream[data + 5:].split("\n", 1)[0]).get("status")
    except ValueError:
        return None


def ask(rng: random.Random, distinct: bool) -> str:
    question = rng.choice(QUESTIONS)
    return rng.choice(OPENINGS) + question + rng.choice(CLOSINGS) if distinct else question


class Recorder:
    def __init__(self, started: float):
        self.started, self.rows = started, []

    def add(self, group: str, action: str, seconds: float, status: int | str, ok: bool, **extra) -> None:
        self.rows.append({"t": round(time.perf_counter() - self.started, 2), "group": group, "action": action,
                          "s": round(seconds, 4), "status": status, "ok": ok, **extra})

    def summary(self) -> dict:
        by_action, by_group, buckets = defaultdict(list), defaultdict(list), defaultdict(list)
        for row in self.rows:
            by_action[row["action"]].append(row)
            by_group[row["group"]].append(row)
            buckets[int(row["t"] // 30) * 30].append(row)

        def stats(rows):
            seconds = [r["s"] for r in rows]
            return {"count": len(rows), "errors": sum(not r["ok"] for r in rows),
                    "error_rate": round(sum(not r["ok"] for r in rows) / len(rows), 4) if rows else None,
                    "p50": percentile(seconds, 50), "p95": percentile(seconds, 95), "p99": percentile(seconds, 99),
                    "max": round(max(seconds), 3) if seconds else None,
                    "statuses": dict(Counter(str(r["status"]) for r in rows))}
        chat = [r for r in self.rows if r["action"] == "chat.turn"]
        return {"actions": {k: stats(v) for k, v in sorted(by_action.items())},
                "groups": {k: stats(v) for k, v in sorted(by_group.items())},
                "chat": {"outcomes": dict(Counter(r.get("outcome") for r in chat)),
                         "ttfb_p50": percentile([r["ttfb"] for r in chat if r.get("ttfb") is not None], 50),
                         "ttfb_p95": percentile([r["ttfb"] for r in chat if r.get("ttfb") is not None], 95),
                         # The stream opens at once; the first words come after the sources are checked. A person waits for these.
                         "first_text_p50": percentile([r["first_text"] for r in chat if r.get("first_text") is not None], 50),
                         "first_text_p95": percentile([r["first_text"] for r in chat if r.get("first_text") is not None], 95),
                         "final_status": dict(Counter(str(r.get("final")) for r in chat)),
                         "over_22s": sum(r["s"] > 22 for r in chat)} if chat else None,
                "timeline": [{"t": t, "requests": len(v), "errors": sum(not r["ok"] for r in v),
                              "p95": percentile([r["s"] for r in v], 95)} for t, v in sorted(buckets.items())],
                "total": stats(self.rows)}


class Person:
    def __init__(self, account: dict, group: str, base: str, recorder: Recorder, rng: random.Random, args):
        self.account, self.group, self.base, self.rec, self.rng, self.args = account, group, base, recorder, rng, args
        address = account.get("source_address")  # set by --source-addresses
        self.client = httpx.AsyncClient(base_url=base, trust_env=False, timeout=httpx.Timeout(60, connect=15),
                                        headers={"Origin": base}, http2=False,
                                        **({"transport": httpx.AsyncHTTPTransport(local_address=address)} if address else {}))
        self.learning: dict = {}
        self.features: dict = {}
        self.rooms: list[str] = []

    def on(self, feature: str) -> bool:
        return self.features.get(feature, True)

    async def call(self, action: str, method: str, path: str, *, expect=(200,), **kw) -> httpx.Response | None:
        started = time.perf_counter()
        try:
            response = await self.client.request(method, path, **kw)
            if response.status_code == 401 and action != "login":  # the one-hour session ran out: sign in again once
                if await self.login(record=False):
                    response = await self.client.request(method, path, **kw)
            ok = response.status_code in expect
            self.rec.add(self.group, action, time.perf_counter() - started, response.status_code, ok)
            return response
        except Exception as error:  # noqa: BLE001 -- recorded as a failed request, never raised
            self.rec.add(self.group, action, time.perf_counter() - started, type(error).__name__, False)
            return None

    async def login(self, record: bool = True) -> bool:
        body = {"username": self.account["username"], "password": self.account["password"]}
        for _ in range(6):
            started = time.perf_counter()
            try:
                response = await self.client.post("/v1/knowledge/platform/session", json=body)
            except Exception as error:  # noqa: BLE001
                if record:
                    self.rec.add(self.group, "login", time.perf_counter() - started, type(error).__name__, False)
                await asyncio.sleep(5)
                continue
            if record:
                self.rec.add(self.group, "login", time.perf_counter() - started, response.status_code, response.status_code == 200)
            if response.status_code == 429:
                await asyncio.sleep(int(response.headers.get("Retry-After", "10")) + self.rng.uniform(0, 3))
                continue
            return response.status_code == 200
        return False

    # ------------------------------------------------------------------------------------------------ actions
    async def browse(self) -> None:
        today = datetime.now(ICT).date()
        gated = {"announcements": "announcements.inbox", "procedures": "agent.procedures", "policy": "policy.simulator",
                 "nudges": "proactive.nudges", "rooms": "rooms.booking", "schedule": "schedule.personal"}
        choice = self.rng.choice([c for c in ["schedule", "announcements", "rooms", "notifications", "procedures", "policy",
                                              "nudges", "home"] if self.on(gated.get(c, "chat.assistant"))])
        if choice == "schedule":
            await self.call("page.schedule", "GET", "/schedule")
            await self.call("schedule.week", "GET", "/v1/students/me/schedule",
                            params={"from": f"{today}T00:00:00+07:00", "to": f"{today + timedelta(days=7)}T00:00:00+07:00"})
        elif choice == "announcements":
            await self.call("announcements.mine", "GET", "/v1/announcements/mine")
        elif choice == "rooms":
            if not self.rooms:  # the rooms page lists the rooms, then asks for a day's free and busy hours of the first ones
                listed = await self.call("rooms.list", "GET", "/v1/rooms")
                self.rooms = [r["id"] for r in listed.json().get("items", [])][:20] if listed is not None and listed.status_code == 200 else []
            if self.rooms:
                await self.call("rooms.availability", "GET", "/v1/rooms/availability",
                                params={"date": str(today + timedelta(days=self.rng.randint(0, 6))), "room_ids": ",".join(self.rooms)})
        elif choice == "notifications":
            await self.call("notifications", "GET", "/v1/notifications")
        elif choice == "procedures":
            await self.call("procedures", "GET", "/v1/procedures")
        elif choice == "policy":
            await self.call("policy.topics", "GET", "/v1/policy-simulator/topics")
        elif choice == "nudges":
            await self.call("nudges.today", "GET", "/v1/nudges/today", expect=(200, 403))
        else:
            await self.call("page.chat", "GET", "/chat")
            await self.call("features", "GET", "/v1/features")

    async def _learning_target(self) -> dict | None:
        """One published version this person can read: offerings -> sessions -> materials -> versions (kept)."""
        if self.learning.get("version"):
            return self.learning
        offerings = await self.call("learning.offerings", "GET", "/v1/learning/offerings", params={"limit": 100})
        items = offerings.json().get("items", []) if offerings is not None and offerings.status_code == 200 else []
        self.rng.shuffle(items)
        for offering in items[:3]:
            sessions = await self.call("learning.sessions", "GET", f"/v1/learning/offerings/{offering['id']}/sessions", params={"limit": 100})
            for session in (sessions.json().get("items", []) if sessions is not None and sessions.status_code == 200 else [])[:4]:
                materials = await self.call("learning.session_materials", "GET", f"/v1/learning/sessions/{session['id']}/materials")
                for material in (materials.json().get("items", []) if materials is not None and materials.status_code == 200 else []):
                    versions = await self.call("learning.versions", "GET", f"/v1/learning/materials/{material['material_id'] if 'material_id' in material else material['id']}/versions")
                    for version in (versions.json().get("items", []) if versions is not None and versions.status_code == 200 else []):
                        if version.get("publication_state", "PUBLISHED") == "PUBLISHED":
                            self.learning = {"offering": offering["id"], "session": session["id"], "version": version["id"],
                                             "pages": int(version.get("page_count") or 1), "page": 1, "revision": 0}
                            return self.learning
        self.learning = {"version": None}
        return None

    async def learn(self) -> None:
        target = await self._learning_target()
        if not target:
            await self.call("learning.offerings", "GET", "/v1/learning/offerings", params={"limit": 100})
            return
        version = target["version"]
        roll = self.rng.random()
        if roll < 0.55:  # turn a page: read where I am, move, save it
            state = await self.call("learning.reader_state", "GET", f"/v1/learning/me/reader-state/{version}", expect=(200, 404))
            if state is not None and state.status_code == 200:
                target["revision"] = int(state.json().get("revision", target["revision"]) or 0)
            target["page"] = min(target["pages"], target["page"] + 1) if target["page"] < target["pages"] else 1
            saved = await self.call("learning.reader_state.save", "PUT", f"/v1/learning/me/reader-state/{version}",
                                    json={"page_no": target["page"], "revision": target["revision"]}, headers=LEARNING,
                                    expect=(200, 409))
            if saved is not None and saved.status_code == 200:
                target["revision"] = int(saved.json().get("revision", target["revision"] + 1) or 0)
        elif roll < 0.75:
            await self.call("learning.version", "GET", f"/v1/learning/versions/{version}")
        elif roll < 0.85:
            await self.call("learning.questions", "GET", f"/v1/learning/versions/{version}/questions")
        elif roll < 0.95:
            await self.call("learning.bookmarks", "GET", "/v1/learning/me/bookmarks")
        else:
            await self.call("learning.download", "GET", f"/v1/learning/versions/{version}/download", expect=(200, 302, 403))

    async def write(self) -> None:
        if not self.args.writes:
            return await self.browse()
        if self.rng.random() < 0.5:
            start = datetime.now(ICT).replace(minute=0, second=0, microsecond=0) + timedelta(days=self.rng.randint(1, 10), hours=2)
            created = await self.call("schedule.event.create", "POST", "/v1/students/me/schedule/events", expect=(201,),
                                      json={"title": f"{TAG} ôn bài", "starts_at": start.isoformat(),
                                            "ends_at": (start + timedelta(hours=1)).isoformat(), "location": "Thư viện"})
            if created is not None and created.status_code == 201:
                await self.call("schedule.event.delete", "DELETE", f"/v1/students/me/schedule/events/{created.json()['id']}",
                                expect=(200, 204))
        else:
            created = await self.call("ticket.create", "POST", "/v1/tickets", expect=(200, 201),
                                      json={"service_kind": "GENERAL_SUPPORT", "title": f"{TAG} hỏi thủ tục",
                                            "summary": "Em cần hỏi về thủ tục xác nhận sinh viên.", "fields": {}},
                                      headers={"Idempotency-Key": str(uuid.uuid4())})
            if created is not None and created.status_code in (200, 201) and created.json().get("id"):
                await self.call("ticket.cancel", "POST", f"/v1/tickets/{created.json()['id']}/cancel", expect=(200,),
                                json={"reason": "đo tải: hủy ngay"})

    async def chat(self) -> None:
        if not self.args.chat:
            return await self.browse()
        started, rec = time.perf_counter(), {"outcome": "error", "ttfb": None, "first_text": None, "final": None}
        status: int | str = "error"
        try:
            conversation = await self.client.post("/v1/conversations", json={"mode": "temporary"})
            if conversation.status_code == 401 and await self.login(record=False):  # the one-hour session ran out
                conversation = await self.client.post("/v1/conversations", json={"mode": "temporary"})
            status = conversation.status_code
            if conversation.status_code in (200, 201):
                path = f"/v1/conversations/{conversation.json()['id']}/messages:stream"
                decoder, text = codecs.getincrementaldecoder("utf-8")(), ""
                async with self.client.stream("POST", path, json={"content": ask(self.rng, self.args.distinct_questions)},
                                              timeout=httpx.Timeout(60, connect=15)) as response:
                    status = response.status_code
                    if response.status_code == 503:
                        rec["outcome"] = "busy"
                    elif response.status_code == 200:
                        async for raw in response.aiter_bytes():
                            if rec["ttfb"] is None:
                                rec["ttfb"] = round(time.perf_counter() - started, 4)
                            text += decoder.decode(raw)
                            if rec["first_text"] is None and "event: message.delta" in text:
                                rec["first_text"] = round(time.perf_counter() - started, 4)
                        rec["final"] = final_status(text)
                        rec["outcome"] = "system_error" if '"system_error"' in text else ("answered" if text else "empty")
        except Exception as error:  # noqa: BLE001
            status = type(error).__name__
        self.rec.add(self.group, "chat.turn", time.perf_counter() - started, status,
                     rec["outcome"] in {"answered"}, outcome=rec["outcome"], ttfb=rec["ttfb"], first_text=rec["first_text"], final=rec["final"])

    async def staff(self) -> None:
        role = self.account.get("role")
        if role == "SUPPORT_OFFICER":
            choice = self.rng.choice(["queue", "rooms"] + (["approvals"] if self.on("announcements.second_approval") else []))
            if choice == "queue":
                await self.call("staff.tickets", "GET", "/v1/staff/tickets")
            elif choice == "rooms":
                await self.call("staff.room_requests", "GET", "/v1/rooms/requests")
            else:
                await self.call("staff.announcement_approvals", "GET", "/v1/announcements/approvals", expect=(200, 403))
        else:
            choice = self.rng.choice(["offerings", "schedule", "rooms"])
            if choice == "offerings":
                await self.call("lecturer.offerings", "GET", "/v1/learning/offerings", params={"limit": 100})
            elif choice == "schedule":
                today = datetime.now(ICT).date()
                await self.call("lecturer.schedule", "GET", "/v1/students/me/schedule", expect=(200, 403),
                                params={"from": f"{today}T00:00:00+07:00", "to": f"{today + timedelta(days=7)}T00:00:00+07:00"})
            else:
                await self.call("lecturer.room_requests", "GET", "/v1/rooms/requests", expect=(200, 403))

    async def run(self, until: float, start_delay: float) -> None:
        await asyncio.sleep(start_delay)
        try:
            if not await self.login():
                return
            await self.call("users.me", "GET", "/v1/users/me")
            features = await self.call("features", "GET", "/v1/features")
            if features is not None and features.status_code == 200:
                self.features = features.json().get("features", {})
            act = {"chat": self.chat, "learning": self.learn, "browse": self.browse, "write": self.write, "staff": self.staff}[self.group]
            while time.perf_counter() < until:
                await act()
                low, high = THINK[self.group] if not self.args.think_scale else tuple(x * self.args.think_scale for x in THINK[self.group])
                await asyncio.sleep(min(self.rng.uniform(low, high), max(0.0, until - time.perf_counter())))
        finally:
            await self.client.aclose()


def assign(accounts: list[dict], users: int, rng: random.Random) -> list[tuple[dict, str]]:
    students = [a for a in accounts if a["role"] == "STUDENT"]
    staff = [a for a in accounts if a["role"] in {"SUPPORT_OFFICER", "LECTURER"}]
    n_staff = min(len(staff), round(users * 0.10))
    n_students = users - n_staff
    if n_students > len(students):
        raise SystemExit(f"need {n_students} student accounts, the file has {len(students)}")
    rng.shuffle(students)
    rng.shuffle(staff)
    groups = [g for g, w in GROUP_WEIGHTS.items() for _ in range(w)]
    people = [(s, groups[i * len(groups) // max(1, n_students)] if n_students else "browse") for i, s in enumerate(students[:n_students])]
    return people + [(s, "staff") for s in staff[:n_staff]]


async def burst_login(accounts: list[tuple[dict, str]], base: str, seconds: float, recorder: Recorder, args) -> None:
    rng = random.Random(args.seed)

    async def one(account, group):
        await asyncio.sleep(rng.uniform(0, seconds))
        person = Person(account, group, base, recorder, rng, args)
        try:
            await person.login()
        finally:
            await person.client.aclose()
    await asyncio.gather(*(one(a, g) for a, g in accounts))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True)
    parser.add_argument("--accounts", required=True, type=Path)
    parser.add_argument("--users", type=int, required=True)
    parser.add_argument("--duration", type=int, default=600, help="seconds of steady load after the ramp")
    parser.add_argument("--ramp", type=int, default=120, help="seconds over which people arrive")
    parser.add_argument("--chat", action="store_true", help="ask the assistant (fake provider only)")
    parser.add_argument("--distinct-questions", action="store_true", help="hardly any question comes twice, as with real people: "
                        "each one then costs an embedding on the model server")
    parser.add_argument("--writes", action="store_true", help="create and at once cancel/delete events and tickets")
    parser.add_argument("--think-scale", type=float, default=0.0, help="multiply every pause (0.3 = a harder test)")
    parser.add_argument("--burst", choices=["none", "login"], default="none")
    parser.add_argument("--burst-seconds", type=float, default=120)
    parser.add_argument("--seed", type=int, default=16)
    parser.add_argument("--part", default="1/1", help="K/N: use every N-th account starting at the K-th, so N load "
                        "machines (each its own address for the per-address login limit) never share an account")
    parser.add_argument("--source-addresses", default="", help="comma-separated addresses of this machine: people are spread over "
                        "them, like buildings that each reach the site through an address of their own (the sign-in limit is per address)")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    accounts = json.loads(args.accounts.read_text(encoding="utf-8"))["accounts"]
    part, parts = (int(x) for x in args.part.split("/"))
    if not 1 <= part <= parts:
        raise SystemExit("--part must be K/N with 1 <= K <= N")
    accounts = accounts[part - 1::parts]
    rng = random.Random(args.seed)
    people = assign(accounts, args.users, rng)
    if addresses := [a.strip() for a in args.source_addresses.split(",") if a.strip()]:
        people = [({**account, "source_address": addresses[i % len(addresses)]}, group) for i, (account, group) in enumerate(people)]
    started = time.perf_counter()
    recorder = Recorder(started)
    settings = {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()}
    settings["started_at"] = datetime.now(timezone.utc).isoformat()
    settings["groups"] = dict(Counter(g for _, g in people))
    if args.burst == "login":
        await burst_login(people, args.base, args.burst_seconds, recorder, args)
    else:
        until = started + args.ramp + args.duration
        await asyncio.gather(*(Person(a, g, args.base, recorder, random.Random(args.seed + i), args).run(until, rng.uniform(0, args.ramp))
                               for i, (a, g) in enumerate(people)))
    settings["wall_seconds"] = round(time.perf_counter() - started, 1)
    result = {"settings": settings, "summary": recorder.summary(), "rows": recorder.rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    total = result["summary"]["total"]
    print(json.dumps({"users": args.users, "requests": total["count"], "errors": total["errors"], "p95": total["p95"],
                      "groups": settings["groups"], "out": str(args.out)}, ensure_ascii=False))


def merge(paths: list[Path]) -> dict:
    """One summary for the results of several load machines run at the same time (their rows share no account)."""
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    recorder = Recorder(0.0)
    recorder.rows = [row for run in runs for row in run["rows"]]
    return {"settings": [run["settings"] for run in runs], "summary": recorder.summary()}


if __name__ == "__main__":
    if sys.argv[1:2] == ["--merge"]:
        merged = merge([Path(p) for p in sys.argv[2:]])
        print(json.dumps(merged["summary"], ensure_ascii=False, indent=1))
    else:
        asyncio.run(main())
