"""Deployment kit: rendered units follow the profile, backup round-trips, ledger compaction never loses a byte."""
import io
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import time
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "infra/cloud"))

import backup as backup_tool  # noqa: E402
import compact_ledgers as compactor  # noqa: E402
import render_units  # noqa: E402
from runtime_profile import load_profile  # noqa: E402


def render(profile="cloud"):
    return render_units.units(load_profile(profile), "/opt/campus247", "campus247", "/opt/campus247/.venv/bin/python",
                              "/usr/local/bin/node")


def install_scripts() -> str:
    """install.sh and the part of it that deploy.py runs as well."""
    return "".join((ROOT / "infra/cloud" / name).read_text(encoding="utf-8") for name in ("install.sh", "install_units.sh"))


def test_units_carry_the_profile_values():
    cloud, units = load_profile("cloud"), render()
    api = units["campus247-api.service"]
    assert f"--workers {cloud.api_workers}" in api and f"CAMPUS247_CHAT_MAX_IN_FLIGHT={cloud.max_in_flight_per_worker}" in api
    assert "CAMPUS247_RATE_LIMIT_STORE=postgres" in api and "CAMPUS247_GATEWAY_URL=http://127.0.0.1:8025" in api
    # Spinning OpenBLAS threads in every worker took most of the API's CPU under load (2026-12-16).
    assert "Environment=OPENBLAS_NUM_THREADS=1" in api and "Environment=OMP_NUM_THREADS=1" in api
    gateway = units["campus247-gateway.service"]
    assert f"--concurrency {cloud.provider_concurrency}" in gateway and f"--daily-usd-cap {cloud.daily_usd_cap}" in gateway
    assert float(cloud.daily_usd_cap) > 0 and f"--daily-call-cap {cloud.daily_call_cap}" in gateway


def test_the_model_server_is_up_when_it_answers_not_when_its_port_is_open():
    # The port of the process that is ending stays open for a moment: on 25 December 2026 the API then started without an index.
    models = render()["campus247-models.service"]
    assert "curl -sf -m 3 http://127.0.0.1:18082/info" in models and "/dev/tcp" not in models


def test_the_kit_runs_the_background_worker_with_what_it_needs():
    # Until 2026-12-22 no unit ran `knowledge_platform.py worker`: on a server uploads never left "Đang xử lý" and no crawl ran.
    cloud, units = load_profile("cloud"), render()
    worker, api = units["campus247-worker.service"], units["campus247-api.service"]
    assert "ExecStart=/opt/campus247/.venv/bin/python -B -u scripts/knowledge_platform.py worker\n" in worker
    # It refuses files it cannot scan, embeds with the same model server and builds beside the index the API loads.
    for line in ("Environment=CAMPUS247_SCANNER_SOCKET=/run/clamav/clamd.ctl", "SupplementaryGroups=clamav"):
        assert line in worker and line in api, line
    index = next(line for line in api.splitlines() if line.startswith("Environment=CAMPUS247_RAG_V2_INDEX="))
    assert index in worker
    assert "Environment=CAMPUS247_OCR_TESSERACT=/usr/bin/tesseract" in worker
    # A small server: it waits while memory is short, and it is the one to stop when there is none left.
    assert f"Environment=CAMPUS247_WORKER_MIN_FREE_MB={cloud.reserve_mb}\n" in worker and "OOMScoreAdjust=500" in worker and "Nice=10" in worker
    assert "KillMode=mixed\n" in worker  # a stop ends the index build through the worker, which writes down that it did not fail
    assert "Restart=always" in worker and worker.count("Restart=always") == 1
    # Neither the model server nor the scanner has to be up first: the worker waits for them itself.
    assert "Requires=" not in worker and "Wants=campus247-models.service clamav-daemon.service" in worker
    install = install_scripts()
    enabled = next(line for line in install.splitlines() if "systemctl enable campus247-models" in line)
    failures = next(line for line in install.splitlines() if line.strip().startswith("for unit in campus247-api"))
    assert " campus247-worker " in enabled and " campus247-worker " in failures
    assert "tesseract-ocr-vie" in (ROOT / "infra/cloud/install_reader.sh").read_text(encoding="utf-8") and "install_reader.sh" in install


def test_units_keep_secrets_out_and_services_hardened():
    for name, text in render().items():
        assert "API_KEY" not in text.upper() and "PASSWORD" not in text.upper(), name
        assert "EnvironmentFile=/etc/campus247/campus247.env" in text and "NoNewPrivileges=true" in text
        assert "ProtectSystem=strict" in text and "0.0.0.0" not in text


