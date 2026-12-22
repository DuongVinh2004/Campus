"""EVALUATION ONLY. A recorder in front of the paid model gateway: the same request is paid for once, then replayed.

It speaks the gateway sidecar's own loopback protocol, so an API process uses it by pointing CAMPUS247_GATEWAY_URL here:

  API  ->  this recorder (8026)  ->  gateway sidecar (8025: egress policy, budget, ledger, provider key)  ->  provider

A request is identified by what the model reads (instructions, messages, schema, sampling limits), never by its deadline or
trace ids. Two consequences for an evaluation:
  - a question whose request did not change after a code change costs nothing and gets the same answer, so a difference between
    two runs comes from the code, not from the model answering differently the second time;
  - `--mode replay` pays for nothing: a request never seen before is refused and counted, which tells how many calls a change
    would need before anyone pays for them.

  python evals/replay/gateway_replay.py --store evals/results/replay/store.jsonl --mode record --max-paid-calls 900

`POST /v1/replay/control {"bypass": true}` makes every request a fresh paid sample (used to ask a lost case again).
`--requests FILE` also writes down every request in the order it came: ask the questions one at a time in replay mode and the
file shows, for nothing, which passages the model was given for each of them.
`--unpaid-step rag_v2_generation` (with --requests) pays only for the short steps before the search: the file then shows what the
writer would have been given, and the later full run replays those steps.
The store holds answers to evaluation questions. Never put this in front of a runtime that serves people.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

MAX_BODY_BYTES = 256_000
# What the model is given. Deadline, request id, privacy label and trace context do not reach the model's input.
KEY_FIELDS = ("model_profile", "route_id", "system_instructions", "input_items", "output_schema", "allowed_tools", "tool_choice",
              "temperature", "max_output_tokens")
CAPABILITIES = "capabilities"
USAGE = ("input_tokens", "cached_input_tokens", "output_tokens")


def request_key(body: dict) -> str:
    """Identity of a request. Key order inside a field is kept: a reordered schema is a different prompt."""
    content = [body.get(name) for name in KEY_FIELDS]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


class Store:
    """Append-only JSON lines; the first recorded answer of a request is the one replayed."""

    def __init__(self, path: Path) -> None:
        self.path, self.first, self.samples = path, {}, Counter()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    record = json.loads(line)
                except ValueError:
                    continue  # a line cut off by a killed process: that call is simply asked again
                self._index(record)

    def _index(self, record: dict) -> None:
        self.first.setdefault(record["key"], record["response"])
        self.samples[record["key"]] += 1

    def add(self, key: str, kind: str, response: dict) -> None:
        record = {"key": key, "kind": kind, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "response": response}
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._index(record)


def create_app(store: Store, upstream: str, token: str, *, mode: str = "record", max_paid_calls: int = 0,
               client: httpx.AsyncClient | None = None, requests: Path | None = None,
               unpaid_steps: frozenset[str] = frozenset()) -> FastAPI:
    """`max_paid_calls` bounds the calls forwarded by this process (0 = no bound); a step in `unpaid_steps` is never forwarded."""
    if not upstream.startswith("http://127.0.0.1:"):
        raise ValueError("the gateway sidecar must be on loopback")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    http = client or httpx.AsyncClient(base_url=upstream, trust_env=False, timeout=30)
    counts, usage, unseen = Counter(), Counter(), Counter()
    pending: dict[str, asyncio.Future] = {}
    control = {"bypass": False}
    headers = {"X-Gateway-Token": token}

    def authorized(request: Request) -> bool:
        return hmac.compare_digest(request.headers.get("x-gateway-token", "").encode(), token.encode())

    async def forward(raw: bytes, key: str, kind: str) -> tuple[int, dict]:
        counts["paid"] += 1
        try:
            reply = await http.post("/v1/generate", content=raw, headers={**headers, "Content-Type": "application/json"})
            body = reply.json()
        except (httpx.HTTPError, ValueError) as error:
            counts["failed"] += 1
            return 502, {"error_type": type(error).__name__}
        if reply.status_code == 200 and body.get("status") == "completed":
            for name in USAGE:
                usage[name] += int((body.get("usage") or {}).get(name) or 0)
            store.add(key, kind, body)
        else:
            counts["failed"] += 1
        return reply.status_code, body

    @app.get("/health")
    async def health():
        return {"status": "ok", "mode": mode, "recorded": len(store.first), **counts}

    @app.get("/v1/replay/stats")
    async def stats():
        return {"mode": mode, "bypass": control["bypass"], "recorded_requests": len(store.first), "counts": dict(counts),
                "paid_usage": dict(usage), "unseen_by_kind": dict(unseen)}

    @app.post("/v1/replay/control")
    async def set_control(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        control["bypass"] = bool((await request.json()).get("bypass"))
        return control

    @app.get("/v1/status")
    async def status(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        try:
            return (await http.get("/v1/status", headers=headers)).json()
        except (httpx.HTTPError, ValueError):
            return {"counters": dict(counts), "today": None}

    @app.get("/v1/capabilities")
    async def capabilities(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if CAPABILITIES not in store.first:
            reply = await http.get("/v1/capabilities", headers=headers)
            reply.raise_for_status()
            store.add(CAPABILITIES, CAPABILITIES, reply.json())
        return store.first[CAPABILITIES]

    @app.post("/v1/generate")
    async def generate(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            return JSONResponse({"error": "body too large"}, status_code=413)
        try:
            body = json.loads(raw)
            key, kind = request_key(body), str(body.get("route_id"))
        except (ValueError, AttributeError):
            return JSONResponse({"error": "invalid request"}, status_code=400)
        if requests is not None:
            with requests.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps({"at": time.time(), "key": key} | {name: body.get(name) for name in KEY_FIELDS},
                                        ensure_ascii=False) + "\n")
        if not control["bypass"]:
            if key in pending:  # the same request is on its way for another turn: wait for it instead of paying twice
                await asyncio.wait([pending[key]])
            if key in store.first:
                counts["replayed"] += 1
                return store.first[key]
        unpaid = mode == "replay" or body.get("request_id") in unpaid_steps
        if unpaid or (max_paid_calls and counts["paid"] >= max_paid_calls):
            counts["refused"] += 1
            unseen[kind] += 1
            return JSONResponse({"error": "not recorded" if unpaid else "paid call limit reached"}, status_code=429)
        task = asyncio.ensure_future(forward(raw, key, kind))
        pending[key] = task
        try:
            status_code, answer = await asyncio.shield(task)  # a caller that gave up must not lose a call already paid for
        finally:
            task.add_done_callback(lambda done, key=key: pending.pop(key, None) if pending.get(key) is done else None)
        return JSONResponse(answer, status_code=status_code)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8026)
    parser.add_argument("--upstream", default="http://127.0.0.1:8025")
    parser.add_argument("--token-file", required=True, help="the sidecar's internal token file")
    parser.add_argument("--store", required=True)
    parser.add_argument("--mode", choices=("record", "replay"), default="replay", help="replay (default) never pays")
    parser.add_argument("--max-paid-calls", type=int, default=0, help="record mode: refuse after this many forwarded calls")
    parser.add_argument("--requests", type=Path, help="also append every request to this file")
    parser.add_argument("--unpaid-step", action="append", default=[], help="record mode: never pay for this step (its request_id)")
    args = parser.parse_args()
    if args.mode == "record" and args.max_paid_calls <= 0:
        sys.exit("record mode needs --max-paid-calls: state the most calls this run may pay for")
    import uvicorn
    token = Path(args.token_file).read_text(encoding="ascii").strip()
    app = create_app(Store(Path(args.store)), args.upstream, token, mode=args.mode, max_paid_calls=args.max_paid_calls,
                     requests=args.requests, unpaid_steps=frozenset(args.unpaid_step))
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
