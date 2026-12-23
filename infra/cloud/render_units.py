"""Render the systemd units for one runtime profile (default: cloud) from infra/profiles/<name>.toml.

  python infra/cloud/render_units.py --profile cloud --root /opt/campus247 --user campus247 --out /etc/systemd/system

The profile stays the single source for worker count, in-flight limit, provider concurrency, gateway port and caps; the
units only carry what the profile says. Nothing secret is written: units read /etc/campus247/campus247.env
(created by install.sh, mode 0640, not part of the repository).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from runtime_profile import Profile, load_profile  # noqa: E402

COMMON = """[Service]
User={user}
Group={user}
WorkingDirectory={root}
EnvironmentFile=/etc/campus247/campus247.env
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths={root}/infra/local {root}/data {root}/.tooling {root}/evals/results
Restart=on-failure
RestartSec=3
LimitNOFILE=65536
"""


# The index that passed the gate of 23 December 2026 (20261223-last) and is the one infra/gcp/make_bundle.py packs. It belongs to the
# release served since November: the API keeps it for that release and, after a newer publication, swaps to the snapshot the
# knowledge registry names READY.
INDEX = "data/rag_v2_index/embedded-layout-20261223f"


def units(profile: Profile, root: str, user: str, python: str, node: str) -> dict[str, str]:
    common = COMMON.format(user=user, root=root)
    python_cmd = f"{python} -B -u"
    extra_ports = [18090 + number for number in range(1, profile.embedding_servers)]   # 18081 is the main server, 18082 its reranker, 18083 voice
    embedding_units = " ".join(f"campus247-embedding-{port}.service" for port in extra_ports)
    pool = f"""
# The API shares the questions between these embedding servers; one that is down is passed over.
Environment=CAMPUS247_EMBEDDING_PORTS={",".join(map(str, [18081, *extra_ports]))}""" if extra_ports else ""
    return {
        **{f"campus247-embedding-{port}.service": f"""[Unit]
Description=Campus 24/7 one more embedding server (port {port})
After=network.target
{common}
ExecStart=/bin/bash {root}/infra/cloud/start_models.sh {python} {root} {port}
TimeoutStartSec=300
ExecStartPost=/bin/bash -c 'for i in $$(seq 1 280); do (echo > /dev/tcp/127.0.0.1/{port}) 2>/dev/null && exit 0; sleep 1; done; exit 1'

[Install]
WantedBy=multi-user.target
""" for port in extra_ports},
        "campus247-models.service": f"""[Unit]
Description=Campus 24/7 embedding and reranker model server
After=network.target
{common}
# State directory is created by install.sh; the predecessor is the retained models state it continues.
# Run through bash: a checkout or bundle made on Windows does not keep the executable bit (status 203/EXEC otherwise).
ExecStart=/bin/bash {root}/infra/cloud/start_models.sh {python} {root}
TimeoutStartSec=300
# Active only when the server really answers, so units ordered after it never start against a model server still loading.
ExecStartPost=/bin/bash -c 'for i in $$(seq 1 280); do (echo > /dev/tcp/127.0.0.1/18082) 2>/dev/null && exit 0; sleep 1; done; exit 1'

[Install]
WantedBy=multi-user.target
""",
        "campus247-gateway.service": f"""[Unit]
Description=Campus 24/7 paid-provider gateway sidecar (owns the ledger lease and the daily cap)
After=network.target
{common}
ExecStart={python_cmd} scripts/gateway_sidecar.py serve --port {profile.gateway_port} --concurrency {profile.provider_concurrency} --daily-usd-cap {profile.daily_usd_cap} --daily-call-cap {profile.daily_call_cap}
TimeoutStartSec=300
# The API reads the sidecar's token file at start: wait until the sidecar has written it and answers.
ExecStartPost=/bin/bash -c 'for i in $$(seq 1 120); do curl -sf http://127.0.0.1:{profile.gateway_port}/health >/dev/null && exit 0; sleep 1; done; exit 1'

[Install]
WantedBy=multi-user.target
""",
        "campus247-api.service": f"""[Unit]