def test_units_need_no_executable_bit_and_read_the_bundled_index():
    # A bundle made on Windows loses the executable bit, so scripts run through an interpreter, never directly.
    for name, text in render().items():
        for line in text.splitlines():
            if line.startswith("ExecStart="):
                assert not line.split("=", 1)[1].split()[0].endswith(".sh"), (name, line)
    # The API unit reads exactly the index the bundle packs by default.
    import re
    bundle = (ROOT / "infra/gcp/make_bundle.py").read_text(encoding="utf-8")
    index = re.search(r'add_argument\("--index", default="([^"]+)"\)', bundle).group(1)
    assert f"CAMPUS247_RAG_V2_INDEX=/opt/campus247/{index}\n" in render()["campus247-api.service"]


def test_kit_scripts_are_executable_in_git_and_in_the_bundle():
    # git archive and a checkout keep the git mode; a bundle made on Windows gets its mode from make_bundle.unix_mode.
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "--", "infra/cloud/*.sh", "infra/cloud/**/*.sh"],
                            check=True, capture_output=True, text=True).stdout.splitlines()
    assert listed and all(line.startswith("100755") for line in listed), [l for l in listed if not l.startswith("100755")]
    sys.path.insert(0, str(ROOT / "infra/gcp"))
    import make_bundle  # noqa: E402
    script, data = tarfile.TarInfo("infra/cloud/start_models.sh"), tarfile.TarInfo("scripts/x.py")
    script.mode = data.mode = 0o666
    assert make_bundle.unix_mode(script).mode == 0o755 and make_bundle.unix_mode(data).mode == 0o644


def test_every_timer_in_the_kit_is_installed_enabled_and_has_its_service():
    # campus247-retrieval-check.timer was in the kit but never installed, and its service could not see the index.
    install = install_scripts()
    rendered = render()
    for timer in sorted((ROOT / "infra/cloud").glob("*.timer")):
        service = timer.with_suffix(".service").name
        assert f"infra/cloud/{timer.name}" in install and f"enable --now {timer.stem}.timer" in install, timer.name
        assert service in rendered or (ROOT / "infra/cloud" / service).is_file(), service
    check = rendered["campus247-retrieval-check.service"]
    assert "CAMPUS247_RAG_V2_INDEX=/opt/campus247/data/rag_v2_index/" in check and "/evals/results" in check
    assert "timedatectl set-timezone" in install


def test_bundle_packs_every_tracked_directory_the_api_reads_at_start():
    sys.path.insert(0, str(ROOT / "infra/gcp"))
    import make_bundle  # noqa: E402
    for needed in ("config", "scripts", "services", "packages", "contracts", "infra/profiles", "infra/cloud"):
        assert needed in make_bundle.CODE, needed


def test_one_worker_profile_does_not_pass_workers_flag():
    units = render_units.units(replace(load_profile("local"), api_workers=1), "/r", "u", "/p", "/n")
    assert "--workers" not in units["campus247-api.service"]


def test_caddy_exposes_only_https_and_install_opens_only_22_and_443():
    caddy = (ROOT / "infra/cloud/Caddyfile.example").read_text(encoding="utf-8")
    # The API is the single browser origin (it serves /v1 and /health and proxies the pages); 3015 would 404 on both.
    assert "reverse_proxy 127.0.0.1:8015" in caddy
    # Only the content-hashed build files go straight to the frontend; every page, /v1 and /health still go to the API.
    assert caddy.count("reverse_proxy 127.0.0.1:3015") == 1
    assert "@static path /_next/static/*\n\thandle @static {\n\t\treverse_proxy 127.0.0.1:3015 {\n" in caddy
    assert "auto_https disable_redirects" in caddy
    # The proxy's wall stands just above the largest upload the API itself accepts.
    from campus247.presentation.middleware.body_limits import MIB, UPLOAD_ROUTES
    assert "request_body {\n\t\tmax_size 52MiB\n\t}" in caddy and 52 * MIB > max(limit for _, limit in UPLOAD_ROUTES)
    # The API sends nosniff and the referrer policy too: Caddy replaces them after the upstream answers, so each is sent once.
    assert "header {\n\t\tdefer\n\t\t-Server\n" in caddy
    install = install_scripts()
    assert "ufw allow 22/tcp" in install and "ufw allow 443/tcp" in install and "ufw allow 80" not in install
    assert "set -euo pipefail" in install


