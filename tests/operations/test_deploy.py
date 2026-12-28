"""The deploy command on a make-believe server: what it does in which order, and that a failure leaves the server as it was."""
import json
import re
import subprocess
import sys
import tarfile
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/cloud"))
import deploy  # noqa: E402
import smoke  # noqa: E402

GOOD = {"status": "ready", "rag_v2": {"enabled": True, "warm": "ready", "stale": False, "unit_count": 100},
        "dependencies": [{"name": "database", "status": "ready"}, {"name": "redis", "status": "disabled"}]}
BAD = {**GOOD, "rag_v2": {**GOOD["rag_v2"], "warm": "failed"}}
CADDY = "{\n\tauto_https disable_redirects\n}\n\nchat.example.edu.vn {\n\tencode gzip\n}\n"


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "core.autocrlf=false", "-C", str(folder), *args],
                   check=True, capture_output=True)


@pytest.fixture
def repository(tmp_path):
    folder = tmp_path / "repository"
    files = {"services/api/src/app.py": "one\n", "services/api/src/old.py": "gone soon\n", "uv.lock": "a", "apps/web/page.tsx": "web 1",
             "infra/cloud/Caddyfile.example": "{$CAMPUS247_DOMAIN} {\n}\n", "infra/cloud/start_models.sh": "#!/bin/sh\n",
             "scripts/server-credentials.json": "{}", "docs/notes.md": "not shipped"}
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())
    git(tmp_path, "init", "-q", str(folder))
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "one")
    return folder


def commit(repository, changes):
    for name, text in changes.items():
        path = repository / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
    git(repository, "add", "-A")
    git(repository, "commit", "-qm", "next")


class Server:
    def __init__(self, folder):
        self.calls, self.fail_on, self.reading, self.smoke_result = [], None, lambda: GOOD, []
        self.clock = datetime(2026, 12, 24, 3, 0, 0)
        (folder / "etc/campus247").mkdir(parents=True)
        (folder / "etc/caddy").mkdir()
        (folder / "etc/systemd/system").mkdir(parents=True)
        (folder / "sbin").mkdir()
        (folder / "etc/campus247/campus247.env").write_text("CAMPUS247_FRONTEND_NAME=before\n", encoding="utf-8")
        (folder / "etc/caddy/Caddyfile").write_text(CADDY, encoding="utf-8")
        (folder / "opt").mkdir()
        self.host = deploy.Host(root=folder / "opt", etc=folder / "etc", sbin=folder / "sbin", records=folder / "records", run=self.run, health=lambda: self.reading(),
                                smoke=lambda **_: self.smoke_result, sleep=lambda _: None, free=lambda _: 10**12, now=self.now, say=lambda _: None)

    def now(self):
        self.clock = self.clock.replace(minute=self.clock.minute + 1)
        return self.clock

    def run(self, args, env=None):
        line = " ".join(Path(a).name if "/" in a or "\\" in a else a for a in args)
        self.calls.append(line)
        if self.fail_on and self.fail_on in line:
            self.fail_on = None
            raise deploy.DeployError(line)
        if "build_frontend.sh" in line:
            self.host.env_file.write_text("CAMPUS247_FRONTEND_NAME=built\n", encoding="utf-8")
        return ""

    def tree(self):
        roots = (self.host.root, self.host.etc, self.host.sbin)
        return {str(p.relative_to(r)): p.read_bytes() for r in roots for p in sorted(r.rglob("*")) if p.is_file()}

    def install(self, repository, tmp_path, **options):
        bundle = tmp_path / f"bundle-{len(list(tmp_path.glob('bundle-*')))}.tar.gz"
        deploy.pack(repository, "HEAD", bundle, checks=None)
        return deploy.install(self.host, bundle, **options)


@pytest.fixture
def server(tmp_path, repository):
    made = Server(tmp_path / "server")
    assert made.install(repository, tmp_path)
    (made.host.root / "infra/local").mkdir()
    (made.host.root / "infra/local/state.sqlite3").write_text("live state", encoding="utf-8")
    made.calls.clear()
    return made


