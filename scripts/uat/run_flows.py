"""Performs the scenarios of flows*.py; one process per module keeps them apart.  python scripts/uat/run_flows.py --out DIR --only HOSO,PHONG"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat"), str(ROOT / "services/api/src")]
import flows  # noqa: E402
import flows_campus  # noqa: E402,F401
import flows_chat  # noqa: E402,F401
import flows_learning  # noqa: E402,F401
import flows_records  # noqa: E402,F401
import flows_training  # noqa: E402,F401


LOCAL = ("TROLY",)  # needs the knowledge base, so it runs on 127.0.0.1:8015, which must be up with the stand-in model


@contextmanager
def running_copy():
    import run_local
    known, sessions = run_local.passwords(), {}

    def browser(name):
        if name not in sessions:
            client = httpx.Client(base_url=run_local.BASE, headers={"Origin": run_local.BASE}, timeout=60, trust_env=False)
            if name != "guest" and client.post("/v1/knowledge/platform/session", json={"username": name, "password": known[name]}).status_code != 200:
                raise RuntimeError(name + " cannot sign in")
            sessions[name] = run_local.Patient(client)
        return sessions[name]
    yield None, browser


def main() -> int:
    ask = argparse.ArgumentParser()
    ask.add_argument("--out", required=True)
    ask.add_argument("--only", default=",".join(sorted({c["module"] for c in flows.CASES.values()})))
    options = ask.parse_args()
    from sandbox import sandbox
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    for module in options.only.split(","):
        started, broken, done = time.perf_counter(), [], {}
        works = flows.FLOWS.get(module, [])
        for group in [[work] for work in works] if module == "DAOTAO" else [works]:  # two scenarios that both write the year 2027-2028
            with (running_copy() if module in LOCAL else sandbox()) as (app, browser):
                world = flows.Round(app, browser)
                world.module = module
                def perform(work, world=world):
                    try:
                        work(world)
                    except Exception as error:  # noqa: BLE001 -- the cases it did not reach are reported as not run
                        where = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(error.__traceback__) if "uat" in f.filename][1:]
                        broken.append(f"{work.__name__}: {type(error).__name__} {str(error)[:200]} @ {where}")
                with concurrent.futures.ThreadPoolExecutor(len(group) if module in LOCAL else 1) as pool:  # there every scenario has its own people
                    list(pool.map(perform, group))
                done |= world.results
        cases = [c for c in flows.CASES.values() if c["module"] == module]
        rows = [{"id": c["id"], "env": "MAY_NOI_BO" if module in LOCAL else "BAN_LAP", "code": 0, "ms": 0, **done.get(c["id"], {"status": "KHONG_CHAY", "detail": "; ".join(broken)[:400]})} for c in cases]
        (out / f"flows-{module}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        count = {s: sum(r["status"] == s for r in rows) for s in ("DAT", "LOI", "KHONG_CHAY")}
        print(module, len(rows), count, f"{time.perf_counter() - started:.0f}s", *broken, sep=" | ", flush=True)
        for r in rows:
            if r["status"] == "LOI":
                print("   ", r["id"], flows.CASES[r["id"]]["title"], "→", r["detail"][:260], flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