def make_runtime(root: Path):
    state, ledger = root / backup_tool.STATE_REL, root / backup_tool.LEDGER_REL
    state.mkdir(parents=True)
    ledger.mkdir(parents=True)
    (state / "owner-identity.json").write_text('{"x":1}', encoding="utf-8")
    (state / "confirmation-signing.key").write_text("k" * 64, encoding="ascii")
    (state / "notes.png").write_bytes(b"png")
    (state / "student-credentials.json").write_text('{"password":"plain"}')
    (state / "bootstrap-password.txt").write_text("plain")
    (state / "resume-20261115").mkdir()
    (state / "resume-20261115" / "api.log").write_text("log")
    (state / "artifacts").mkdir()
    (state / "artifacts" / "a.bin").write_bytes(b"artifact")
    db = sqlite3.connect(state / "conversations.sqlite3")
    db.execute("CREATE TABLE t(a)")
    db.execute("INSERT INTO t VALUES (42)")
    db.commit()
    db.close()
    (state / "local-connection.json").write_text(json.dumps(
        {"host": "127.0.0.1", "port": 1, "database": "d", "user": "u", "password": "p"}), encoding="utf-8")
    for i in range(10):
        (ledger / f"provider-{i:05d}-result.json").write_text(f"r{i}")
    (ledger / "authorized-cap.json").write_text("{}")


def fake_pg(calls):
    def run(tool, args, conn):
        calls.append((tool, args))
        if "-f" in args:
            Path(args[args.index("-f") + 1]).write_bytes(b"DUMP")
    return run


def test_backup_parts_are_verified_and_selective(tmp_path, monkeypatch):
    root = tmp_path / "rt"
    make_runtime(root)
    monkeypatch.setattr(backup_tool, "run_pg", fake_pg([]))
    monkeypatch.setattr(backup_tool, "LEDGER_KEEP", 4)
    folder = backup_tool.backup(root, tmp_path / "out", None, keep=14)
    manifest = backup_tool.verify(folder)
    with tarfile.open(folder / "state.tar.gz") as tar:
        names = set(tar.getnames())
    assert {"owner-identity.json", "artifacts/a.bin", "confirmation-signing.key"} <= names
    assert "notes.png" not in names and not any("resume-" in n or n.endswith(".sqlite3") for n in names)
    assert "student-credentials.json" not in names and "bootstrap-password.txt" not in names   # plaintext passwords stay out
    again = backup_tool.backup(root, tmp_path / "out2", None, keep=14, with_credentials=True)
    with tarfile.open(again / "state.tar.gz") as tar:
        assert "student-credentials.json" in set(tar.getnames())
    with tarfile.open(folder / "ledger.tar.gz") as tar:
        ledger = set(tar.getnames())
    assert "authorized-cap.json" in ledger and sum(n.startswith("provider-") for n in ledger) == 4
    assert "provider-00009-result.json" in ledger and "provider-00000-result.json" not in ledger
    (folder / "sqlite" / "conversations.sqlite3").write_bytes(b"tampered")
    with pytest.raises(SystemExit, match="checksum"):
        backup_tool.verify(folder)
    assert manifest["schema"] == "campus247-backup-v1"


def test_every_sqlite_store_in_the_state_directory_is_backed_up_and_restored(tmp_path, monkeypatch):
    # policy-rules.sqlite3 (and feature flags, gap reports, answer receipts) were missing from a fixed list and so from
    # every backup; a store a future feature adds must be included without editing the tool.
    source, target = tmp_path / "src", tmp_path / "dst"
    make_runtime(source)
    for name in ("policy-rules.sqlite3", "store-added-later.sqlite3"):
        db = sqlite3.connect(source / backup_tool.STATE_REL / name)
        db.execute("CREATE TABLE t(a)")
        db.execute("INSERT INTO t VALUES (7)")
        db.commit()
        db.close()
    monkeypatch.setattr(backup_tool, "run_pg", fake_pg([]))
    folder = backup_tool.backup(source, tmp_path / "out", None, keep=14)
    assert {"sqlite/conversations.sqlite3", "sqlite/policy-rules.sqlite3", "sqlite/store-added-later.sqlite3"} <= set(
        backup_tool.verify(folder)["parts"])
    (target / backup_tool.STATE_REL).mkdir(parents=True)
    (target / backup_tool.STATE_REL / "local-connection.json").write_text(
        (source / backup_tool.STATE_REL / "local-connection.json").read_text())
    backup_tool.restore(folder, target, None, force=True)
    for name in ("policy-rules.sqlite3", "store-added-later.sqlite3"):
        db = sqlite3.connect(target / backup_tool.STATE_REL / name)
        assert db.execute("SELECT a FROM t").fetchone() == (7,)
        db.close()