Description=Campus 24/7 API ({profile.api_workers} workers)
After=network.target postgresql@17-campus247.service campus247-models.service campus247-gateway.service clamav-daemon.service
# Wants, not Requires: with Requires every `systemctl restart campus247-gateway` restarted the API too, and the whole
# site answered 502 for about a minute (failure test under load, 2026-12-16). Without the gateway only chat stops:
# provider calls go nowhere else, so answers fail closed.
# Without the scanner the API still starts (chat does not need it) but every upload is refused: they fail closed.
Wants=campus247-gateway.service campus247-models.service clamav-daemon.service campus247-asr.service{" " + embedding_units if extra_ports else ""}
{common}
Environment=CAMPUS247_RAG_ENGINE=v2
# Learning materials (owner decision 2026-12-07: on). Loaded only when CAMPUS_LEARNING_CONFIG (environment file) names a config
# made by infra/cloud/install_learning.sh: synthetic accounts, SQLite store, uploads scanned by the packaged clamd. Its OCR and
# PowerPoint sandboxes are Windows/WSL builds, so accessible text and slide renditions stay unconfigured here.
Environment=CAMPUS_LEARNING_ENABLED=true
Environment=CAMPUS247_PROFILE={profile.name}
# Alerts raised inside the API (backup, spend, error rate, quality) go to the same channels as the watchdog's. Optional file.
EnvironmentFile=-/etc/campus247/alerts.env
Environment=CAMPUS247_BACKUP_DIR=/var/backups/campus247
Environment=CAMPUS247_SCANNER_SOCKET=/run/clamav/clamd.ctl
Environment=CAMPUS247_SCANNER_MAX_DATABASE_AGE_HOURS=72
SupplementaryGroups=clamav
Environment=CAMPUS247_RAG_V2_INDEX={root}/{INDEX}
Environment=CAMPUS247_CHAT_MAX_IN_FLIGHT={profile.max_in_flight_per_worker}
Environment=CAMPUS247_RATE_LIMIT_STORE=postgres{pool}
# One BLAS thread per worker. numpy's OpenBLAS otherwise starts a spinning thread per core in every worker for the
# query-vector product (a few ms on one core): at 1000 load-test users on 16 vCPU the API used 12-13 cores with
# its default and 3-4 with this, and chat p95 fell from 10.5 s to 6.1 s (docs/LOAD_CAPACITY_PLAN_20261216.md).
Environment=OPENBLAS_NUM_THREADS=1
Environment=OMP_NUM_THREADS=1
Environment=CAMPUS247_GATEWAY_URL=http://127.0.0.1:{profile.gateway_port}
Environment=CAMPUS247_GATEWAY_TOKEN_FILE={root}/infra/local/public-rag-20261013/gateway-sidecar.token
# Image questions (input.image): the distribution's Tesseract with the Vietnamese language pack (apt tesseract-ocr-vie).
Environment=CAMPUS247_INPUT_OCR_TESSERACT=/usr/bin/tesseract
ExecStart={python_cmd} scripts/knowledge_platform.py serve --generation --port 8015 --frontend-port 3015{f' --workers {profile.api_workers}' if profile.api_workers > 1 else ''}
TimeoutStartSec=300
# When one worker fails during startup, uvicorn stops the parent with exit status 0 (by design since 0.30), which
# Restart=on-failure does not restart: the API stayed down on 2026-12-16. Restart after any exit; `systemctl stop` still stops.
Restart=always
# The workers are children of this process; stop them all together.
KillMode=control-group

[Install]
WantedBy=multi-user.target
""",
        # Reads every document that is uploaded or crawled, publishes it and rebuilds the index: `scripts/knowledge_platform.py worker`.
        # Until 2026-12-22 the kit had no unit for it, so on a server uploads stayed at "Đang xử lý" and no crawl ever ran.
        "campus247-worker.service": f"""[Unit]
