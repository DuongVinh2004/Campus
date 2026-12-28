"""One command that brings a committed version to the server, checks it, and takes it back when a check fails.

On the development machine (reads git only, never the working files):
  python infra/cloud/deploy.py pack --ref <commit or tag> --out campus247-<commit>.tar.gz
  It refuses a commit whose checks on GitHub have not all passed. `--unchecked "<reason>"` is for the day GitHub is away while the
  site needs a repair; the reason stays in RELEASE.json on the server.
On the server, as root:
  /opt/campus247/.venv/bin/python /opt/campus247/infra/cloud/deploy.py install <bundle> [--account FILE]
  ... deploy.py rollback            take the last installed version back
  ... deploy.py status              which commit is installed, and what was changed on the server by hand

`install`, in order: the site must be healthy; the bundle is verified file by file; data backup; copy of every file it will replace
or remove, of the environment file, the units and the Caddyfile; the web is built beside the running one; then the API and the worker
stop, the files, Python packages, database migration, units and Caddyfile that changed are put in place, and everything starts again.
It is done only when /health/ready has been good for eight readings in a row and infra/cloud/smoke.py passes. Any failure after the
copy puts all of it back. The database keeps its new schema then: a migration only adds, so the release before it still works.

The state, the retrieval index, the models and the modules of infra/local/rag-fixture that are not in git are not part of a bundle and
are never touched. Records: <root>/RELEASE.json (commit and checksum of every installed file) and /var/backups/campus247-releases/
(copies, HISTORY.jsonl, deploy.log). A terminal that goes away does not stop a deploy. One that was cut off all the same is taken back
with `rollback`; until then `install` refuses.
"""
from __future__ import annotations

import argparse
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import smoke  # noqa: E402

SCHEMA = "campus247-release-v1"
CODE = ("pyproject.toml", "uv.lock", "scripts", "services", "packages", "contracts", "config", "infra/profiles", "infra/cloud", "infra/asr",
        "infra/local/rag-fixture", "evals/load", "evals/runners", "evals/datasets/rag-v2", "apps/web", "package.json", "pnpm-lock.yaml",
        "pnpm-workspace.yaml")