def test_restore_reproduces_state_and_refuses_to_overwrite(tmp_path, monkeypatch):
    source, target = tmp_path / "src", tmp_path / "dst"
    make_runtime(source)
    (target / backup_tool.STATE_REL).mkdir(parents=True)
    for name in ("local-connection.json", "owner-identity.json"):
        (target / backup_tool.STATE_REL / name).write_text((source / backup_tool.STATE_REL / name).read_text())
    calls = []
    monkeypatch.setattr(backup_tool, "run_pg", fake_pg(calls))
    folder = backup_tool.backup(source, tmp_path / "out", None, keep=14)
    # an identity file already exists in the target, so a plain restore of the state files must refuse
    with pytest.raises(SystemExit, match="refusing"):
        backup_tool.restore(folder, target, None, force=False)
    result = backup_tool.restore(folder, target, None, force=True)
    assert result["state_files"] >= 3
    restored = target / backup_tool.STATE_REL
    assert (restored / "confirmation-signing.key").read_text() == "k" * 64
    db = sqlite3.connect(restored / "conversations.sqlite3")
    assert db.execute("SELECT a FROM t").fetchone() == (42,)
    db.close()
    assert any("pg_restore" in str(call[0]) for call in calls)


def test_archive_extraction_rejects_paths_outside_the_target(tmp_path):
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        info = tarfile.TarInfo("../escape.txt")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(SystemExit, match="unsafe"):
        backup_tool.safe_extract(evil, tmp_path / "dest", force=False)
    assert not (tmp_path / "escape.txt").exists()


def test_compaction_archives_old_files_byte_for_byte_and_keeps_the_newest(tmp_path):
    now = time.time()
    for i in range(12):
        path = tmp_path / f"provider-{i:05d}-result.json"
        path.write_text(f"record {i}")
        age = (30 - i) * 86400 if i < 8 else 0
        os.utime(path, (now - age, now - age))
    (tmp_path / "authorized-cap.json").write_text("keep")
    days = compactor.plan(tmp_path, "provider-*.json", keep_newest=4, older_than_days=2)
    assert sum(len(v) for v in days.values()) == 8
    originals = {p.name: p.read_bytes() for paths in days.values() for p in paths}
    for day, paths in days.items():
        compactor.archive_day(tmp_path, day, paths, "provider")
        for path in paths:
            path.unlink()
    restored = {}
    for archive in (tmp_path / "archive").glob("*.tar.gz"):
        with tarfile.open(archive) as tar:
            restored.update({m.name: tar.extractfile(m).read() for m in tar.getmembers()})
    assert restored == originals
    assert (tmp_path / "authorized-cap.json").exists() and len(list(tmp_path.glob("provider-*.json"))) == 4


def test_compaction_dry_run_changes_nothing(tmp_path):
    for i in range(3):
        path = tmp_path / f"provider-{i:05d}-r.json"
        path.write_text("x")
        os.utime(path, (1, 1))
    out = subprocess.run([sys.executable, "-B", str(ROOT / "infra/cloud/compact_ledgers.py"), "--dir", str(tmp_path),
                          "--pattern", "provider-*.json", "--keep-newest", "1"], capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["dry_run"] is True and len(list(tmp_path.glob("provider-*.json"))) == 3


def _model_records(models, inferences, age_days):
    """A model-server state directory as serve_rag_models.py writes it: a reservation and a result per inference."""
    models.mkdir(parents=True)
    now = time.time()
    (models / "resource-transition.json").write_text(json.dumps({"counts": {"http": 0, "inference": 0, "tokens": 0}}))
    for n in range(1, inferences + 1):
        counts = {"http": n, "inference": n, "tokens": 10 * n}
        stamp = now - (age_days - n * age_days / inferences) * 86400
        for name, body in ((f"native-{n:05d}-reservation.json", {"counts": counts}), (f"native-{n:05d}-result.json", {"ok": 1}),
                           (f"http-{n:05d}-reservation.json", {"counts": counts})):
            (models / name).write_text(json.dumps(body))
            os.utime(models / name, (stamp, stamp))


def test_model_compaction_walks_state_directories_newest_first_like_start_models(tmp_path):
    for name in ("campus-run-20261129-01", "campus-run-cloud-20261209065721", "campus-run-cloud-20261216194855"):
        (tmp_path / "infra/local" / name / "models").mkdir(parents=True)
    plan = [(d.parent.name, pattern, keep) for d, pattern, keep in compactor.model_plan(tmp_path)]
    assert plan == [("campus-run-cloud-20261216194855", "native-*.json", 5000), ("campus-run-cloud-20261216194855", "http-*.json", 5000),
                    ("campus-run-cloud-20261209065721", "native-*.json", 5000), ("campus-run-cloud-20261209065721", "http-*.json", 5000),
                    ("campus-run-20261129-01", "native-*.json", 20), ("campus-run-20261129-01", "http-*.json", 20)]


def test_model_compaction_keeps_what_a_restart_reads_and_runs_again_the_same_day(tmp_path):
    from model_usage_accounting import native_snapshot
    models = tmp_path / "infra/local/campus-run-20261129-01/models"
    _model_records(models, 60, age_days=10)
    for newer in ("campus-run-cloud-20261209065721", "campus-run-cloud-20261216194855"):  # so this one keeps only 20 per kind
        (tmp_path / "infra/local" / newer / "models").mkdir(parents=True)
    before = native_snapshot(models, lambda p: p)
    command = [sys.executable, "-B", str(ROOT / "infra/cloud/compact_ledgers.py"), "--models-root", str(tmp_path), "--apply"]
    out = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)
    archived = {r["pattern"]: r["files"] for r in out["archived"] if r["dir"] == str(models)}
    assert archived["native-*.json"] > 0 and archived["http-*.json"] > 0
    # Kept: the 20 newest of each kind, and everything younger than two days.
    native = sorted(p.name for p in models.glob("native-*.json"))
    assert native[-20:] == sorted(f"native-{n:05d}-{s}.json" for n in range(51, 61) for s in ("reservation", "result"))
    assert all(time.time() - p.stat().st_mtime < 2 * 86400 for p in models.glob("native-*.json") if p.name not in native[-20:])
    assert 20 <= len(native) < 120 and 20 <= len(list(models.glob("http-*.json"))) < 60
    assert native_snapshot(models, lambda p: p) == before  # a start continues from the same counts
    assert (models / "resource-transition.json").exists()
    # More records of an archived day become old enough: the next run writes a second archive, never over the first.
    first = set((models / "archive").glob("native-*.tar.gz"))
    nine_days = time.time() - 9 * 86400
    for path in sorted(models.glob("native-*.json"))[:-4]:
        os.utime(path, (nine_days, nine_days))
    again = subprocess.run([sys.executable, "-B", str(ROOT / "infra/cloud/compact_ledgers.py"), "--dir", str(models),
                            "--pattern", "native-*.json", "--keep-newest", "4", "--apply"], capture_output=True, text=True)
    assert again.returncode == 0, again.stderr
    assert first < set((models / "archive").glob("native-*.tar.gz"))
    assert native_snapshot(models, lambda p: p) == before


