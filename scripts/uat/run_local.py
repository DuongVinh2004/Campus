"""Asks the running copy on this machine (127.0.0.1 only) the generated cases that the sandbox could not decide.

  python scripts/uat/run_local.py --from var/uat-20261224/ban-lap --out var/uat-20261224/may-noi-bo
Signs in with the test accounts of the local credential files; their passwords are never printed. A write that an authorised person
could really perform here (upload, schedule, confirmation without an id) is not sent: it stays blocked and says so.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import glob
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat")]
import catalog  # noqa: E402
import run_generated  # noqa: E402

BASE = "http://127.0.0.1:8015"
WHO = {"student": "sv.demo25", "lecturer": "gv.demo21", "head": "gv.demo08", "officer": "nv.demo04", "contributor": "ctv.demo01",
       "training": "qldt.demo02", "board": "bgh.demo01", "kadmin": "knowledge-owner", "sysadmin": "learning-admin"}


def passwords() -> dict:
    found = {}
    for name in [*ROOT.glob("infra/local/knowledge-platform-20261023/*credentials.json"), *ROOT.glob("infra/local/learning-materials-*/credentials.json")]:
        data = json.loads(name.read_text(encoding="utf-8"))
        found |= {a.get("username"): a.get("password") for a in data.get("accounts", [data])}
    return found


class Patient:
    """A client that waits when it is told to slow down."""

    def __init__(self, client):
        self.client = client

    def request(self, *args, **kwargs):
        for _ in range(8):
            answer = self.client.request(*args, **kwargs)
            if answer.status_code != 429:
                return answer
            time.sleep(min(float(answer.headers.get("retry-after", 8)), 20))
        return answer


SOME = "01a2a71e-0000-7000-8000-000000000001"
CONFIRMED = {"preview_id": SOME, "confirmation_token": "khong-co-that"}
# The class administration reads the form before the rights: these are correct forms, with a confirmation that was never given.
FORMS = {"terms": CONFIRMED | {"name": "Kỳ UAT", "start_date": "2026-11-01", "end_date": "2027-03-01"}, "courses": CONFIRMED | {"code": "UATX", "name": "Học phần UAT"},
         "offerings": CONFIRMED | {"course_id": SOME, "term_id": SOME, "section_code": "A"}, "archive": CONFIRMED | {"revision": 1},
         "restore": CONFIRMED | {"revision": 1}, "members": CONFIRMED | {"actor_subject_id": SOME, "role": "STUDENT"}, "{member_id}": CONFIRMED | {"status": "INACTIVE", "revision": 1}}


def with_right_form(client, do):
    """A person without the right sends a form that is complete: 403 or 404 is expected, never 422 and never a change."""
    address = do["path"].replace("{offering_id}", SOME).replace("{member_id}", SOME)
    answer = client.request(do["method"].upper(), address, json=FORMS[do["path"].rsplit("/", 1)[1]], headers={"X-Campus-Request": "learning", "Idempotency-Key": uuid.uuid4().hex})
    refused = answer.status_code in (403, 404)
    return ("DAT" if refused else "CHAN" if answer.status_code == 422 else "LOI"), "" if refused else answer.text[:300], answer.status_code


def would_really_do(do: dict) -> bool:
    if do["path"] in ("/mcp", "/v1/knowledge/platform/search-preview"):
        return False  # they read
    allowed = do.get("want") in ("allow", "accept", "safe") or do.get("how") == "twice"
    return do["method"] != "get" and "{" not in do["path"] and allowed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    waiting = {json.loads(line)["id"] for name in glob.glob(args.source + "/generated-*.jsonl") for line in open(name, encoding="utf-8") if '"status": "CHAN"' in line}
    cases = [c for c in catalog.generated() if c["id"] in waiting]
    known, clients = passwords(), {}
    for name in ["guest", *WHO]:
        client = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=30, trust_env=False)
        if name != "guest":
            answer = client.post("/v1/knowledge/platform/session", json={"username": WHO[name], "password": known[WHO[name]]})
            if answer.status_code != 200:
                raise SystemExit(f"{name} cannot sign in: {answer.status_code}")
        clients[name] = Patient(client)

    def one(case):
        do, begun = case["do"], time.time()
        if would_really_do(do):
            status, detail, code = "CHAN", "thao tác ghi thật vào kho đang dùng nên không gửi", 0
        else:
            try:
                status, detail, code = run_generated.perform(lambda name: clients[name], do)
                if code == 422 and status == "CHAN" and do["path"].startswith("/v1/learning/") and do["path"].rsplit("/", 1)[1] in FORMS:
                    status, detail, code = with_right_form(clients[do["identity"]], do)
            except httpx.HTTPError as error:
                status, detail, code = "LOI", type(error).__name__, 0
        return {"id": case["id"], "env": "MAY_NOI_BO", "status": status, "code": code, "detail": detail, "ms": round((time.time() - begun) * 1000)}

    lanes = {}
    for case in cases:
        lanes.setdefault(case["do"]["identity"], []).append(case)
    with concurrent.futures.ThreadPoolExecutor(len(lanes)) as pool:
        rows = [row for lane in pool.map(lambda lane: [one(c) for c in lane], lanes.values()) for row in lane]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "generated-1of1.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), {s: sum(r["status"] == s for r in rows) for s in ("DAT", "LOI", "CHAN")}, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