NEVER = ("*credentials*.json", "*bootstrap-password*", ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.tfstate*", "terraform.tfvars")
WEB = ("apps/web/*", "packages/*", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "scripts/knowledge_platform_frontend.py")
PACKAGES = ("uv.lock", "pyproject.toml")
MIGRATIONS = ("services/api/migrations/*",)
UNITS = ("infra/cloud/render_units.py", "infra/cloud/install_units.sh", "infra/cloud/*.service", "infra/cloud/*.timer", "infra/cloud/*.socket", "infra/cloud/*.conf", "infra/cloud/52campus247-security-updates",
         "infra/cloud/backup.sh", "infra/cloud/restore.sh", "infra/cloud/rehearse.sh", "infra/profiles/*", "scripts/runtime_profile.py")
PROXY = ("infra/cloud/Caddyfile.example",)
GATEWAY = ("scripts/gateway_sidecar.py", "services/api/src/campus247/infrastructure/llm/*", "services/api/src/campus247/observability/logs.py",
           "infra/local/rag-fixture/*")
MODELS = ("scripts/serve_rag_models.py", "infra/cloud/start_models.sh", "infra/local/rag-fixture/*")
GOOD_READINGS, READING_S, WAIT_READINGS = 8, 3, 110
MIN_FREE_BYTES = 3 * 1024**3
# The API reads the index once at its start and needs the models for it. The unit of an older version calls them ready too early.
MODELS_ANSWER = ["curl", "-sf", "-o", "/dev/null", "--max-time", "5", "--retry", "240", "--retry-delay", "1", "--retry-all-errors", "http://127.0.0.1:18082/info"]
# The jobs of .github/workflows a version must have passed before it may be packed.
MUST_PASS = ("Lint, Types & Layers", "Backend Unit & Integration Gates", "Backend API & Services Gates", "Tests on a Real PostgreSQL",
             "Web Unit & A11y Gates", "The Deployed Application", "AI Safety & Release Gates", "Supply Chain and Secret Audit")
GONE = {"rolled back", "taken back by hand"}  # results after which nothing of a deploy is left


ROOT, RECORDS = Path("/opt/campus247"), Path("/var/backups/campus247-releases")


class DeployError(Exception):
    pass


class RollbackError(DeployError):
    """The server is neither the new version nor the one before."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def matches(paths, patterns) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in patterns)


def safe(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts and "\\" not in name and ":" not in name


# ------------------------------------------------------------------------------------------------ on the development machine

def check_runs(repository: Path, commit: str) -> list[dict]:
    """What GitHub recorded for a commit, read with the signed-in `gh`."""
    try:
        result = subprocess.run(["gh", "api", "--paginate", f"repos/{{owner}}/{{repo}}/commits/{commit}/check-runs?per_page=100", "--jq",
                                 ".check_runs[] | {name, conclusion, started_at}"], cwd=repository, capture_output=True, text=True, encoding="utf-8", check=False)
    except OSError as error:
        raise DeployError(f"GitHub could not be asked about {commit[:8]}: {error}") from error
    if result.returncode:
        raise DeployError(f"GitHub could not be asked about {commit[:8]}: {result.stderr.strip()[-300:]}")
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def require_passed(commit: str, runs: list[dict]) -> None:
    """Every job of MUST_PASS ran on this commit and its last run succeeded."""
    last = {run["name"]: run["conclusion"] for run in sorted(runs, key=lambda run: run["started_at"] or "")}
    wrong = [f"{name}: {last[name] or 'still running' if name in last else 'has not run'}" for name in MUST_PASS if last.get(name) != "success"]
    if wrong:
        raise DeployError(f"{commit[:8]} has not passed its checks ({'; '.join(wrong)})")


def pack(repository: Path, ref: str, out: Path, *, checks: Callable[[Path, str], list[dict]] | None = check_runs, unchecked: str = "") -> dict:
    """The committed bytes of the shipped paths. Not `git archive`: on Windows that may rewrite line endings."""
    def git(*args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(["git", "-C", str(repository), *args], input=data, capture_output=True, check=True).stdout
    commit = git("rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    if checks and not unchecked:
        require_passed(commit, checks(repository, commit))
    entries = []
    for line in git("ls-tree", "-r", "-z", commit, "--", *CODE).decode("utf-8").split("\0"):
        if line:
            head, name = line.split("\t", 1)
            mode, kind, blob = head.split()
            if kind == "blob" and mode in {"100644", "100755"} and not any(fnmatch.fnmatch(PurePosixPath(name).name.casefold(), p) for p in NEVER):
                entries.append((name, blob, 0o755 if mode == "100755" or name.endswith(".sh") else 0o644))
    raw, files, contents, at = git("cat-file", "--batch", data="".join(blob + "\n" for _, blob, _ in entries).encode()), {}, {}, 0
    for name, _, mode in entries:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[2])
        contents[name] = raw[end + 1:end + 1 + size]
        files[name] = {"sha256": digest(contents[name]), "mode": mode}
        at = end + size + 2
    release = {"schema": SCHEMA, "commit": commit, "ref": ref, **({"unchecked": unchecked} if unchecked else {}), "files": files}
    with tarfile.open(out, "x:gz") as tar:
        for name, data in [("RELEASE.json", json.dumps(release, indent=1).encode()), *contents.items()]:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), files.get(name, {}).get("mode", 0o644)
            tar.addfile(info, io.BytesIO(data))
    return release


# ------------------------------------------------------------------------------------------------ on the server

def run_command(args: list[str], env: dict[str, str] | None = None) -> str:
    # In the folder of the application: `runuser` keeps the current one, and the user of the application cannot read /root.
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, **(env or {})), check=False, cwd=ROOT)
    except OSError as error:  # the program is not there
        raise DeployError(f"{' '.join(args[:4])} could not be run: {error}") from error
    if result.returncode:
        raise DeployError(f"{' '.join(args[:4])} exited with {result.returncode}: {(result.stderr or result.stdout).strip()[-400:]}")
    return result.stdout


def read_health() -> dict | None:
    import httpx
    try:
        return httpx.get("http://127.0.0.1:8015/health/ready", timeout=8, trust_env=False).json()
    except (httpx.HTTPError, ValueError):
        return None


def tell(text: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}"
    smoke.show(line)
    with contextlib.suppress(OSError), (RECORDS / "deploy.log").open("a", encoding="utf-8") as log:  # no folder yet, or a full disk: no reason to stop half-way
        log.write(line + "\n")


@dataclass
class Host:
    """The server. Everything outside the file tree goes through here, so that order and rollback are tested without one."""
    root: Path = ROOT
    etc: Path = Path("/etc")
    sbin: Path = Path("/usr/local/sbin")
    records: Path = RECORDS
    user: str = "campus247"
    run: Callable[..., str] = run_command
    health: Callable[[], dict | None] = read_health
    smoke: Callable[..., list[str]] = smoke.run
    sleep: Callable[[float], None] = time.sleep
    free: Callable[[Path], int] = lambda path: shutil.disk_usage(path).free
    now: Callable[[], datetime] = datetime.now
    say: Callable[[str], None] = field(default=tell)

    @property
    def env_file(self) -> Path:
        return self.etc / "campus247/campus247.env"

    @property
    def caddyfile(self) -> Path:
        return self.etc / "caddy/Caddyfile"

    def settings(self) -> list[Path]:
        """Files outside the tree that a deploy may change."""
        return [self.env_file, self.caddyfile, *self.installed_by_kit()]

    def installed_by_kit(self) -> list[Path]:
        """What install_units.sh writes: units with their drop-ins, the journal and rotation settings, the commands."""
        units = [p for p in (self.etc / "systemd/system").rglob("*") if p.is_file() and p.relative_to(self.etc / "systemd/system").parts[0].startswith("campus247-")]
        single = [self.etc / "systemd/journald.conf.d/campus247.conf", self.etc / "systemd/system/apt-daily-upgrade.timer.d/campus247.conf",
                  self.etc / "apt/apt.conf.d/52campus247-security-updates", self.etc / "logrotate.d/campus247", self.etc / "campus247/watchdog.env"]
        return sorted([*units, *(p for p in single if p.is_file()), *self.sbin.glob("campus247-*")])

    def python(self, *args: str) -> list[str]:
        return ["runuser", "-u", self.user, "--", str(self.root / ".venv/bin/python"), "-B", *args]


def installed(host: Host) -> dict:
    try:
        return json.loads((host.root / "RELEASE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"commit": None, "files": {}}  # installed before this script existed


def current_digest(path: Path) -> str | None:
    return digest(path.read_bytes()) if path.is_file() else None


def read_bundle(bundle: Path, into: Path) -> dict:
    """Unpack into an empty folder; every file must be named in RELEASE.json with the checksum it has."""
    with tarfile.open(bundle, "r:gz") as tar:
        members = {member.name: member for member in tar.getmembers()}
        release = json.loads(tar.extractfile(members["RELEASE.json"]).read()) if "RELEASE.json" in members else {}
        if release.get("schema") != SCHEMA or not re.fullmatch(r"[0-9a-f]{40}", str(release.get("commit"))):
            raise DeployError("not a release bundle")
        if set(members) - {"RELEASE.json"} != set(release["files"]):
            raise DeployError("the bundle and its list of files differ")
        for name, about in release["files"].items():
            if not safe(name) or not members[name].isfile() or not matches([name], [*(c for c in CODE), *(c + "/*" for c in CODE)]):
                raise DeployError(f"unexpected file in the bundle: {name}")
            data = tar.extractfile(members[name]).read()
            if digest(data) != about["sha256"]:
                raise DeployError(f"checksum mismatch in the bundle: {name}")
            target = into / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return release


def compare(host: Host, release: dict) -> dict:
    """What changes. A file that was changed on the server by hand is replaced (it is in the copy) but named; one that the new version
    no longer has is removed only when it still is what the last deploy put there."""
    before, files = installed(host)["files"], release["files"]
    now = {name: current_digest(host.root / name) for name in {*files, *before}}
    return {"replaced": sorted(n for n in files if now[n] is not None and now[n] != files[n]["sha256"]),
            "new": sorted(n for n in files if now[n] is None),
            "removed": sorted(n for n in before if n not in files and now[n] == before[n]["sha256"]),
            "by_hand": sorted(n for n in before if now[n] is not None and now[n] != before[n]["sha256"])}


def unknown_settings(host: Host) -> list[str]:
    """Names in the settings file that no code reads: a name written wrongly was ignored without a word."""
    lines = host.env_file.read_text(encoding="utf-8").splitlines() if host.env_file.is_file() else []
    names = {line.split("=", 1)[0].strip() for line in lines if "=" in line and not line.lstrip().startswith("#")}
    read = set()
    for folder in ("scripts", "services", "infra", "packages"):
        for path in (host.root / folder).rglob("*"):
            if path.suffix in {".py", ".sh", ".service", ".cjs", ".toml"} and "node_modules" not in path.parts and (folder, "local") != path.relative_to(host.root).parts[:2]:
                read.update(re.findall(r"[A-Z][A-Z0-9_]{3,}", path.read_text(encoding="utf-8", errors="replace")))
    return sorted(names - read)


def put_files(host: Host, source: Path, names, release: dict) -> None:
    for name in names:
        target = host.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".deploy")
        shutil.copyfile(source / name, temporary)
        os.chmod(temporary, release["files"][name]["mode"])
        os.replace(temporary, target)


def wait_good(host: Host, units_before: int | None) -> None:
    good, wrong = 0, ["not read yet"]
    for _ in range(WAIT_READINGS):
        wrong = smoke.problems_of(host.health(), units_before)
        good = 0 if wrong else good + 1
        if good == GOOD_READINGS:
            return
        host.sleep(READING_S)
    raise DeployError("not healthy: " + "; ".join(wrong))


def kept_as(host: Host, path: Path) -> str:
    """Where a settings file is in a copy."""
    return (Path("sbin") / path.name if path.parent == host.sbin else Path("etc") / path.relative_to(host.etc)).as_posix()


def copy_settings(host: Host, into: Path, only: set[str] | None = None) -> None:
    for path in host.settings():
        if path.is_file() and (only is None or kept_as(host, path) in only):
            target = into / kept_as(host, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def settings_digests(host: Host) -> dict[str, str]:
    return {kept_as(host, path): digest(path.read_bytes()) for path in host.settings() if path.is_file()}


def save(host: Host, folder: Path, plan: dict) -> None:
    """Everything needed to put the present version back."""
    with tarfile.open(folder / "before.tar", "w") as tar:
        for name in [*plan["replaced"], *plan["removed"], "RELEASE.json"]:
            if (host.root / name).is_file():
                tar.add(host.root / name, arcname=name, recursive=False)
    copy_settings(host, folder)
    (folder / "PLAN.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")


def stop(host: Host) -> None:
    host.run(["systemctl", "stop", "campus247-worker", "campus247-api"])


def to_start(plan: dict) -> list[list[str]]:
    return [command for command, wanted in (
        (["systemctl", "restart", "campus247-models"], plan["models"]), (MODELS_ANSWER, plan["models"]),
        (["systemctl", "restart", "campus247-gateway"], plan["gateway"]), (["systemctl", "start", "campus247-api"], True),
        (["systemctl", "restart", "campus247-frontend"], plan["web"] or plan["units"]), (["systemctl", "start", "campus247-worker"], True)) if wanted]


def sync_packages(host: Host) -> None:
    host.run(["/opt/uv/bin/uv", "sync", "--frozen", "--no-dev", "--project", str(host.root)],
             {"UV_PROJECT_ENVIRONMENT": str(host.root / ".venv"), "UV_PYTHON_INSTALL_DIR": "/opt/uv-python"})


def install_units(host: Host) -> None:
    host.run(["bash", str(host.root / "infra/cloud/install_units.sh")], {"CAMPUS247_ROOT": str(host.root), "CAMPUS247_USER": host.user})


def restore(host: Host, folder: Path, units_before: int | None) -> None:
    """The version before, from the copy. Once its files are back, a step that fails does not keep the site down: the rest is still done."""
    plan, wrong = json.loads((folder / "PLAN.json").read_text(encoding="utf-8")), []

    def attempt(step: Callable[..., object], *args) -> None:
        try:
            step(*args)
        except DeployError as error:
            wrong.append(str(error))

    attempt(stop, host)
    for name in plan["new"]:
        (host.root / name).unlink(missing_ok=True)
    (host.root / "RELEASE.json").unlink(missing_ok=True)
    with tarfile.open(folder / "before.tar") as tar:
        tar.extractall(host.root, filter="data")
    if plan["units"]:  # a unit, timer or command that came with the version taken back; one that somebody added later stays
        left = json.loads((folder / "LEFT.json").read_text(encoding="utf-8")) if (folder / "LEFT.json").is_file() else None
        for path in host.installed_by_kit():
            if not (folder / kept_as(host, path)).is_file() and (left is None or kept_as(host, path) in left):
                if path.suffix in {".timer", ".socket"}:
                    attempt(host.run, ["systemctl", "disable", "--now", path.name])
                path.unlink()
    for place, kept in [(p, k) for p in ("etc", "sbin") for k in (folder / p).rglob("*") if k.is_file()]:
        target = (host.etc if place == "etc" else host.sbin) / kept.relative_to(folder / place)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            target.write_bytes(kept.read_bytes())  # keeps the owner and mode of the file
        else:
            shutil.copy2(kept, target)
    if plan["packages"]:
        attempt(sync_packages, host)
    if plan["units"]:
        attempt(host.run, ["systemctl", "daemon-reload"])
        if (host.root / "infra/cloud/install_units.sh").is_file():
            attempt(install_units, host)  # also the commands in /usr/local/sbin
    if plan["proxy"]:
        attempt(host.run, ["systemctl", "reload", "caddy"])
    for command in to_start(plan):
        attempt(host.run, command)
    attempt(wait_good, host, units_before)
    if wrong:
        raise DeployError("; ".join(wrong))


def switch(host: Host, folder: Path, plan: dict, release: dict) -> None:
    staged = folder / "new"
    if plan["web"]:
        host.say("web build (the running site is not touched)")
        put_files(host, staged, [n for n in (*plan["replaced"], *plan["new"]) if matches([n], WEB)], release)
        host.run(["bash", str(host.root / "infra/cloud/build_frontend.sh")], {"CAMPUS247_ROOT": str(host.root)})
    if plan["proxy"]:
        # Checked before anything stops: a mistake in it would take the whole site off the network.
        domain = re.search(r"^([\w.-]+\.\w+) \{", host.caddyfile.read_text(encoding="utf-8"), re.M)
        if domain is None:
            raise DeployError("no domain found in the present Caddyfile")
        text = (staged / PROXY[0]).read_text(encoding="utf-8").replace("{$CAMPUS247_DOMAIN}", domain[1])
        (folder / "Caddyfile").write_text(text, encoding="utf-8")
        host.run(["caddy", "validate", "--adapter", "caddyfile", "--config", str(folder / "Caddyfile")])
    host.say("switch: the site answers again in about half a minute")
    stop(host)
    put_files(host, staged, [*plan["replaced"], *plan["new"]], release)
    for name in plan["removed"]:
        (host.root / name).unlink(missing_ok=True)
    if plan["packages"]:
        sync_packages(host)
    if plan["migrations"]:
        host.run([*host.python(str(host.root / "scripts/knowledge_platform.py"), "migrate", "--revision", "latest")])
    if plan["units"]:
        install_units(host)
    if plan["proxy"]:
        host.caddyfile.write_bytes((folder / "Caddyfile").read_bytes())
        host.run(["systemctl", "reload", "caddy"])
    for command in to_start(plan):
        host.run(command)


def record(host: Host, **entry) -> None:
    path = host.records / "HISTORY.jsonl"
    cut = path.is_file() and not path.read_bytes().endswith(b"\n")  # the line of a deploy that lost its power
    with path.open("a", encoding="utf-8") as history:
        history.write("\n" * cut + json.dumps({"at": host.now().isoformat(timespec="seconds"), **entry}, ensure_ascii=False) + "\n")


def last_in_place(host: Host) -> dict | None:
    """The newest deploy that was not taken back: installed, or cut off, or one whose rollback failed."""
    path = host.records / "HISTORY.jsonl"
    newest = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []:
        with contextlib.suppress(ValueError):  # a line half written when the power went
            entry = json.loads(line)
            newest[entry["stamp"]] = entry
    return next((entry for entry in reversed(newest.values()) if entry["result"] not in GONE), None)


def install(host: Host, bundle: Path, *, account: Path | None = None, public: str | None = None) -> bool:
    if (last := last_in_place(host)) and last["result"] != "installed":
        raise DeployError(f"the deploy of {last['stamp']} did not end ({last['result']}); take it back first: deploy.py rollback")
    health = host.health()
    if wrong := smoke.problems_of(health):
        raise DeployError("the running version is not healthy, repair that first: " + "; ".join(wrong))
    units_before = ((health or {}).get("rag_v2") or {}).get("unit_count")
    if host.free(host.root) < MIN_FREE_BYTES:
        raise DeployError("less than 3 GB of free disk space")
    host.records.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = host.now().strftime("%Y%m%d-%H%M%S")
    folder = host.records / stamp
    folder.mkdir(mode=0o700)
    release = read_bundle(bundle, folder / "new")
    plan = compare(host, release)
    changed = [*plan["replaced"], *plan["new"], *plan["removed"]]
    plan |= {"stamp": stamp, "commit": release["commit"], "before": installed(host)["commit"], "units_before": units_before}
    plan |= {name: matches(changed, patterns) for name, patterns in (("web", WEB), ("packages", PACKAGES), ("migrations", MIGRATIONS), ("units", UNITS),
                                                                      ("proxy", PROXY), ("gateway", GATEWAY), ("models", MODELS))}
    host.say(f"{stamp}: {plan['before'] or 'unknown'} -> {release['commit']}: {len(plan['replaced'])} replaced, {len(plan['new'])} new, "
             f"{len(plan['removed'])} removed; also " + (", ".join(k for k in ("web", "packages", "migrations", "units", "proxy", "gateway", "models") if plan[k]) or "nothing else"))
    if plan["by_hand"]:
        host.say(f"changed on the server by hand since the last deploy ({len(plan['by_hand'])}): " + ", ".join(plan["by_hand"][:8]))
    if unknown := unknown_settings(host):
        host.say("settings that no code reads, check the spelling: " + ", ".join(unknown))
    if not changed:
        shutil.rmtree(folder)
        host.say("this version is installed already")
        return True
    if plan["packages"]:
        host.run(["/opt/uv/bin/uv", "--version"])  # missed now rather than after the stop
    host.say("data backup")
    host.run(["systemctl", "start", "campus247-backup.service"])  # waits for the end; a failed backup stops the deploy here
    save(host, folder, plan)
    record(host, stamp=stamp, commit=release["commit"], result="started")
    try:
        switch(host, folder, plan, release)
        wait_good(host, units_before)
        (host.root / "RELEASE.json").write_text(json.dumps(release, indent=1), encoding="utf-8")
        failed = host.smoke(base="http://127.0.0.1:8015", public=public, account=smoke.read_account(account) if account else None, units_before=units_before)
        if failed:
            raise DeployError("smoke test: " + "; ".join(failed))
        (folder / "LEFT.json").write_text(json.dumps(settings_digests(host), indent=1), encoding="utf-8")
    except BaseException as error:  # noqa: BLE001 -- whatever happened, the version before it comes back
        host.say(f"FAILED ({type(error).__name__}: {error}). Taking {stamp} back")
        try:
            restore(host, folder, units_before)
        except BaseException as second:
            with contextlib.suppress(OSError):  # a full disk; "started" stays, which `rollback` takes back as well
                record(host, stamp=stamp, commit=release["commit"], result="rollback failed", why=str(error)[:300])
            raise RollbackError(f"THE ROLLBACK FAILED TOO, THE SITE MAY BE DOWN: {type(second).__name__}: {second}. The files of before are in {folder}; "
                                "repair the cause, then: deploy.py rollback") from second
        record(host, stamp=stamp, commit=release["commit"], result="rolled back", why=str(error)[:300])
        host.say(f"RESULT rolled back: {plan['before'] or 'the version before'} is running")
        return False
    finally:
        shutil.rmtree(folder / "new", ignore_errors=True)
    record(host, stamp=stamp, commit=release["commit"], result="installed")
    host.say(f"RESULT installed {release['commit']}" + ("" if account else " (no test account given: sign-in, an answer and a booking preview were not checked)"))
    return True


def rollback(host: Host) -> str:
    """Take back the newest deploy that is still in place, also one that was cut off."""
    last = last_in_place(host)
    if last is None:
        raise DeployError("no installed deploy to take back")
    folder = host.records / last["stamp"]
    plan = json.loads((folder / "PLAN.json").read_text(encoding="utf-8"))
    host.say(f"taking {last['stamp']} back: {last['commit']} -> {plan['before'] or 'the version before'}")
    check = host.root / "scripts/check_academic_records.py"
    if check.is_file():  # asked before the files go back: the version before may not know the accounts page
        try:
            changed = host.run(host.python(str(check), "--before-rollback")).strip()
        except DeployError as error:
            changed = f"could not be read ({error})"
        if changed:
            host.say("accounts changed on the web; a version without the accounts page treats them as before, lock those that must stay out:\n" + changed)
    if (folder / "LEFT.json").is_file():
        left = json.loads((folder / "LEFT.json").read_text(encoding="utf-8"))
        if since := {name for name, now in settings_digests(host).items() if left.get(name) != now}:
            kept = folder / f"since-{host.now():%Y%m%d-%H%M%S}"  # never over the copy of an earlier try
            copy_settings(host, kept, since)
            host.say(f"settings changed after that deploy are kept in {kept}; enter again what is still needed: " + ", ".join(sorted(since)))
    try:
        restore(host, folder, plan["units_before"])
    except Exception as error:
        raise RollbackError(f"THE ROLLBACK FAILED, THE SITE MAY BE DOWN: {type(error).__name__}: {error}. The files of before are in {folder}; "
                            "repair the cause, then run it again") from error
    record(host, stamp=last["stamp"], commit=last["commit"], result="taken back by hand")
    host.say("RESULT rolled back")
    return last["stamp"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("pack")
    one.add_argument("--ref", required=True)
    one.add_argument("--out", type=Path, required=True)
    one.add_argument("--unchecked", default="", metavar="REASON", help="pack without asking GitHub; the reason is recorded in the release")
    one = commands.add_parser("install")
    one.add_argument("bundle", type=Path)
    one.add_argument("--account", type=Path, help="test student for the smoke test (smoke.py); the question it asks is a paid one")
    one.add_argument("--public", help="address to check from the outside, for example https://chat.example.edu.vn")
    commands.add_parser("rollback")
    commands.add_parser("status")
    args = parser.parse_args()
    if args.command == "pack":
        try:
            release = pack(HERE.parents[1], args.ref, args.out, unchecked=args.unchecked.strip())
        except DeployError as error:
            print(f"NOT PACKED: {error}", file=sys.stderr)
            return 1
        print(f"{release['commit']}: {len(release['files'])} files, {args.out.stat().st_size} bytes, sha256 {digest(args.out.read_bytes())}")
        return 0
    host = Host()
    if args.command == "status":
        release = installed(host)
        plan = compare(host, {"files": release["files"]})
        print(json.dumps({"commit": release["commit"], "files": len(release["files"]), "changed_by_hand": plan["by_hand"], "missing": plan["new"],
                          "settings_nobody_reads": unknown_settings(host)}, indent=1))
        return 0
    if os.geteuid() != 0:
        parser.error("run as root")
    import fcntl

    def told_to_stop(*_):
        raise DeployError("told to stop")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # a lost connection; the commands it runs inherit this
    signal.signal(signal.SIGTERM, told_to_stop)
    RECORDS.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open("/run/campus247-deploy.lock", "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            if args.command == "rollback":
                rollback(host)
                return 0
            return 0 if install(host, args.bundle, account=args.account, public=args.public) else 1
        except DeployError as error:
            host.say(f"STOPPED, nothing was changed: {error}" if args.command == "install" and not isinstance(error, RollbackError) else f"RESULT {error}")
            return 1


if __name__ == "__main__":
    sys.exit(main())