def test_environment_specific_connection_file_is_not_backed_up(tmp_path, monkeypatch):
    root = tmp_path / "rt"
    make_runtime(root)
    monkeypatch.setattr(backup_tool, "run_pg", fake_pg([]))
    folder = backup_tool.backup(root, tmp_path / "out", None, keep=14)
    with tarfile.open(folder / "state.tar.gz") as tar:
        assert "local-connection.json" not in set(tar.getnames())


def test_database_replacement_needs_force(tmp_path, monkeypatch):
    calls = []

    def fake_admin(admin, pg_bin, port, sql, database="postgres"):
        calls.append(sql)
        return "1" if "pg_database" in sql else ("5" if "pg_tables" in sql else "")

    monkeypatch.setattr(backup_tool, "admin_sql", fake_admin)
    conn = {"host": "h", "port": 55437, "database": "d", "user": "u", "password": "p"}
    with pytest.raises(SystemExit, match="already has 5 tables"):
        backup_tool.restore_database_as_admin(tmp_path, conn, None, ["runuser", "-u", "postgres", "--"], force=False)
    assert not any("DROP" in sql for sql in calls)


def test_admin_restore_reads_the_dump_itself_and_passes_it_on_stdin(tmp_path, monkeypatch):
    # The monthly drill failed on the host: pg_restore ran as postgres and could not open the root-only dump file.
    (tmp_path / "postgres.dump").write_bytes(b"PGDMP-test")
    monkeypatch.setattr(backup_tool, "admin_sql", lambda *a, **k: "")
    runs = []

    def fake_run(args, **kwargs):
        runs.append((args, kwargs["stdin"].read()))
    monkeypatch.setattr(backup_tool.subprocess, "run", fake_run)
    conn = {"host": "h", "port": 55437, "database": "d", "user": "u", "password": "p"}
    backup_tool.restore_database_as_admin(tmp_path, conn, None, ["runuser", "-u", "postgres", "--"], force=False)
    args, data = runs[0]
    assert data == b"PGDMP-test" and not any("postgres.dump" in str(a) for a in args) and args[:4] == ["runuser", "-u", "postgres", "--"]


def test_backup_keeps_the_reservation_records_of_unsettled_attempts(tmp_path, monkeypatch):
    root = tmp_path / "rt"
    make_runtime(root)
    ledger = root / backup_tool.LEDGER_REL
    for path in ledger.glob("provider-*"):
        path.unlink()
    snapshot = {"calls": 50, "unsettled_attempts_retained": [3, 4]}
    for i in range(3, 12):
        (ledger / f"provider-{i:05d}-reservation.json").write_text(json.dumps({"stage": "reservation", "snapshot": {**snapshot, "calls": i}}))
        (ledger / f"provider-{i:05d}-result.json").write_text(json.dumps({"stage": "result", "snapshot": {**snapshot, "calls": i + 40}}))
    monkeypatch.setattr(backup_tool, "LEDGER_KEEP", 4)
    names = {relative.name for _, relative in backup_tool.ledger_files(root)}
    assert {"provider-00003-reservation.json", "provider-00004-reservation.json"} <= names   # old but still pending
    assert "provider-00011-result.json" in names and "provider-00005-reservation.json" not in names