def test_a_bundle_holds_the_committed_bytes_of_the_shipped_paths_only(tmp_path, repository):
    (repository / "services/api/src/app.py").write_text("not committed", encoding="utf-8")
    release = deploy.pack(repository, "HEAD", tmp_path / "b.tar.gz", checks=None)
    assert set(release["files"]) == {"services/api/src/app.py", "services/api/src/old.py", "uv.lock", "apps/web/page.tsx",
                                     "infra/cloud/Caddyfile.example", "infra/cloud/start_models.sh"}  # no documents, no credentials
    with tarfile.open(tmp_path / "b.tar.gz") as tar:
        assert tar.extractfile("services/api/src/app.py").read() == b"one\n"
        assert tar.getmember("infra/cloud/start_models.sh").mode == 0o755


def test_a_code_change_is_backed_up_switched_and_checked(tmp_path, repository, server):
    commit(repository, {"services/api/src/app.py": "two\n", "services/api/src/new.py": "new\n", "services/api/src/old.py": None})
    assert server.install(repository, tmp_path)
    assert server.calls == ["systemctl start campus247-backup.service", "systemctl stop campus247-worker campus247-api",
                            "systemctl start campus247-api", "systemctl start campus247-worker"]  # nothing else is restarted
    root = server.host.root
    assert (root / "services/api/src/app.py").read_text() == "two\n" and not (root / "services/api/src/old.py").exists()
    assert (root / "infra/local/state.sqlite3").read_text() == "live state"
    head = subprocess.run(["git", "-C", str(repository), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert deploy.installed(server.host)["commit"] == head


def test_packages_migrations_units_web_and_proxy_only_when_they_changed(tmp_path, repository, server):
    commit(repository, {"uv.lock": "b", "services/api/migrations/versions/0035_x.py": "", "infra/cloud/campus247-backup.timer": "[Timer]",
                        "apps/web/page.tsx": "web 2", "infra/cloud/Caddyfile.example": "{$CAMPUS247_DOMAIN} {\n\tencode zstd\n}\n"})
    assert server.install(repository, tmp_path)
    names = ["uv --version", "campus247-backup.service", "build_frontend.sh", "caddy validate", "stop campus247-worker", "uv sync", "migrate --revision latest",
             "install_units.sh", "reload caddy", "start campus247-api", "restart campus247-frontend", "start campus247-worker"]
    at = [next(i for i, call in enumerate(server.calls) if name in call) for name in names]
    assert at == sorted(at) and len(server.calls) == len(names)  # the backup is made and the web built while the site still runs
    assert server.host.caddyfile.read_text(encoding="utf-8") == "chat.example.edu.vn {\n\tencode zstd\n}\n"


def test_the_api_starts_after_the_models_answer_in_a_deploy_and_in_its_rollback(tmp_path, repository, server):
    commit(repository, {"infra/cloud/start_models.sh": "#!/bin/sh\n# 2\n"})
    server.smoke_result = ["page"]
    assert not server.install(repository, tmp_path)
    order = [call for call in server.calls if "start campus247-" in call or call.startswith("curl")]
    order.remove("systemctl start campus247-backup.service")
    assert order[0] == "systemctl restart campus247-models" and order[1].startswith("curl -sf")
    assert order == [*order[:2], "systemctl start campus247-api", "systemctl start campus247-worker"] * 2


@pytest.mark.parametrize("failure", ["start campus247-api", "uv sync", "migrate", "build_frontend.sh", "caddy validate", "health", "smoke"])
def test_any_failure_leaves_the_server_as_it_was(tmp_path, repository, server, failure):
    before = server.tree()
    commit(repository, {"services/api/src/app.py": "broken\n", "services/api/src/new.py": "new\n", "services/api/src/old.py": None, "uv.lock": "b",
                        "services/api/migrations/versions/0035_x.py": "", "apps/web/page.tsx": "web 2",
                        "infra/cloud/Caddyfile.example": "{$CAMPUS247_DOMAIN} {\n\tencode zstd\n}\n"})
    if failure == "health":  # bad as long as the new code is in place
        server.reading = lambda: BAD if (server.host.root / "services/api/src/app.py").read_text() == "broken\n" else GOOD
    elif failure == "smoke":
        server.smoke_result = ["trang /chat: HTTP 500"]
    else:
        server.fail_on = failure
    assert server.install(repository, tmp_path) is False
    assert server.tree() == before
    assert server.calls[-1] == "systemctl start campus247-worker" and server.calls.count("systemctl start campus247-backup.service") == 1
    assert json.loads((server.host.records / "HISTORY.jsonl").read_text(encoding="utf-8").splitlines()[-1])["result"] == "rolled back"


def test_what_the_first_version_with_units_put_on_the_server_goes_with_it(tmp_path, repository, server):
    """The version before has no install_units.sh to run again: its commands, timers and rotation settings come from the copy."""
    host, system = server.host, server.host.etc / "systemd/system"
    (host.etc / "logrotate.d").mkdir()
    for path, text in {host.sbin / "campus247-backup": "old", host.etc / "logrotate.d/campus247": "rotate", system / "campus247-api.service": "old",
                       system / "campus247-api.service.d/limits.conf": "own"}.items():
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    before, plain = server.tree(), host.run

    def run(args, env=None):
        if "install_units.sh" in " ".join(args):
            (host.sbin / "campus247-backup").write_text("new", encoding="utf-8")
            (host.sbin / "campus247-rehearse").write_text("new", encoding="utf-8")
            (system / "campus247-offsite-check.timer").write_text("new", encoding="utf-8")
            (system / "campus247-reader.socket").write_text("new", encoding="utf-8")
            (host.etc / "logrotate.d/campus247").unlink()
        return plain(args, env)
    host.run = run
    commit(repository, {"infra/cloud/install_units.sh": "#!/bin/sh\n", "infra/cloud/systemd/campus247-offsite-check.timer": "[Timer]\n"})
    assert server.install(repository, tmp_path) and (host.sbin / "campus247-rehearse").is_file()
    deploy.rollback(host)
    assert server.tree() == before and "systemctl disable --now campus247-offsite-check.timer" in server.calls
    assert "systemctl disable --now campus247-reader.socket" in server.calls


def test_the_accounts_changed_on_the_web_are_named_before_the_version_goes_back(tmp_path, repository, server):
    commit(repository, {"scripts/check_academic_records.py": "print()\n"})
    assert server.install(repository, tmp_path)
    said, plain = [], server.host.run
    server.host.say = said.append
    server.host.run = lambda args, env=None: "abc: mật khẩu cũ\n" if "--before-rollback" in args else plain(args, env)
    deploy.rollback(server.host)
    assert any("lock those" in line and "abc: mật khẩu cũ" in line for line in said)


def test_nothing_starts_when_the_site_is_ill_the_disk_is_full_or_the_backup_fails(tmp_path, repository, server):
    commit(repository, {"services/api/src/app.py": "two\n"})
    before = server.tree()
    server.reading = lambda: BAD
    with pytest.raises(deploy.DeployError, match="not healthy"):
        server.install(repository, tmp_path)
    server.reading, server.host.free = lambda: GOOD, lambda _: 10**6
    with pytest.raises(deploy.DeployError, match="disk"):
        server.install(repository, tmp_path)
    assert server.calls == []
    server.host.free, server.fail_on = lambda _: 10**12, "campus247-backup"
    with pytest.raises(deploy.DeployError):
        server.install(repository, tmp_path)
    assert server.calls == ["systemctl start campus247-backup.service"] and server.tree() == before


def test_the_last_deploy_can_be_taken_back_by_hand_and_the_one_before_it_after_that(tmp_path, repository, server):
    trees = [server.tree()]
    for text in ("two\n", "three\n"):
        commit(repository, {"services/api/src/app.py": text})
        assert server.install(repository, tmp_path)
        trees.append(server.tree())
    deploy.rollback(server.host)
    assert server.tree() == trees[1]
    deploy.rollback(server.host)
    assert server.tree() == trees[0]


def always_fails(server, step):
    plain = server.host.run

    def run(args, env=None):
        done = plain(args, env)
        if step in server.calls[-1]:
            raise deploy.DeployError(f"{step}: no network")
        return done
    server.host.run = run


def results(server):
    return [json.loads(line)["result"] for line in (server.host.records / "HISTORY.jsonl").read_text(encoding="utf-8").splitlines()]


def test_a_rollback_with_a_failing_step_still_starts_the_site_and_says_that_it_failed(tmp_path, repository, server):
    before, plain = server.tree(), server.host.run
    commit(repository, {"uv.lock": "b", "services/api/src/app.py": "two\n"})
    always_fails(server, "uv sync")
    with pytest.raises(deploy.RollbackError, match="THE SITE MAY BE DOWN.*uv sync.*deploy.py rollback"):
        server.install(repository, tmp_path)
    assert server.calls[-2:] == ["systemctl start campus247-api", "systemctl start campus247-worker"] and server.tree() == before
    with pytest.raises(deploy.DeployError, match="did not end .rollback failed.*rollback"):
        server.install(repository, tmp_path)
    with pytest.raises(deploy.RollbackError, match="uv sync"):
        deploy.rollback(server.host)
    server.host.run = plain
    deploy.rollback(server.host)
    assert results(server)[-1] == "taken back by hand" and server.tree() == before
    assert server.install(repository, tmp_path)


@pytest.mark.parametrize("cut_off_at", ["stop campus247-worker", "start campus247-api"])
def test_a_deploy_that_was_cut_off_is_the_one_that_is_taken_back(tmp_path, repository, server, monkeypatch, cut_off_at):
    commit(repository, {"services/api/src/app.py": "two\n"})
    assert server.install(repository, tmp_path)
    before, plain = server.tree(), server.host.run
    commit(repository, {"services/api/src/app.py": "three\n", "services/api/src/new.py": "new\n"})

    def run(args, env=None):
        if cut_off_at in " ".join(args):
            raise SystemExit  # no power: nothing below runs
        return plain(args, env)
    server.host.run = run
    with monkeypatch.context() as gone:
        gone.setattr(deploy, "restore", lambda *_: (_ for _ in ()).throw(SystemExit))
        gone.setattr(deploy, "record", lambda host, *, result, real=deploy.record, **entry: real(host, result=result, **entry) if result == "started" else None)
        with pytest.raises(deploy.RollbackError):
            server.install(repository, tmp_path)
    server.host.run = plain
    assert results(server)[-1] == "started"
    with pytest.raises(deploy.DeployError, match="did not end"):
        server.install(repository, tmp_path)
    deploy.rollback(server.host)
    assert server.tree() == before


def test_what_was_added_on_the_server_after_a_deploy_outlives_its_rollback(tmp_path, repository, server):
    host, system = server.host, server.host.etc / "systemd/system"
    commit(repository, {"infra/cloud/install_units.sh": "#!/bin/sh\n", "services/api/src/app.py": "two\n"})
    assert server.install(repository, tmp_path)
    own = [system / "campus247-api.service.d/zz-size.conf", system / "campus247-mine.timer", host.sbin / "campus247-mytool"]
    for path in own:
        path.parent.mkdir(exist_ok=True)
        path.write_text("mine", encoding="utf-8")
    host.env_file.write_text("CAMPUS247_FRONTEND_NAME=before\nCAMPUS247_LATER=1\n", encoding="utf-8")
    said = []
    host.say = said.append
    deploy.rollback(host)
    assert all(path.read_text(encoding="utf-8") == "mine" for path in own) and not any("disable" in call for call in server.calls)
    kept = next(host.records.glob("*/since-*/etc/campus247/campus247.env"))
    assert "CAMPUS247_LATER=1" in kept.read_text(encoding="utf-8")
    assert any("since" in line and "etc/campus247/campus247.env" in line for line in said)


def test_settings_changed_by_hand_are_kept_through_a_second_try_of_the_rollback(tmp_path, repository, server):
    host, plain = server.host, server.host.run
    commit(repository, {"apps/web/page.tsx": "web 2"})
    assert server.install(repository, tmp_path)
    host.env_file.write_text("CAMPUS247_FRONTEND_NAME=built\nCAMPUS247_LATER=1\n", encoding="utf-8")
    always_fails(server, "start campus247-api")
    with pytest.raises(deploy.RollbackError):
        deploy.rollback(host)
    host.run = plain
    deploy.rollback(host)
    assert any("CAMPUS247_LATER=1" in path.read_text(encoding="utf-8") for path in host.records.glob("*/since-*/etc/campus247/campus247.env"))


def test_a_missing_program_is_noticed_before_the_site_stops(tmp_path, repository, server, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    before, plain = server.tree(), server.host.run
    commit(repository, {"uv.lock": "b"})
    server.host.run = lambda args, env=None: deploy.run_command([str(tmp_path / "no-uv")]) if args[0].endswith("/uv") else plain(args, env)
    with pytest.raises(deploy.DeployError, match="no-uv could not be run"):
        server.install(repository, tmp_path)
    assert server.calls == [] and server.tree() == before and results(server) == ["started", "installed"]


def test_a_full_disk_does_not_hide_that_the_site_may_be_down(tmp_path, repository, server, monkeypatch):
    before = server.tree()
    commit(repository, {"services/api/src/app.py": "two\n"})
    server.smoke_result = ["page"]

    def full(*_, **__):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as disk:
        disk.setattr(tarfile.TarFile, "extractall", full)
        disk.setattr(deploy, "record", lambda host, *, result, real=deploy.record, **entry: real(host, result=result, **entry) if result == "started" else full())
        with pytest.raises(deploy.RollbackError, match="THE SITE MAY BE DOWN"):
            server.install(repository, tmp_path)
    deploy.rollback(server.host)
    assert server.tree() == before


def test_a_line_that_was_half_written_is_passed_over(tmp_path, repository, server):
    history = server.host.records / "HISTORY.jsonl"
    commit(repository, {"services/api/src/app.py": "two\n"})
    assert server.install(repository, tmp_path)
    before = server.tree()
    history.write_text(history.read_text(encoding="utf-8") + '{"at": "2026-12-2', encoding="utf-8")
    commit(repository, {"services/api/src/app.py": "three\n"})
    assert server.install(repository, tmp_path)
    deploy.rollback(server.host)
    assert server.tree() == before


def test_a_command_runs_in_the_folder_of_the_application(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    assert Path(deploy.run_command([sys.executable, "-c", "import os; print(os.getcwd())"]).strip()).samefile(tmp_path)


def test_a_terminal_that_went_away_does_not_stop_a_deploy(tmp_path, monkeypatch):
    class Gone:
        def write(self, _):
            raise OSError(5, "Input/output error")

        def flush(self):
            pass
    monkeypatch.setattr(deploy, "RECORDS", tmp_path)
    monkeypatch.setattr(sys, "stdout", Gone())
    deploy.tell("still here")
    failed = smoke.run(base="http://site", new_client=lambda address: httpx.Client(base_url=address, transport=httpx.MockTransport(site()[0])))
    monkeypatch.undo()
    assert failed == []
    assert "still here" in (tmp_path / "deploy.log").read_text(encoding="utf-8")


def test_a_file_changed_on_the_server_is_named_kept_in_the_copy_and_never_deleted(tmp_path, repository, server):
    said = []
    server.host.say = said.append
    (server.host.root / "services/api/src/app.py").write_text("fixed by hand", encoding="utf-8")
    (server.host.root / "services/api/src/old.py").write_text("changed by hand", encoding="utf-8")
    commit(repository, {"services/api/src/app.py": "two\n", "services/api/src/old.py": None})
    assert server.install(repository, tmp_path)
    assert any("by hand" in line and "app.py" in line and "old.py" in line for line in said)
    assert (server.host.root / "services/api/src/old.py").read_text() == "changed by hand"
    deploy.rollback(server.host)
    assert (server.host.root / "services/api/src/app.py").read_text() == "fixed by hand"


@pytest.mark.parametrize("change", ["content", "extra", "outside", "no list"])
def test_a_bundle_that_is_not_what_its_list_says_is_refused(tmp_path, repository, server, change):
    release = deploy.pack(repository, "HEAD", tmp_path / "good.tar.gz", checks=None)
    import io
    files = {name: b"" for name in release["files"]}
    with tarfile.open(tmp_path / "good.tar.gz") as tar:
        files = {name: tar.extractfile(name).read() for name in files}
    if change == "content":
        files["uv.lock"] = b"other"
    if change == "extra":
        files["services/extra.py"] = b"x"
    if change == "outside":
        files["services/../../evil"] = b"x"
        release["files"]["services/../../evil"] = {"sha256": deploy.digest(b"x"), "mode": 0o644}
    with tarfile.open(tmp_path / "bad.tar.gz", "w:gz") as tar:
        for name, data in [*([] if change == "no list" else [("RELEASE.json", json.dumps(release).encode())]), *files.items()]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    before = server.tree()
    with pytest.raises(deploy.DeployError):
        deploy.install(server.host, tmp_path / "bad.tar.gz")
    assert server.tree() == before and server.calls == [] and not (tmp_path / "evil").exists()


def test_a_setting_with_a_wrong_name_is_pointed_out(tmp_path, repository, server):
    server.host.env_file.write_text("# CAMPUS247_OLD=1\nCAMPUS247_AGENT_PLANER=on\nCAMPUS247_READ=1\n", encoding="utf-8")
    script = server.host.root / "scripts/reads.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text('os.environ["CAMPUS247_READ"]', encoding="utf-8")
    assert deploy.unknown_settings(server.host) == ["CAMPUS247_AGENT_PLANER"]


def test_every_setting_of_the_example_is_read(tmp_path):
    host = deploy.Host(root=ROOT, etc=tmp_path)
    host.env_file.parent.mkdir(parents=True, exist_ok=True)
    example = (ROOT / "infra/cloud/campus247.env.example").read_text(encoding="utf-8")
    host.env_file.write_text("\n".join(line.lstrip("# ") for line in example.splitlines() if re.match(r"#?\s*[A-Z][A-Z0-9_]+=", line)), encoding="utf-8")
    assert deploy.unknown_settings(host) == []


def test_the_schema_the_code_names_is_the_newest_migration():
    import re

    from alembic.config import Config
    from alembic.script import ScriptDirectory
    config = Config()
    config.set_main_option("script_location", str(ROOT / "services/api/migrations"))
    named = re.search(r'^SCHEMA_HEAD = "(\w+)"', (ROOT / "scripts/knowledge_platform.py").read_text(encoding="utf-8"), re.M)[1]
    assert ScriptDirectory.from_config(config).get_heads() == [named]


# ------------------------------------------------------------------------------------------------ smoke test

ANSWER = 'event: message.delta\ndata: {"text": "a"}\n\nevent: message.completed\ndata: {"content": "x", "citations": [{"id": 1}]}\n\n'


def site(changes=None):
    """A healthy site as an HTTP handler; `changes` maps "METHOD path" to another answer."""
    seen = []

    def handler(request):
        key = f"{request.method} {request.url.path}"
        seen.append(key)
        if changes and key in changes:
            return changes[key]
        signed_in = "GET /v1/rooms" in seen and "POST /v1/knowledge/platform/session" in seen
        if request.url.path == "/health/ready":
            return httpx.Response(200, json=GOOD)
        if key == "GET /v1/rooms" and signed_in:
            return httpx.Response(200, json={"items": [{"id": "hall", "booking_mode": None}, {"id": "room-1", "booking_mode": "BOOK"}]})
        if key in {"GET /v1/tickets", "GET /v1/training/years", "GET /v1/rooms"}:
            return httpx.Response(401)
        if key == "GET /v1/features":
            return httpx.Response(200, json={"features": dict.fromkeys(smoke.SWITCHED.values(), True)})
        if key == "POST /v1/conversations":
            return httpx.Response(201, json={"id": "c1"})
        if request.url.path.endswith("messages:stream"):
            return httpx.Response(200, text=ANSWER)
        if request.url.path.startswith("/v1/"):
            return httpx.Response(200, json={})
        return httpx.Response(200, text="<!doctype html><html></html>")
    return handler, seen


def smoke_run(changes=None, account=None):
    handler, seen = site(changes)
    failed = smoke.run(base="http://site", public="https://public", account=account, today=date(2026, 12, 24),
                       new_client=lambda url: httpx.Client(base_url=url, transport=httpx.MockTransport(handler)))
    return failed, seen


ACCOUNT = {"username": "student", "password": "x"}


def test_the_smoke_test_passes_on_a_healthy_site_and_confirms_nothing():
    failed, seen = smoke_run(account=ACCOUNT)
    assert failed == [] and seen[-2:] == ["POST /v1/auth/logout", "GET /login"]
    assert "POST /v1/rooms/book/preview" in seen and "POST /v1/rooms/book" not in seen
    failed, seen = smoke_run()  # without an account it signs nobody in and asks nothing
    assert failed == [] and not any(call.startswith("POST") for call in seen)


@pytest.mark.parametrize("change,named", [
    ({"GET /chat": httpx.Response(500)}, "trang /chat"),
    ({"GET /v1/tickets": httpx.Response(200, json=[])}, "khi chưa đăng nhập"),
    ({"GET /health/ready": httpx.Response(200, json=BAD)}, "warm=failed"),
    ({"POST /v1/knowledge/platform/session": httpx.Response(401)}, "đăng nhập"),
    ({"POST /v1/conversations/c1/messages:stream": httpx.Response(200, text='event: message.completed\ndata: {"citations": []}\n\n')}, "trích nguồn"),
    ({"POST /v1/rooms/book/preview": httpx.Response(500)}, "đặt phòng")])
def test_the_smoke_test_names_what_is_broken(change, named):
    failed, _ = smoke_run(change, ACCOUNT)
    assert len(failed) == 1 and named in failed[0]


def test_a_page_of_a_switched_off_feature_is_right_when_it_is_not_there():
    """25/12/2026: three such pages were asked for with 200, and a good version was taken back."""
    off = {"GET /v1/features": httpx.Response(200, json={"features": {**dict.fromkeys(smoke.SWITCHED.values(), True), "exams.lists": False}})}
    assert smoke_run({**off, "GET /exams": httpx.Response(404)})[0] == []
    assert [x for x in smoke_run(off)[0] if "/exams (tắt)" in x and "cần 404" in x], "a page that is there although its feature is off"
    assert [x for x in smoke_run({"GET /exams": httpx.Response(404)})[0] if "/exams (bật)" in x and "cần 200" in x]
    assert "công tắc" in smoke_run({"GET /v1/features": httpx.Response(200, json={})})[0][0]


def test_the_smoke_test_knows_which_switch_a_page_hangs_on():
    from campus247.features.registry import FEATURES
    pages = {f"/{page}": feature.key for feature in FEATURES for page in feature.pages}
    assert {page: pages.get(page) for page in smoke.SWITCHED} == smoke.SWITCHED and not set(smoke.SWITCHED) & set(smoke.PAGES)


def test_the_incident_of_19_december_is_not_healthy():
    # 200 and "ready", but the release could not be prepared and the assistant had nothing to search.
    body = {**GOOD, "rag_v2": {**GOOD["rag_v2"], "warm": "failed", "stale": True}, "dependencies": [{"name": "knowledge-release", "status": "unavailable"}]}
    assert len(smoke.problems_of(body)) == 3 and smoke.problems_of(GOOD) == [] and smoke.problems_of(None)
    assert smoke.problems_of({**GOOD, "rag_v2": {**GOOD["rag_v2"], "unit_count": 10}}, units_before=100)


def passed(*, without="", **changed):
    runs = [{"name": name, "conclusion": "success", "started_at": "2026-12-28T10:00:00Z"} for name in deploy.MUST_PASS if name != without]
    return [run | {"conclusion": changed["conclusion"]} if run["name"] == deploy.MUST_PASS[0] and "conclusion" in changed else run for run in runs]


@pytest.mark.parametrize(("runs", "why"), [
    ([], "has not run"),
    (passed(without="Web Unit & A11y Gates"), "Web Unit & A11y Gates: has not run"),
    (passed(conclusion="failure"), "failure"),
    (passed(conclusion=None), "still running"),
    ([*passed(), {"name": deploy.MUST_PASS[1], "conclusion": "failure", "started_at": "2026-12-28T11:00:00Z"}], "failure"),
])
def test_a_version_that_did_not_pass_its_checks_is_not_packed(repository, tmp_path, runs, why):
    with pytest.raises(deploy.DeployError, match=why):
        deploy.pack(repository, "HEAD", tmp_path / "b.tar.gz", checks=lambda *_: runs)
    assert not (tmp_path / "b.tar.gz").exists()


def test_a_version_that_passed_is_packed_and_a_repair_without_github_says_why(repository, tmp_path):
    again = [{"name": deploy.MUST_PASS[0], "conclusion": "failure", "started_at": "2026-12-28T09:00:00Z"}, *passed()]  # failed first, passed when run again
    assert "unchecked" not in deploy.pack(repository, "HEAD", tmp_path / "a.tar.gz", checks=lambda *_: again)

    def away(*_):
        raise deploy.DeployError("GitHub could not be asked")
    with pytest.raises(deploy.DeployError, match="could not be asked"):
        deploy.pack(repository, "HEAD", tmp_path / "b.tar.gz", checks=away)
    assert deploy.pack(repository, "HEAD", tmp_path / "b.tar.gz", checks=away, unchecked="GitHub is away")["unchecked"] == "GitHub is away"


def test_the_checks_a_version_must_pass_are_jobs_that_exist():
    workflows = "".join(path.read_text(encoding="utf-8") for path in (ROOT / ".github/workflows").iterdir())
    assert not [name for name in deploy.MUST_PASS if f"name: {name}\n" not in workflows.replace('"', "")]