Description=Campus 24/7 knowledge worker (documents, crawl sources, retrieval index)
After=network.target postgresql@17-campus247.service campus247-models.service campus247-gateway.service clamav-daemon.service
# It waits by itself for the model server and the scanner, so neither has to be up first and neither stops it.
Wants=campus247-models.service clamav-daemon.service
{common}
Environment=CAMPUS247_RAG_ENGINE=v2
Environment=CAMPUS247_PROFILE={profile.name}
Environment=CAMPUS247_SCANNER_SOCKET=/run/clamav/clamd.ctl
Environment=CAMPUS247_SCANNER_MAX_DATABASE_AGE_HOURS=72
SupplementaryGroups=clamav
Environment=CAMPUS247_RAG_V2_INDEX={root}/{INDEX}
# Scanned pages: the distribution's Tesseract with the Vietnamese language pack, as for image questions in the API.
Environment=CAMPUS247_OCR_TESSERACT=/usr/bin/tesseract
# Below this much free memory the next document waits, so that a large file never takes the memory of the chat.
Environment=CAMPUS247_WORKER_MIN_FREE_MB={profile.reserve_mb}
Environment=OPENBLAS_NUM_THREADS=1
Environment=OMP_NUM_THREADS=1
Environment=CAMPUS247_GATEWAY_URL=http://127.0.0.1:{profile.gateway_port}
Environment=CAMPUS247_GATEWAY_TOKEN_FILE={root}/infra/local/public-rag-20261013/gateway-sidecar.token
ExecStart={python_cmd} scripts/knowledge_platform.py worker
Restart=always
# Ends the document or crawl at work first; what is cut off is taken up again at the next start.
TimeoutStopSec=90
# Only the worker gets the signal to stop: it ends its own index build and writes down that it was stopped. When the build gets the
# signal as well it dies first and counts as one that failed, and the next one waits.
KillMode=mixed
# The chat comes first: the worker only gets the processor and the disk when they are free, and is the first to go when memory runs out.
Nice=10
IOSchedulingClass=idle
OOMScoreAdjust=500

[Install]
WantedBy=multi-user.target
""",
        "campus247-frontend.service": f"""[Unit]
Description=Campus 24/7 web frontend (internal, behind the HTTPS proxy)
After=network.target
{common}
Environment=CAMPUS247_NODE={node}
ExecStart={python_cmd} scripts/knowledge_platform_frontend.py serve --name ${{CAMPUS247_FRONTEND_NAME}} --port 3015

[Install]
WantedBy=multi-user.target
""",
        # Voice questions (input.voice): loopback speech recognition, own venv (.tooling/asr-20261126, built by infra/cloud/install_asr.sh
        # from infra/cloud/asr-requirements.lock.txt). The model loads on the first request only while free RAM >= asr_mb + 500 MB.
        "campus247-asr.service": f"""[Unit]
Description=Campus 24/7 speech recognition (voice questions, loopback only)
After=network.target
{common}
ExecStart={root}/.tooling/asr-20261126/.venv/bin/python -B -u scripts/serve_asr.py serve --profile {profile.name} --port 18083
TimeoutStartSec=120

[Install]
WantedBy=multi-user.target
""",
        # Started by campus247-retrieval-check.timer. Same user, sandbox and index as the API, so its LATEST.json lands
        # in evals/results/nightly where the operations page reads it. No answer is generated, no paid call.
        "campus247-retrieval-check.service": f"""[Unit]
Description=Campus 24/7 nightly retrieval check (does the index still find the right passages?)
After=campus247-models.service campus247-api.service
OnFailure=campus247-alert@%n.service
{common}
Type=oneshot
# A skipped or failed check is reported in LATEST.json and by the alerts; it is not retried in a loop.
Restart=no
Environment=CAMPUS247_RAG_V2_INDEX={root}/{INDEX}
ExecStart={python} -B {root}/evals/runners/nightly_retrieval.py run --trigger schedule
# The check shares the embedding and rerank servers with real users: keep it at the back of the queue.
Nice=15
IOSchedulingClass=idle
TimeoutStartSec=2h
""",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", default="cloud")
    parser.add_argument("--root", default="/opt/campus247")
    parser.add_argument("--user", default="campus247")
    parser.add_argument("--python", default="/opt/campus247/.venv/bin/python")
    parser.add_argument("--node", default="/usr/bin/node")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    profile = load_profile(args.profile)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, text in units(profile, args.root, args.user, args.python, args.node).items():
        (out / name).write_text(text, encoding="utf-8")
        print("wrote", out / name)


if __name__ == "__main__":
    main()