def test_api_unit_wires_the_packaged_scanner_through_a_group_and_the_shared_environment_names():
    api = render()["campus247-api.service"]
    assert "clamav-daemon.service" in api.split("[Service]")[0]  # ordered after it and wants it, but does not require it
    assert "Requires=" not in api  # a gateway restart must not restart the API (a minute of 502 on every page)
    assert "Wants=campus247-gateway.service" in api and "campus247-gateway.service clamav" in api.split("Wants=")[0]
    assert "SupplementaryGroups=clamav" in api and "CAMPUS247_PROFILE=cloud" in api
    assert "CAMPUS_LEARNING_ENABLED=true" in api  # still needs CAMPUS_LEARNING_CONFIG from the environment file to load
    # The names in the unit are exactly the ones the application reads, and the cloud profile refuses to run without them.
    sys.path.insert(0, str(ROOT / "services/api/src"))
    from campus247.bootstrap.scanner import scanner_from_environment
    environ = dict(line.removeprefix("Environment=").split("=", 1) for line in api.splitlines() if line.startswith("Environment="))
    assert "CAMPUS_LEARNING_CONFIG" not in environ  # host-specific: set by install_learning.sh in the environment file
    scanner = scanner_from_environment(environ)
    assert scanner.socket_path == "/run/clamav/clamd.ctl" and scanner.max_database_age.total_seconds() == 72 * 3600
    environ.pop("CAMPUS247_SCANNER_SOCKET")
    with pytest.raises(ValueError, match="cloud profile requires"):
        scanner_from_environment(environ)


def test_clamd_kit_is_socket_only_bounded_and_matches_the_client_limits():
    conf = (ROOT / "infra/cloud/clamav/clamd.conf").read_text(encoding="utf-8")
    assert "LocalSocket /run/clamav/clamd.ctl" in conf and "LocalSocketMode 660" in conf and "LocalSocketGroup clamav" in conf
    assert "TCPSocket" not in conf and "TCPAddr" not in conf
    for line in ("AlertExceedsMax yes", "ConcurrentDatabaseReload no", "MaxRecursion 16", "StreamMaxLength 105M", "MaxFileSize 100M"):
        assert line in conf
    sys.path.insert(0, str(ROOT / "services/api/src"))
    from campus247.infrastructure.scanning.clamd import ClamdScanner
    assert ClamdScanner(socket_path="/x").max_bytes <= 100 * 1024**2  # the client never sends more than clamd will take
    override = (ROOT / "infra/cloud/clamav/clamav-daemon.override.conf").read_text(encoding="utf-8")
    assert "MemoryMax=1500M" in override and "Restart=always" in override
    # The local and cloud profiles budget the daemon's measured ~960 MB.
    assert load_profile("cloud").scanner_mb >= 960 and load_profile("local").scanner_mb >= 960


def test_install_gets_signatures_before_starting_clamd_and_never_opens_a_scanner_port():
    install = install_scripts()
    assert "clamav-daemon clamav-freshclam" in install
    assert install.index("freshclam --quiet") < install.index("systemctl enable --now clamav-freshclam clamav-daemon")
    assert "/etc/clamav/clamd.conf.distribution" in install  # the distribution file is kept before it is replaced
    assert "ufw allow 3310" not in install and "ufw allow 33100" not in install
    ready = (ROOT / "infra/cloud/wait_scanner.sh").read_text(encoding="utf-8")
    assert "AF_UNIX" in ready and "PONG" in ready


def test_every_shell_script_and_linux_config_in_the_kit_uses_unix_line_endings():
    """A CRLF in a script fails on the VM with `bash\r: No such file or directory`; git normalizes on commit, a copied tree does not."""
    for path in sorted((ROOT / "infra/cloud").rglob("*")):
        if path.is_file() and (path.suffix in {".sh", ".conf", ".service", ".timer"} or path.name.startswith("52campus247")):
            assert b"\r" not in path.read_bytes(), f"{path.relative_to(ROOT)} has CRLF line endings"


