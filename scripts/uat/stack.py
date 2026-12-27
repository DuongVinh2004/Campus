"""TEST ONLY. The whole application on this machine, on a copy of its data, so that a test may write, break and restart anything.

  <python with openpyxl> -B -X utf8 scripts/uat/stack.py up [--web <frontend name>] [--index <folder>] [--worker] [--only api,web]
  ... stack.py status | down [api] | restart api

Run it from a checkout that holds its own copy of the state (database cluster, stores, index): it refuses the checkout that holds the
owner's data. Real here: PostgreSQL, the search models, the API, the built web, the document worker. Stand-ins: the model provider
(fake_gateway.py) and the virus scanner (a small server that speaks clamd's protocol and calls the EICAR test file infected).
`down` ends only what `up` started and wrote down.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import socketserver
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "evals/runners")]
from local_root import local_root  # noqa: E402

WORK = ROOT / "var/e2e"
STATE = ROOT / "infra/local/knowledge-platform-20261023"
LEARNING = ROOT / "infra/local/learning-materials-20261104-01"
RECORD = WORK / "stack.json"
PORTS = {"postgres": 55437, "embed": 18081, "rerank": 18082, "gateway": 8025, "scanner": 33100, "web": 3015, "api": 8015}
STARTED: dict[str, subprocess.Popen] = {}
FLAGS = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
EICAR = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
SERVED = {"CAMPUS247_PROFILE": "audit", "CAMPUS247_RAG_ENGINE": "v2", "CAMPUS247_RAG_CURRICULUM_GRAPH": "on",
          "CAMPUS247_RAG_APPLICABILITY_CONCLUSION": "on", "CAMPUS247_MERGED_CLASSIFY": "off", "CAMPUS247_RATE_LIMIT_STORE": "postgres",
          "CAMPUS_LEARNING_AI_ENABLED": "true",
          **{f"CAMPUS247_AGENT_{name}": "on" for name in ("PLANNER", "RULES", "KNOWLEDGE_OPS", "STAFF_BRIEF", "POLICY_EXPLAINER", "MCP", "TIMETABLE")}}


def listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def owners() -> dict[int, int]:
    found = {}
    for line in subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, check=True).stdout.splitlines():
        part = line.split()
        if len(part) == 5 and part[3] == "LISTENING":
            found[int(part[1].rsplit(":", 1)[1])] = int(part[4])
    return found


def alive(pid: int) -> bool:
    """Whether a program without a port of its own (the worker) is still there."""
    if not pid:  # never started; on Windows 0 is the system's own idle process
        return False
    if os.name != "nt":
        return Path(f"/proc/{pid}").exists()
    return f" {pid} " in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False).stdout


def recorded() -> dict:
    return json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else {}


def spawn(name: str, command: list[str], env: dict[str, str] | None = None, cwd: Path = ROOT) -> int:
    log = (WORK / f"{name}.log").open("ab")
    process = subprocess.Popen(command, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", **(env or {})}, stdout=log, stderr=log,
                               stdin=subprocess.DEVNULL, creationflags=FLAGS)
    RECORD.write_text(json.dumps({**recorded(), name: process.pid}), encoding="utf-8")
    STARTED[name] = process
    return process.pid


def wait(what: str, ready, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if ready():
                return
        except OSError:
            pass
        if what in STARTED and STARTED[what].poll() is not None:
            sys.exit(f"{what} stopped by itself: see {WORK / (what + '.log')}")
        time.sleep(0.3)
    sys.exit(f"{what} did not come up in {seconds:.0f} s: see {WORK / (what + '.log')}")


def health() -> dict:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8015/health/ready", timeout=10) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as refused:
        return json.loads(refused.read() or b"{}")


def pg_ctl(*args: str) -> None:
    tool = ROOT / ".tooling/knowledge-postgres-20261023"
    with (WORK / "pg_ctl.log").open("ab") as log:   # a pipe would stay open as long as the server lives
        subprocess.run([str(tool / "pgsql/bin/pg_ctl.exe"), "-D", str(tool / "cluster"), "-w", "-t", "40", *args], check=True, stdout=log,
                       stderr=log, stdin=subprocess.DEVNULL, creationflags=FLAGS)


def up(args) -> None:
    if (ROOT / ".git").is_dir():
        sys.exit("this is the main checkout, its data belongs to the owner: run from a worktree with its own copy")
    only = set(args.only.split(",")) if args.only else set(PORTS) | ({"worker"} if args.worker else set())
    WORK.mkdir(parents=True, exist_ok=True)
    main = local_root() if not (ROOT / "infra/local/rag-fixture/onnx-models-20261011-30").is_dir() else ROOT
    if "postgres" in only and not listening(PORTS["postgres"]):
        pg_ctl("-l", str(WORK / "postgres.log"), "-o", f"-h 127.0.0.1 -p {PORTS['postgres']} -c shared_buffers=128MB -c max_connections=30", "start")
        RECORD.write_text(json.dumps({**recorded(), "postgres": 0}), encoding="utf-8")
    if "embed" in only and not listening(PORTS["embed"]):   # the models are large and read only: served from where they are
        git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, check=True)
        main = Path(git.stdout.strip()).parent
        runs = sorted(main.glob("infra/local/campus-run-*/models"), key=lambda p: p.stat().st_mtime)
        state = main / f"infra/local/campus-run-{datetime.now():%Y%m%d-%H%M%S}"
        state.mkdir()
        spawn("models", [str(main / "infra/local/rag-fixture/.venv/Scripts/python.exe"), "-B", "-u", str(main / "scripts/serve_rag_models.py"),
                         "--state", str(state / "models"), "--predecessor", str(runs[-1]), "--accounting-only"], cwd=main)
    if "gateway" in only and not listening(PORTS["gateway"]):
        store = WORK / "replay-store.jsonl"
        spawn("gateway", [sys.executable, "-B", "-u", "scripts/uat/fake_gateway.py", "--port", str(PORTS["gateway"]), "--token-file",
                          "infra/local/public-rag-20261013/gateway-sidecar.token", "--log", str(WORK / "gateway-requests.jsonl"),
                          *(["--store", str(store)] if store.is_file() else [])])
    if "scanner" in only and not listening(PORTS["scanner"]):
        spawn("scanner", [sys.executable, "-B", "-u", __file__, "scanner"])
    if "web" in only and not listening(PORTS["web"]):
        name = args.web or max((p for p in STATE.glob("frontend-knowledge-*") if (p / ".next/BUILD_ID").is_file()), key=lambda p: p.stat().st_mtime).name
        spawn("web", [sys.executable, "-B", "scripts/knowledge_platform_frontend.py", "serve", "--name", name, "--port", str(PORTS["web"])])
    for name in ("embed", "rerank", "gateway", "scanner", "web"):
        if name in only:
            wait(name, lambda port=PORTS[name]: listening(port), 150)
    index = args.index or sorted((ROOT / "data/rag_v2_index").glob("*/manifest.json"))[-1].parent.relative_to(ROOT).as_posix()
    served = {**SERVED, "CAMPUS247_RAG_V2_INDEX": str(ROOT / index), "CAMPUS247_SCANNER_PORT": str(PORTS["scanner"]),
              "CAMPUS_LEARNING_CONFIG": str(args.learning or LEARNING / "config-clamd-20261117.json"),
              "CAMPUS247_GATEWAY_URL": f"http://127.0.0.1:{PORTS['gateway']}", "CAMPUS247_AI_TURNS_PER_PERSON": str(args.turns),
              "CAMPUS247_GATEWAY_TOKEN_FILE": str(ROOT / "infra/local/public-rag-20261013/gateway-sidecar.token")}
    if "api" in only and not listening(PORTS["api"]):
        spawn("api", [sys.executable, "-B", "-u", "scripts/knowledge_platform.py", "serve", "--generation", "--port", str(PORTS["api"]),
                      "--frontend-port", str(PORTS["web"]), *(["--workers", str(args.api_workers)] if args.api_workers > 1 else [])], served)
        wait("api", lambda: listening(PORTS["api"]), 120)
        wait("api", lambda: (health().get("rag_v2") or {}).get("warm") in ("ready", "failed"), 120)
    if "worker" in only and not alive(recorded().get("worker", 0)):
        scope = STATE / f"resume-{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
        scope.mkdir()
        spawn("worker", [sys.executable, "-B", "-u", "scripts/knowledge_platform.py", "worker", "--worker-heartbeat", str(scope / "worker-health.jsonl")], served)
    status()


def status() -> None:
    live = owners()
    print(json.dumps({name: live.get(port) for name, port in PORTS.items()} | {k: v for k, v in recorded().items() if k in ("worker", "models")}))
    if PORTS["api"] in live:
        ready = health()
        rag = ready.get("rag_v2") or {}
        print(ready.get("status"), {k: rag.get(k) for k in ("enabled", "warm", "stale", "unit_count")},
              [d for d in ready.get("dependencies", []) if isinstance(d, dict) and d.get("status") not in ("ok", "ready", "up")])


def down(names: list[str]) -> None:
    mine = recorded()
    for name in names or [n for n in mine if n != "postgres"]:
        if name in mine and mine[name]:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(mine.pop(name))], capture_output=True, check=False)
            print("stopped", name)
    if "postgres" in mine and (not names or "postgres" in names):
        pg_ctl("-m", "fast", "stop")
        mine.pop("postgres")
        print("stopped postgres")
    RECORD.write_text(json.dumps(mine), encoding="utf-8")


class Scan(socketserver.BaseRequestHandler):
    """clamd's zPING, zVERSION and zINSTREAM."""

    def exactly(self, size: int) -> bytes:
        data = b""
        while len(data) < size and (part := self.request.recv(min(65536, size - len(data)))):
            data += part
        return data

    def handle(self) -> None:
        command = b""
        while not command.endswith((b"\0", b"\n")) and (part := self.request.recv(1)):
            command += part
        command = command.strip(b"\0\n")
        if command in (b"zPING", b"PING", b"nPING"):
            self.request.sendall(b"PONG\0")
        elif command.endswith(b"VERSION"):
            self.request.sendall(f"ClamAV 1.4.3/27800/{datetime.now():%a %b %d %H:%M:%S %Y}\0".encode())
        elif command.endswith(b"INSTREAM"):
            tail, infected = b"", False
            while size := struct.unpack("!L", self.exactly(4))[0]:
                block = self.exactly(size)
                infected |= EICAR in tail + block
                tail = block[-64:]
            self.request.sendall(b"stream: Eicar-Test-Signature FOUND\0" if infected else b"stream: OK\0")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("up", "down", "restart", "status", "scanner"))
    parser.add_argument("names", nargs="*")
    parser.add_argument("--web")
    parser.add_argument("--index")
    parser.add_argument("--learning", type=Path)
    parser.add_argument("--only", default="")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--api-workers", type=int, default=1)
    parser.add_argument("--turns", type=int, default=0, help="questions a person may ask in 24 hours, 0 = no limit")
    args = parser.parse_args()
    if args.command == "scanner":
        socketserver.ThreadingTCPServer.allow_reuse_address = True
        socketserver.ThreadingTCPServer(("127.0.0.1", PORTS["scanner"]), Scan).serve_forever()
    elif args.command == "up":
        up(args)
    elif args.command == "restart":
        down(args.names)
        args.only = ",".join(args.names)
        up(args)
    elif args.command == "down":
        down(args.names)
    else:
        status()


if __name__ == "__main__":
    main()
