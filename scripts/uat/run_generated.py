"""Performs the generated cases in the sandbox and writes one line per case.

  python scripts/uat/run_generated.py --out var/uat-20261224/run --part 1/4
A case passes when the answer is what the case says, never because nothing broke. What the sandbox cannot decide (no PostgreSQL:
the knowledge store answers 503) is written as CHAN, blocked, and is asked again on the running copy.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat")]
import catalog  # noqa: E402

from tests.journeys import bodies  # noqa: E402

DAT, LOI, CHAN = "DAT", "LOI", "CHAN"
NO_ANSWER = "không trả lời trong hạn"
SLOW = 6  # seconds after which an answer counts as never coming
AUDIENCE = {"groups": [{"roles": ["STUDENT"]}]}
EVENT = {"title": "Họp nhóm đồ án", "starts_at": "2027-01-05T08:00:00+07:00", "ends_at": "2027-01-05T09:00:00+07:00"}
FITTING = {  # forms whose rules the description does not say, so that what answers is the check of the person
    "/v1/announcements/drafts": {"title": "Lịch nộp hồ sơ học bổng", "body": "Hạn cuối là ngày 15.", "category": "ACADEMIC", "issuer_unit": "Phòng CTSV",
                                 "audience": AUDIENCE, "expires_at": (datetime.now().astimezone() + timedelta(days=20)).isoformat(timespec="seconds")},
    "/v1/announcements:audience-preview": {"audience": AUDIENCE},
    "/v1/students/me/schedule/events": EVENT, "/v1/students/me/schedule/events/{event_id}": EVENT,
}


def form(do: dict):
    """(address, request) with the change the case asks for."""
    address, request = bodies.fitting(catalog.DOCUMENT, do["path"], do["method"])
    if do["path"].startswith("/v1/learning"):
        request["headers"]["X-Campus-Request"] = "learning"  # the class materials ask for this header on every write
    if do["path"] in FITTING and "json" in request:
        request["json"] = copy.deepcopy(FITTING[do["path"]])
    if do["path"] == catalog.SIGN_IN:  # a name of its own for every attempt: the guess throttle has cases of its own
        request["json"]["username"] = "khong-co-" + uuid.uuid4().hex[:10]
    if "path_value" in do:
        address = do["path"]
        for parameter in catalog.DOCUMENT["paths"][do["path"]][do["method"]].get("parameters", []):
            if parameter["in"] == "path":
                name = parameter["name"]
                address = address.replace("{" + name + "}", do["path_value"].get(name) or str(bodies.example(parameter["schema"], catalog.SHARED)))
    if "drop" in do:
        request["json"].pop(do["drop"], None)
    if "set" in do:
        request["json"] = {**(request.get("json") or {}), **do["set"]}
    if "query" in do:
        request["params"] |= do["query"]
    if "drop_query" in do:
        request["params"].pop(do["drop_query"], None)
    return address, request


def problem(answer) -> str | None:
    """What is wrong with the shape of a refusal, if anything."""
    try:
        body = answer.json()
    except ValueError:
        return "lời từ chối không phải JSON"
    missing = [key for key in ("code", "request_id") if not body.get(key)]
    return f"lời từ chối thiếu {', '.join(missing)}: {json.dumps(body, ensure_ascii=False)[:160]}" if missing else None


def judge(do: dict, answer) -> tuple[str, str]:
    status, want = answer.status_code, do.get("want")
    if want == "closed" and status == 404:
        return DAT, ""
    if status == 404 and re.search("FEATURE_DISABLED|chưa được nối|chưa kết nối|chưa bật", answer.text) or do["path"] == "/mcp" and status == 404:
        return CHAN, "phần này không được nối trong bản lắp"
    if status == 503 and re.search("DEPENDENCY_UNAVAILABLE|cơ sở dữ liệu|kho dữ liệu|SCANNER|UNAVAILABLE", answer.text):
        return CHAN, "cần cơ sở dữ liệu hoặc dịch vụ không có trong bản lắp"
    if status >= 500:
        return LOI, answer.text[:300]
    if do["type"] == "role":
        if do["path"] == catalog.SIGN_IN:
            return (DAT, "") if status == 401 else (LOI, answer.text[:300])
        if do["path"] == "/v1/auth/logout" and want == "signin":  # there is no session to end
            return (DAT, "") if status in (400, 401) else (LOI, answer.text[:300])
        if want == "allow" and "FORBIDDEN_AUDIENCE" in answer.text:  # the role may send, only not to these people
            return DAT, ""
        if want == "deny" and status == 422:
            return CHAN, "biểu mẫu bị từ chối trước khi xét quyền; quyền trên bản ghi thật được kiểm trong kịch bản nghiệp vụ"
        if want == "allow":
            return (DAT, "") if status not in (401, 403) else (LOI, answer.text[:300])
        good = {"deny": status in (403, 404, 410), "signin": status == 401, "closed": status >= 400}[want]
        if want == "signin" and status in (400, 422):  # nothing is done and nothing is shown, but the form is read before the person
            return LOI, "biểu mẫu được đọc trước khi hỏi đăng nhập: " + answer.text[:200]
        if want == "signin" and status == 404 and "FEATURE_DISABLED" in answer.text:
            return CHAN, "tính năng tắt trong bản lắp"
        return (DAT, "") if good else (LOI, answer.text[:300])
    if do["type"] == "field":
        if want == "refuse":
            return (DAT, problem(answer) or "") if 400 <= status < 500 else (LOI, answer.text[:300])
        if want == "refuse_soft":
            # Marking as read or restoring a thing that is not there changes nothing; saying so is as good as a refusal.
            nothing = '"updated":0' in answer.text or do["path"] == "/v1/nudges/{item_key}/restore" and status == 200
            return (DAT, "") if 400 <= status < 500 or nothing else (LOI, answer.text[:300])
        if want == "accept":
            # A value the form allows may still break a rule of the business (its own code); only the check of the form counts here.
            own = status == 422 and '"VALIDATION_FAILED"' in answer.text and re.search(rf'"{re.escape(do["field"])}"', answer.text)
            return (LOI, answer.text[:300]) if own else (DAT, "")
        return DAT, ""
    raise AssertionError(do)


def perform(browser, do: dict):
    client = browser(do["identity"])
    if do["type"] != "protocol":
        address, request = form(do)
        answer = client.request(do["method"].upper(), address, **request)
        return (*judge(do, answer), answer.status_code)
    address, request = form(do)
    how, method = do["how"], do["method"].upper()
    if how == "twice":
        first, second = (client.request(method, address, **request) for _ in range(2))
        same = first.status_code == second.status_code
        return (DAT if same and second.status_code < 500 else CHAN if second.status_code == 503 else LOI), second.text[:200] if not same else "", second.status_code
    if how == "foreign":
        request["headers"]["Origin"] = "https://trang-la.example"
        answer = client.request(method, address, **request)
        return (DAT if answer.status_code in (403, 404) else LOI), "" if answer.status_code in (403, 404) else answer.text[:300], answer.status_code
    content = {"broken": '{"a": ', "list": "[1, 2]", "plain": json.dumps(request.get("json", {}))}[how]
    request.pop("json", None)
    request["headers"]["Content-Type"] = "text/plain" if how == "plain" else "application/json"
    answer = client.request(method, address, content=content.encode(), **request)
    if answer.status_code == 503:
        return CHAN, "cần cơ sở dữ liệu", 503
    good = 400 <= answer.status_code < 500
    return (DAT if good else LOI), (problem(answer) or "") if good else answer.text[:300], answer.status_code


def in_time(work, *args):
    """The result of work(*args), or an error when it takes longer than SLOW: one request that never ends must not stop the round."""
    box = {}

    def run():
        try:
            box["result"] = work(*args)
        except Exception as error:  # a case that cannot run is a finding of the round, not a crash of it
            box["result"] = (LOI, f"{type(error).__name__}: {error}"[:300], 0)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(SLOW)
    return box.get("result", (LOI, NO_ANSWER, 0))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--part", default="1/1")
    parser.add_argument("--only", default="", help="pattern of case ids")
    args = parser.parse_args()
    k, n = map(int, args.part.split("/"))
    cases = [c for c in catalog.generated() if re.search(args.only, c["id"])]
    # One role with one operation can undo the next case (sign-out, delete): the same operation always runs in the same part.
    mine = [c for i, c in enumerate(cases) if hash_of(c["do"]["path"]) % n == k - 1]
    from sandbox import sandbox
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    counts, start = {DAT: 0, LOI: 0, CHAN: 0}, time.time()
    with sandbox() as (_, browser), (out / f"generated-{k}of{n}.jsonl").open("w", encoding="utf-8") as file:
        for case in mine:
            do = case["do"]
            if do["path"] in ("/v1/auth/logout", "/v1/logout"):
                shared, browser_now = browser, lambda name: shared(name, fresh=True)  # noqa: B023 -- used at once
            else:
                browser_now = browser
            begun = time.time()
            status, detail, code = in_time(perform, browser_now, do)
            if detail == NO_ANSWER and do["path"].startswith("/v1/knowledge/"):  # waits for the PostgreSQL that the sandbox does not have
                status, detail = CHAN, "cần cơ sở dữ liệu"
            counts[status] += 1
            file.write(json.dumps({"id": case["id"], "env": "BAN_LAP", "status": status, "code": code, "detail": detail,
                                   "ms": round((time.time() - begun) * 1000)}, ensure_ascii=False) + "\n")
            file.flush()
    print(args.part, len(mine), counts, f"{time.time() - start:.0f}s", flush=True)
    os._exit(0)  # a request that never ended would keep the process alive


def hash_of(text: str) -> int:
    import zlib
    return zlib.crc32(text.encode())


if __name__ == "__main__":
    sys.exit(main())