def test_security_updates_come_every_night_and_only_from_the_security_archive():
    install = install_scripts()
    settings = (ROOT / "infra/cloud/52campus247-security-updates").read_text(encoding="utf-8")
    origins = settings.split("Allowed-Origins {", 1)[1].split("}", 1)[0]
    lines = [line for line in settings.splitlines() if line.strip().startswith('"')]
    assert len(lines) == 3 and all("security" in line for line in lines), origins
    assert 'Unattended-Upgrade::Automatic-Reboot "false"' in settings and "#clear Unattended-Upgrade::Allowed-Origins" in settings
    assert "/etc/apt/apt.conf.d/52campus247-security-updates" in install and "apt-daily-upgrade.timer.d/campus247.conf" in install
    # After the backup, so that the evening's data is safe before a package is replaced.
    backup = (ROOT / "infra/cloud/campus247-backup.timer").read_text(encoding="utf-8")
    assert "03:10" in backup and "OnCalendar=*-*-* 04:00" in (ROOT / "infra/cloud/campus247-upgrade.conf").read_text(encoding="utf-8")
    import deploy
    assert deploy.matches(["infra/cloud/52campus247-security-updates"], deploy.UNITS) and deploy.matches(["infra/cloud/campus247-upgrade.conf"], deploy.UNITS)


def test_a_new_server_keeps_its_learning_store_in_postgresql():
    assert "--storage postgres" in (ROOT / "infra/cloud/install_learning.sh").read_text(encoding="utf-8")


def test_the_vm_acceptance_script_exists_and_measures_what_the_design_left_open():
    script = (ROOT / "infra/cloud/verify_scanner.sh").read_text(encoding="utf-8")
    for needle in ("MemAvailable", "scanner_soak.py", "--reload-every", "upload-scanner", "EICAR", "no TCP listener", "MIN_AVAILABLE_MB"):
        assert needle in script, needle
    assert (ROOT / "scripts/scanner_soak.py").is_file()
    readme = (ROOT / "infra/cloud/README.md").read_text(encoding="utf-8")
    assert "verify_scanner.sh" in readme


def _restart_policy(unit: str) -> str:
    # systemd keeps the last assignment of a key in a section, so read the last Restart= line.
    return [line for line in unit.splitlines() if line.startswith("Restart=")][-1]


def test_api_restarts_after_any_exit_because_uvicorn_stops_the_parent_with_status_zero():
    """Deploy 16/12: one worker failed during startup, uvicorn stopped the parent with exit 0 and Restart=on-failure
    left the API down for 7 minutes. The API restarts on any exit; `systemctl stop` still stops it."""
    units = render()
    assert _restart_policy(units["campus247-api.service"]) == "Restart=always"
    assert "RestartSec=" in units["campus247-api.service"]
    for name in ("campus247-models.service", "campus247-gateway.service", "campus247-frontend.service"):
        assert _restart_policy(units[name]) == "Restart=on-failure"


