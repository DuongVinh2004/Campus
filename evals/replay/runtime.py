"""Start and stop the runtime that evaluations measure: production's RAG settings, with the recorder in front of the paid gateway.

  API 8015 -> recorder 8026 -> gateway sidecar 8025 -> provider       (no frontend, no document worker, no scanner)

  <fixture venv>/python.exe -B evals/replay/runtime.py start                                     pays for nothing (replay only)
  <fixture venv>/python.exe -B evals/replay/runtime.py start --max-paid-calls 1200 --usd-cap 1.00
  <fixture venv>/python.exe -B evals/replay/runtime.py stats | stop

Two separate limits hold the spend: the recorder refuses after --max-paid-calls, the sidecar refuses at --usd-cap for the day.
The embedding and reranker servers (scripts/serve_rag_models.py) must already be up. `stop` ends only what `start` started.
The API runs a copy of this checkout's code (kept in the run's folder), so a branch in a worktree is measured before it is merged;
the launch scripts and the data come from the main checkout (see local_root.py). `--index` serves another index folder of that checkout.
That folder is the one measured: the API's hot reload, which would replace an index built for another release by the one registered for the
release in the database, is off, and `start` fails when the folder was built for another release.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(HERE / "evals/runners")]
from local_root import local_root  # noqa: E402

ROOT = local_root()
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "services/api/src"), str(ROOT / "data/rag_v2_vendor")]

INDEX = "data/rag_v2_index/embedded-layout-20261223f"  # this code's index, built for the release of the local database
# Production's answer settings (infra/cloud/campus247.env.example). The one difference: the shadow classifier is off, because it
# makes one more paid call per turn that is only logged and never changes an answer.
ANSWER_SETTINGS = {"CAMPUS247_RAG_ENGINE": "v2", "CAMPUS247_RAG_CURRICULUM_GRAPH": "on",
                   "CAMPUS247_RAG_APPLICABILITY_CONCLUSION": "on", "CAMPUS247_MERGED_CLASSIFY": "off",
                   "CAMPUS247_AGENT_PLANNER": "on", "CAMPUS247_AGENT_RULES": "on", "CAMPUS247_AGENT_TIMETABLE": "off"}
STORE = ROOT / "evals/results/replay/store.jsonl"  # paid answers: kept with the other local data, so removing a worktree does not lose them
RECORD = ROOT / "infra/local/eval-runtime.json"
API, SIDECAR, RECORDER = 8015, 8025, 8026


def _token(launcher) -> str:
    return launcher.GATEWAY_TOKEN.read_text(encoding="ascii").strip()


def serves(health: dict, manifest: dict) -> bool:
    """Whether what the API says of its index is the index of this manifest, built for the release the database serves."""
    return not health.get("stale") and health.get("unit_count") in (None, manifest["unit_count"])


def start(args) -> None:
    import httpx
    import knowledge_platform_runtime as launcher
    from runtime_profile import load_profile
    busy = [port for port in (API, SIDECAR, RECORDER) if launcher.listening(port)]
    if busy:
        sys.exit(f"ports {busy} are in use: stop that runtime first, or an evaluation would measure something else")
    launcher.model_identity()
    profile = load_profile("local")
    scope = ROOT / f"infra/local/eval-runtime-{datetime.now():%Y%m%dT%H%M%S}"
    scope.mkdir()
    started: dict[str, int] = {}
    if not launcher.listening(launcher.DB_PORT):
        with (scope / "postgres-control.log").open("xb") as log:
            subprocess.run([str(launcher.PGROOT / "bin/pg_ctl.exe"), "-D", str(launcher.CLUSTER), "-l", str(scope / "postgres.log"),
                            "-o", f"-h 127.0.0.1 -p {launcher.DB_PORT} -c shared_buffers={profile.pg_shared_buffers} "
                                  f"-c max_connections={profile.pg_max_connections} -c log_min_error_statement=panic",
                            "-w", "-t", "30", "start"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True,
                           creationflags=launcher.HIDDEN)
        started["postgres"] = 0

    def run(name: str, command: list[str], ready, seconds: int, env: dict | None = None) -> None:
        with (scope / f"{name}.log").open("xb") as log:
            process = subprocess.Popen([sys.executable, "-B", "-u", *command], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, creationflags=launcher.HIDDEN, env={**os.environ, **(env or {})})
        started[name] = process.pid
        RECORD.write_text(json.dumps({"scope": str(scope), "started": started}), encoding="utf-8")
        launcher.wait_for(process, ready, seconds=seconds)

    def answers(port: int) -> bool:
        httpx.get(f"http://127.0.0.1:{port}/health", trust_env=False, timeout=3).raise_for_status()
        return True

    def serving() -> bool:
        """The API is ready and answers from the index asked for."""
        served = httpx.get(f"http://127.0.0.1:{API}/health/ready", trust_env=False, timeout=10).json().get("rag_v2") or {}
        built = json.loads((ROOT / args.index / "manifest.json").read_text(encoding="utf-8"))
        if not serves(served, built):
            stop(args)
            sys.exit(f"{args.index} was built for generation {built.get('generation')}, the database serves another release: "
                     "build it again for this one (.claude/skills/campus247/references/verification.md)")
        launcher.api_state(engine="v2")
        return True

    # A copy, so that editing the branch while a run is going on cannot change what is being measured.
    code = scope / "code"
    shutil.copytree(HERE / "services/api/src/campus247", code / "campus247", ignore=shutil.ignore_patterns("__pycache__"))
    paid = args.max_paid_calls > 0
    # The recorder counts this run's paid calls; the sidecar's own call cap counts the whole day, so it is only used to pay nothing.
    run("gateway", ["scripts/gateway_sidecar.py", "serve", "--port", str(SIDECAR), "--concurrency", "16",
                    "--daily-usd-cap", args.usd_cap, "--daily-call-cap", "0" if paid else "1"],
        lambda: launcher.gateway_ready(SIDECAR), 120)
    run("recorder", [str(HERE / "evals/replay/gateway_replay.py"), "--port", str(RECORDER), "--token-file", str(launcher.GATEWAY_TOKEN),
                     "--store", str(args.store), "--mode", "record" if paid else "replay",
                     "--max-paid-calls", str(args.max_paid_calls),
                     *(["--requests", str(scope / "requests.jsonl")] if args.keep_requests else []),
                     *(word for step in args.unpaid_step for word in ("--unpaid-step", step))], lambda: answers(RECORDER), 60)
    run("api", ["scripts/knowledge_platform.py", "serve", "--generation", "--port", str(API)],
        serving, 240,
        {**ANSWER_SETTINGS, "CAMPUS247_PROFILE": "local", "CAMPUS247_RAG_V2_INDEX": str(ROOT / args.index), "CAMPUS247_RAG_V2_HOT_RELOAD": "0",
         "CAMPUS247_CHAT_MAX_IN_FLIGHT": str(profile.max_in_flight_per_worker), "CAMPUS247_RATE_LIMIT_STORE": "postgres",
         "CAMPUS247_AI_TURNS_PER_PERSON": "0",  # one account asks the whole set
         "CAMPUS247_GATEWAY_URL": f"http://127.0.0.1:{RECORDER}", "CAMPUS247_GATEWAY_TOKEN_FILE": str(launcher.GATEWAY_TOKEN),
         "CAMPUS_LEARNING_ENABLED": "false", "CAMPUS247_EVAL_SOURCE": str(code),
         "CAMPUS247_EVAL_MAIN_SOURCE": str(ROOT / "services/api/src"),
         "PYTHONPATH": os.pathsep.join((str(HERE / "evals/replay/branch_code"), str(ROOT / "data/rag_v2_vendor"))),
         # Same text in, same request out: a set must not come out in another order after a restart.
         "PYTHONHASHSEED": "0"})
    print(json.dumps({"ready": True, "mode": "record" if paid else "replay", "scope": str(scope), "started": started}))


def stats(_args) -> None:
    import httpx
    import knowledge_platform_runtime as launcher
    headers = {"X-Gateway-Token": _token(launcher)}
    for name, url in (("recorder", f"http://127.0.0.1:{RECORDER}/v1/replay/stats"), ("sidecar", f"http://127.0.0.1:{SIDECAR}/v1/status")):
        print(name, json.dumps(httpx.get(url, headers=headers, trust_env=False, timeout=5).json()))


def stop(_args) -> None:
    import knowledge_platform_runtime as launcher
    if not RECORD.exists():
        sys.exit("nothing recorded as started")
    started = json.loads(RECORD.read_text(encoding="utf-8"))["started"]
    script = {"api": "knowledge_platform.py", "recorder": "gateway_replay.py", "gateway": "gateway_sidecar.py"}
    for name in ("api", "recorder", "gateway"):
        pid = started.get(name)
        if not pid:
            continue
        # A process id can be reused after a restart: end it only while it is still the program that was started.
        query = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"
        line = subprocess.run(["powershell.exe", "-NoProfile", "-Command", query], capture_output=True, text=True,
                              creationflags=launcher.HIDDEN).stdout
        if script[name] in line:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=launcher.HIDDEN)
            print("stopped", name)
    if "postgres" in started and launcher.listening(launcher.DB_PORT):
        time.sleep(1)
        subprocess.run([str(launcher.PGROOT / "bin/pg_ctl.exe"), "-D", str(launcher.CLUSTER), "-m", "fast", "-w", "stop"],
                       capture_output=True, creationflags=launcher.HIDDEN)
        print("stopped postgres")
    RECORD.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("start", "stats", "stop"))
    parser.add_argument("--max-paid-calls", type=int, default=0, help="0 (default) = replay only, nothing is paid")
    parser.add_argument("--usd-cap", default="0.50", help="the sidecar refuses once today's spend reaches this")
    parser.add_argument("--store", type=Path, default=STORE)
    parser.add_argument("--index", default=INDEX, help="index folder, relative to the main checkout")
    parser.add_argument("--keep-requests", action="store_true", help="write every request to requests.jsonl in the run's folder")
    parser.add_argument("--unpaid-step", action="append", default=[], help="never pay for this step, e.g. rag_v2_generation")
    args = parser.parse_args()
    {"start": start, "stats": stats, "stop": stop}[args.command](args)


if __name__ == "__main__":
    main()
