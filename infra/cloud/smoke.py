"""Smoke test of a running installation, from the outside in. Changes nothing: what it previews is never confirmed.

  python infra/cloud/smoke.py [--base http://127.0.0.1:8015] [--public https://chat.example.edu.vn] [--account FILE]

Always: the API is ready and serves a current index, the pages open, and what needs a sign-in refuses without one.
With --account (a JSON file with "username" and "password" of a test student, readable by its owner only): sign in, read the timetable,
ask one question that must come back with a source (one paid answer, a fraction of a cent), preview one room booking, sign out.
Prints one line per check; exit status 1 when one failed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import stat
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterator

import httpx

PAGES = ("/login", "/chat", "/schedule", "/rooms", "/training", "/registration", "/learning", "/knowledge/documents", "/privacy", "/staff", "/admin")
# A page of a feature that is switched off answers 404 on purpose (features/registry.py), so what is right depends on the switch.
SWITCHED = {"/classes": "classes.workspace", "/grades": "grades.transcript", "/programme": "grades.programme", "/advising": "advising.workspace", "/exams": "exams.lists",
            "/teaching": "training.teaching_changes", "/overview": "overview.weekly"}
SIGNED_OUT = ("/v1/tickets", "/v1/training/years", "/v1/rooms")
SESSION = "/v1/knowledge/platform/session"
QUESTION = "Sinh viên vắng quá bao nhiêu phần trăm số tiết thì không được dự thi kết thúc học phần?"


def problems_of(body: dict | None, units_before: int | None = None) -> list[str]:
    """What /health/ready says is wrong. Its status code alone missed the incident of 19/12/2026: read the parts."""
    if not isinstance(body, dict):
        return ["API không trả lời /health/ready"]
    found = [] if body.get("status") == "ready" else [f"trạng thái {body.get('status')}"]
    v2 = body.get("rag_v2") if isinstance(body.get("rag_v2"), dict) else {}
    if v2.get("enabled"):
        if v2.get("warm") != "ready":
            found.append(f"rag_v2 warm={v2.get('warm')}")
        if v2.get("stale"):
            found.append("rag_v2 đang dùng chỉ mục cũ")
        units = v2.get("unit_count")
        if units_before and (not isinstance(units, int) or units < 0.95 * units_before):
            found.append(f"rag_v2 còn {units} đoạn, trước đó {units_before}")
    found += [f"{item.get('name')}={item.get('status')}" for item in body.get("dependencies") or ()
              if isinstance(item, dict) and item.get("status") not in {"ready", "disabled"}]
    return found


def answer_of(stream: str) -> dict:
    """The final message of an answer stream."""
    for block in stream.replace("\r\n", "\n").split("\n\n"):
        if "event: message.completed" in block:
            return json.loads("\n".join(line[5:].lstrip() for line in block.splitlines() if line.startswith("data:")))
    return {}


def read_account(path: Path) -> dict:
    if os.name == "posix" and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit("the account file must be readable by its owner only (chmod 600)")
    return json.loads(path.read_text(encoding="utf-8"))


def signed_in(client: httpx.Client, account: dict, today: date) -> Iterator[tuple[str, str | None]]:
    reply = client.post(SESSION, json={key: account[key] for key in ("username", "password")})
    yield "đăng nhập tài khoản thử", None if reply.status_code == 200 else f"HTTP {reply.status_code}"
    if reply.status_code != 200:
        return
    reply = client.get("/v1/students/me/schedule", params={"from": today.isoformat(), "to": (today + timedelta(days=6)).isoformat()})
    yield "thời khóa biểu của mình", None if reply.status_code == 200 else f"HTTP {reply.status_code}"
    reply = client.post("/v1/conversations", json={"mode": "temporary"})
    if reply.status_code < 300:
        reply = client.post(f"/v1/conversations/{reply.json()['id']}/messages:stream", json={"content": QUESTION}, timeout=90)
        final = answer_of(reply.text) if reply.status_code == 200 else {}
        cited = len(final.get("citations") or [])
        yield "câu hỏi có trích nguồn", None if cited else f"HTTP {reply.status_code}, {final.get('response_class', 'không có câu trả lời')}, 0 nguồn"
    else:
        yield "câu hỏi có trích nguồn", f"không tạo được hội thoại: HTTP {reply.status_code}"
    rooms = client.get("/v1/rooms")
    listed = rooms.json() if rooms.status_code == 200 else []
    listed = listed.get("items", listed.get("rooms", [])) if isinstance(listed, dict) else listed
    room = next((item for item in listed if item.get("booking_mode")), None)  # students book study and meeting rooms only
    if room:
        reply = client.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": (today + timedelta(days=7)).isoformat(),
                            "start": "09:00", "end": "10:00", "attendees": 2, "purpose": "Kiểm khói sau khi cập nhật"})
        # Taken or against a rule is an answer too: the service works, and nothing is booked either way.
        yield "xem trước đặt phòng, không xác nhận", None if reply.status_code in {200, 409, 422} else f"HTTP {reply.status_code}"
    else:
        yield "xem trước đặt phòng, không xác nhận", f"không có phòng nào đặt được: HTTP {rooms.status_code}"
    reply = client.post("/v1/auth/logout")
    yield "đăng xuất", None if reply.status_code < 300 else f"HTTP {reply.status_code}"


def checks(base: str, public: str | None = None, account: dict | None = None, *, units_before: int | None = None, today: date | None = None,
           new_client: Callable[[str], httpx.Client] = lambda url: httpx.Client(base_url=url, trust_env=False, timeout=20)) -> Iterator[tuple[str, str | None]]:
    """(what was checked, None or what was wrong), one after the other. A check that cannot run is wrong."""
    with new_client(base) as client:
        client.headers["Origin"] = base
        try:
            body = client.get("/health/ready").json()
        except (httpx.HTTPError, ValueError):
            body = None
        yield "sẵn sàng", "; ".join(problems_of(body, units_before)) or None
        for page in PAGES:
            reply = client.get(page)
            yield f"trang {page}", None if reply.status_code == 200 and "<html" in reply.text else f"HTTP {reply.status_code}"
        switches = client.get("/v1/features").json().get("features")
        if not isinstance(switches, dict):
            yield "danh sách công tắc", "/v1/features không trả về công tắc nào"
        for page, feature in SWITCHED.items() if isinstance(switches, dict) else ():
            reply, wanted = client.get(page), 200 if switches.get(feature) else 404
            yield f"trang {page} ({'bật' if wanted == 200 else 'tắt'})", None if reply.status_code == wanted else f"HTTP {reply.status_code}, cần {wanted}"
        for path in SIGNED_OUT:
            reply = client.get(path)
            yield f"{path} khi chưa đăng nhập", None if reply.status_code == 401 else f"HTTP {reply.status_code}, cần 401"
        if account:
            yield from signed_in(client, account, today or date.today())
    if public:
        with new_client(public) as client:
            reply = client.get("/login")
            yield f"{public}/login", None if reply.status_code == 200 else f"HTTP {reply.status_code}"


def show(line: str) -> None:
    with contextlib.suppress(OSError):  # the terminal is gone: no reason to take a deploy back
        print(line, flush=True)


def run(**options) -> list[str]:
    """Print every check; return what failed."""
    failed = []
    try:
        for name, wrong in checks(**options):
            show(f"{'HỎNG' if wrong else 'đạt '} {name}{': ' + wrong if wrong else ''}")
            if wrong:
                failed.append(f"{name}: {wrong}")
    except (httpx.HTTPError, KeyError, ValueError) as error:
        failed.append(f"dừng giữa chừng: {type(error).__name__}")
        show("HỎNG " + failed[-1])
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8015")
    parser.add_argument("--public")
    parser.add_argument("--account", type=Path)
    args = parser.parse_args()
    failed = run(base=args.base, public=args.public, account=read_account(args.account) if args.account else None)
    print("RESULT ok" if not failed else f"RESULT {len(failed)} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