def test_models_start_from_the_newest_state_that_holds_accounting_not_an_empty_failed_one(tmp_path):
    # A start that failed before writing any accounting left an empty state directory; taking it as the predecessor made
    # every later start fail too (fresh clone of the cloud disk, 2026-12-16).
    import shutil
    import subprocess
    bash = shutil.which("bash")
    if bash is None or sys.platform == "win32":
        pytest.skip("needs a POSIX bash")
    local = tmp_path / "infra/local"
    for name, files in {"campus-run-cloud-20261212062046": ["resource-transition.json", "native-00001-reservation.json"],
                        "campus-run-cloud-20261216120657": ["launch.json", "exit.json", "stderr.log"]}.items():
        (local / name / "models").mkdir(parents=True)
        for file in files:
            (local / name / "models" / file).write_text("{}", encoding="utf-8")
    script = (ROOT / "infra/cloud/start_models.sh").read_text(encoding="utf-8").replace('exec "$PY"', 'echo "$PREDECESSOR" #')
    (tmp_path / "start.sh").write_text(script, encoding="utf-8")
    out = subprocess.run([bash, str(tmp_path / "start.sh"), "python", str(tmp_path)], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == str(local / "campus-run-cloud-20261212062046/models")


def test_one_file_that_takes_all_memory_does_not_stop_the_worker():
    worker = render()["campus247-worker.service"]
    assert "OOMPolicy=continue" in worker  # only the process that reads the file ends
    source = (ROOT / "services/worker/src/campus247_worker/knowledge.py").read_text(encoding="utf-8")
    assert "limit_memory(child.pid, PARSE_MEMORY_BYTES)" in source


@pytest.mark.skipif(sys.platform != "linux", reason="address space limits exist on Linux only")
def test_a_child_that_asks_for_too_much_memory_fails_by_itself():
    from campus247.infrastructure.child_process import limit_memory
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read(1); x = bytearray(900 * 1024**2); print(len(x))"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    limit_memory(child.pid, 600 * 1024**2)
    out, err = child.communicate("x", timeout=30)
    assert child.returncode == 1 and "MemoryError" in err and not out


def test_the_proxy_waits_for_a_restarting_api_and_then_says_so_in_vietnamese():
    text = (ROOT / "infra/cloud/Caddyfile.example").read_text(encoding="utf-8")
    api = text[text.index("reverse_proxy 127.0.0.1:8015"):text.index("handle_errors")]
    assert "lb_try_duration 60s" in api and "lb_try_interval 500ms" in api
    assert "lb_retry_match" not in text  # only a refused connection is tried again: no request reaches the API twice
    assert "đang bảo trì" in text and "Retry-After 60" in text and text.count("{") == text.count("}")


def test_the_stores_that_hold_links_are_copied_before_what_they_point_to(tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(backup_tool, "connection", lambda root: {"database": "d"})
    monkeypatch.setattr(backup_tool, "pg_tool", lambda name, folder: name)

    def dump(tool, args, conn):
        order.append("postgres")
        Path(args[args.index("-f") + 1]).write_bytes(b"dump")
    monkeypatch.setattr(backup_tool, "run_pg", dump)
    monkeypatch.setattr(backup_tool, "sqlite_stores", lambda state: order.append("sqlite") or [])
    monkeypatch.setattr(backup_tool, "learning_folders", lambda root: order.append("learning files") or ([], None, []))
    backup_tool.backup(tmp_path / "root", tmp_path / "out", None, 0)
    assert order == ["sqlite", "postgres", "learning files"]


def test_the_reader_of_lecture_files_is_confined_installed_and_nothing_of_the_server_is_in_it():
    service = (ROOT / "infra/cloud/campus247-reader@.service").read_text(encoding="utf-8").splitlines()
    for line in ("DynamicUser=yes", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "PrivateNetwork=yes", "ProtectSystem=strict", "ProtectHome=yes", "MemoryMax=1G",
                 "MemorySwapMax=0", "SystemCallFilter=@system-service", "TemporaryFileSystem=/opt:ro /var:ro /run:ro /srv:ro /mnt:ro /media:ro"):
        assert line in service, line
    assert not any(line.startswith(("EnvironmentFile", "User=", "SupplementaryGroups", "ReadWritePaths")) for line in service)
    script = next(line for line in service if line.startswith("ExecStart=")).split()[-1]
    assert (ROOT / Path(script).relative_to("/opt/campus247")).is_file()
    shared = next(line for line in service if line.startswith("BindReadOnlyPaths=")).split("=", 1)[1].split()
    assert shared == [str(Path(script).parent.as_posix()), "-/var/cache/fontconfig"]
    socket = (ROOT / "infra/cloud/campus247-reader.socket").read_text(encoding="utf-8")
    assert "Accept=yes" in socket and "SocketMode=0660" in socket and "SocketGroup=campus247" in socket
    install = install_scripts()
    assert "systemctl enable campus247-reader.socket" in install and "install_reader.sh" in install
    import deploy
    assert deploy.matches(["infra/cloud/campus247-reader.socket"], deploy.UNITS) and deploy.matches(["infra/cloud/campus247-reader@.service"], deploy.UNITS)


def test_the_switch_on_tool_finds_the_code_the_reader_settings_need(tmp_path):
    # The first rehearsal on the server stopped here: the API puts services/worker/src on its path, the tool did not.
    command = "import enable_lecture_assistant, campus247_worker.learning.reader_socket"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"CAMPUS247_ROOT": str(ROOT)}
    done = subprocess.run([sys.executable, "-B", "-c", command], cwd=ROOT / "infra/cloud", env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_switch_on_tool_writes_settings_for_every_class_and_keeps_the_ones_before(tmp_path, monkeypatch, capsys):
    import enable_lecture_assistant as tool
    folder = tmp_path / "infra/local/learning"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text('{"schema": "s", "accessible_text_offerings": ["z"]}', encoding="utf-8")
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    classes = {"IT1": [({"id": "b"}, "t", []), ({"id": "a"}, "t", [])]}
    monkeypatch.setattr(tool.Path, "is_socket", lambda _: False)
    with pytest.raises(SystemExit, match="campus247-reader.socket"):
        tool.read_files(classes, folder / "config.json")
    monkeypatch.setattr(tool.Path, "is_socket", lambda _: True)
    tool.read_files(classes, folder / "config.json")
    written = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert written["accessible_text_offerings"] == ["a", "b", "z"] and written["pptx_converter"]["enabled"] is True
    assert written["accessible_text_runtime"]["work_root"] == "infra/local/learning/reader-pages" and (folder / "reader-slides").is_dir()
    assert len(list(folder.glob("config.json.before-*"))) == 1
