"""The backup carries every learning file the API serves, says so when it cannot, and the restore drill checks them."""
import hashlib
import importlib.util
import json
import sqlite3
import sys
import tarfile
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLOUD = ROOT / "infra/cloud"
sys.path.insert(0, str(CLOUD))


def load(name: str):
    spec = importlib.util.spec_from_file_location("learning_" + name, CLOUD / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


backup = load("backup")
offsite = load("offsite")
drill = load("rehearse_restore")

CLOUD_DIR = Path("infra/local/learning-cloud-20261208")
OLD_DIR = Path("infra/local/learning-materials-20261104-01")
BIG = b"%PDF-" + b"x" * 6_000_000
KEY = "01a1a77e-b294-793e-8809-6fe4e504f936.pdf"


def put(path: Path, content: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def host(tmp_path, monkeypatch):
    root = tmp_path / "root"
    put(root / backup.STATE_REL / "local-connection.json",
        json.dumps({"host": "h", "port": 1, "user": "u", "password": "p", "database": "d"}).encode())
    put(root / CLOUD_DIR / "config.json", b"{}")
    put(root / CLOUD_DIR / "blobs" / KEY, BIG)
    put(root / CLOUD_DIR / "blobs" / "slide.png", b"png")
    put(root / CLOUD_DIR / "credentials.json", b"secret")
    put(root / CLOUD_DIR / "worker.log", b"log")
    put(root / OLD_DIR / "blobs" / "old.pdf", BIG)
    monkeypatch.setattr(backup, "run_pg", lambda tool, args, conn: Path(args[args.index("-f") + 1]).write_bytes(b"dump"))
    monkeypatch.setenv("CAMPUS_LEARNING_CONFIG", str(root / CLOUD_DIR / "config.json"))
    return root, tmp_path / "out"


def names(folder: Path) -> set[str]:
    with tarfile.open(folder / "extra.tar.gz") as tar:
        return set(tar.getnames())


def run(root: Path, out: Path):
    folder = backup.backup(root, out, None, keep=14)
    return folder, backup.verify(folder), backup.write_status(out, ok=True, started=0.0, folder=folder)


def test_the_configured_learning_folder_is_saved_whole_and_the_old_one_is_kept(host):
    folder, manifest, status = run(*host)
    saved = names(folder)
    assert {(CLOUD_DIR / "config.json").as_posix(), (CLOUD_DIR / "blobs" / KEY).as_posix(),
            (CLOUD_DIR / "blobs/slide.png").as_posix(), (OLD_DIR / "blobs/old.pdf").as_posix()} <= saved
    assert not any(name.endswith(("credentials.json", ".log")) for name in saved)
    assert manifest["learning_config"] == (CLOUD_DIR / "config.json").as_posix()
    assert status["ok"] is True and status["skipped_files"] == 0


def test_a_file_left_out_for_its_size_is_counted_and_named(host):
    root, out = host
    large = backup.EXTRA_DIRS[0] / "large.bin"
    put(root / large, BIG)
    _, manifest, status = run(root, out)
    assert manifest["skipped_too_large"] == [large.as_posix()]
    assert status["ok"] is True and status["skipped_files"] == 1


@pytest.mark.parametrize("where", ["outside", "missing"])
def test_a_learning_config_that_cannot_be_backed_up_fails_the_status(host, monkeypatch, tmp_path, where):
    root, out = host
    target = put(tmp_path / "elsewhere" / "config.json", b"{}") if where == "outside" else root / "infra/local/gone/config.json"
    monkeypatch.setenv("CAMPUS_LEARNING_CONFIG", str(target))
    folder, manifest, status = run(root, out)
    assert not any("elsewhere" in name for name in names(folder))
    assert manifest["learning_missing"] and status["ok"] is False and status["verified"] is False
    assert status["error"] == "LearningFilesMissing"


def test_an_unreadable_learning_file_fails_the_backup_run_but_it_is_still_copied_off_site(host, monkeypatch):
    root, out = host
    original = tarfile.TarFile.add

    def add(self, name, arcname=None, **kwargs):
        if str(name).endswith(KEY):
            raise PermissionError("blocked")
        return original(self, name, arcname=arcname, **kwargs)

    monkeypatch.setattr(tarfile.TarFile, "add", add)
    monkeypatch.setattr(sys, "argv", ["backup.py", "backup", "--root", str(root), "--out", str(out)])
    with pytest.raises(SystemExit) as stopped:
        backup.main()
    assert stopped.value.code == 3
    status = json.loads((out / "LAST_BACKUP.json").read_text(encoding="utf-8"))
    assert status["ok"] is False and status["learning_missing"] == 1
    assert offsite.newest_good_backup(out).name == status["folder"]


def test_the_nightly_unit_and_wrapper_see_the_learning_config_of_the_host():
    assert "EnvironmentFile=-/etc/campus247/campus247.env" in (CLOUD / "campus247-backup.service").read_text(encoding="utf-8")
    wrapper = (CLOUD / "backup.sh").read_text(encoding="utf-8")
    assert "CAMPUS_LEARNING_CONFIG" in wrapper and "/etc/campus247/campus247.env" in wrapper  # also for a run by hand


def learning_root(tmp_path: Path, storage: str) -> tuple[Path, str, list[dict]]:
    root = tmp_path / "restored"
    config = {"tenant_id": "t", "storage": storage, "blob_directory": "blobs", "database_file": "learning.sqlite3"}
    put(root / CLOUD_DIR / "config.json", json.dumps(config).encode())
    put(root / CLOUD_DIR / "blobs" / KEY, b"content")
    rows = [{"storage_key": KEY, "sha256": hashlib.sha256(b"content").hexdigest(), "byte_size": 7},
            {"storage_key": "gone.pdf", "sha256": "0" * 64, "byte_size": 1}]
    if storage == "sqlite":
        with closing(sqlite3.connect(root / CLOUD_DIR / "learning.sqlite3")) as db, db:
            db.execute("CREATE TABLE learning_state (tenant_id TEXT PRIMARY KEY, revision INTEGER, payload TEXT)")
            db.execute("INSERT INTO learning_state VALUES ('t', 1, ?)",
                       (json.dumps({"blobs": {"a": rows[0]}, "versions": {"b": rows[1]}}),))
    return root, (CLOUD_DIR / "config.json").as_posix(), rows


@pytest.mark.parametrize("storage", ["sqlite", "postgres"])
def test_the_drill_reports_learning_files_the_database_names_but_the_backup_lacks(tmp_path, storage):
    root, config, rows = learning_root(tmp_path, storage)
    asked = []
    result = drill.learning_files(root, config, postgres_rows=lambda tenant: asked.append(tenant) or rows)
    assert result == {"checked": 2, "missing": ["gone.pdf"]}
    assert asked == (["t"] if storage == "postgres" else [])


def test_a_changed_learning_file_and_a_missing_config_are_reported(tmp_path):
    root, config, _ = learning_root(tmp_path, "sqlite")
    put(root / CLOUD_DIR / "blobs" / KEY, b"changed")
    assert KEY in drill.learning_files(root, config, postgres_rows=lambda tenant: [])["missing"]
    assert drill.learning_files(root, "infra/local/gone/config.json", postgres_rows=lambda tenant: [])["missing"]


def test_missing_learning_files_fail_the_drill(tmp_path):
    backups = tmp_path / "backups"
    put(backups / "campus247-backup-20261201T000000Z" / "MANIFEST.json", b"{}")
    steps = drill.Steps(verify=lambda folder: {}, create_database=lambda name: None, restore=lambda *a: {},
                        live_tables=lambda: {}, restored_tables=lambda *a: {}, sqlite_check=lambda root: {},
                        drop_database=lambda name: None, learning_check=lambda *a: {"checked": 3, "missing": ["gone.pdf"]})
    record = drill.rehearse(backups=backups, work_dir=tmp_path / "work", steps=steps)
    assert record["ok"] is False
    assert [s for s in record["steps"] if s["name"] == "learning_result"][0]["missing"] == ["gone.pdf"]
