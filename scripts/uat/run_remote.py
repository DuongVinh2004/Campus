"""What a visitor without an account can do on the deployed copy: every operation asked once, no sign-in, nothing written.

  python scripts/uat/run_remote.py --base https://campus247.duckdns.org --out var/uat-20261224/deploy
Every write carries a correct form and no session, so 401 proves the check of the person exists on that server. Six requests at a time.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat")]
import catalog  # noqa: E402
from run_generated import DAT, LOI, form, judge, problem  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    cases = [c for c in catalog.generated() if c["kind"] == "QUYEN" and c["role"] == "guest"]
    gate, rows, start = asyncio.Semaphore(6), [], time.time()
    async with httpx.AsyncClient(base_url=args.base, timeout=30, headers={"Origin": args.base}) as client:
        async def one(case):
            address, request = form(case["do"])
            async with gate:
                for _ in range(4):
                    try:
                        answer = await client.request(case["do"]["method"].upper(), address, **request)
                    except httpx.HTTPError as error:
                        rows.append({"id": case["id"], "env": "UAT", "status": LOI, "code": 0, "detail": type(error).__name__})
                        return
                    if answer.status_code != 429:
                        break
                    await asyncio.sleep(12)
            status, detail = judge(case["do"], answer)
            if status == DAT and answer.status_code >= 400 and case["do"]["want"] != "closed":
                detail = problem(answer) or ""
            rows.append({"id": case["id"], "env": "UAT", "status": status, "code": answer.status_code, "detail": detail, "ms": round(answer.elapsed.total_seconds() * 1000)})
        await asyncio.gather(*(one(c) for c in cases))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "guest-api.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(rows, key=lambda r: r["id"])), encoding="utf-8")
    print(len(rows), dict(collections.Counter(r["status"] for r in rows)), "codes", dict(collections.Counter(r["code"] for r in rows)), f"{time.time() - start:.0f}s")
    title = {c["id"]: c["title"] for c in cases}
    for row in rows:
        if row["status"] != DAT:
            print(row["status"], row["code"], title[row["id"]], row["detail"][:160])
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
