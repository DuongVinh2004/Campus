"""Build the release bundle that goes to the cloud server: code and runtime artifacts, never secrets or live state.

  python infra/gcp/make_bundle.py --dry-run                      # list roots, file counts, sizes and every excluded file
  python infra/gcp/make_bundle.py --out <new dir outside the repo or under infra/local>

A git clone is not enough: the model server and the gateway import modules from infra/local/rag-fixture that are not in
git (acceptance_live_20261006_18.py, m2_budget_20261012_74.py, onnx_graph_20261011_30.py ...), and the models, the index
and the Linux runtime pins live there too. This script packs exactly what infra/cloud/docker/simulate.sh mounted in the
4-CPU rehearsal (rag-fixture, data/rag_v2_index/<index>, the newest models state) plus the tracked code the image copied.

Live state (database, identity files, signing keys, ledger) is NOT packed: it travels in a backup made by
infra/cloud/backup.py and is restored on the server with `campus247-restore`. Credentials, passwords, .env files, tokens and
private keys are refused by name even if they sit inside a packed root; the dry run lists every refused path.

Output: <out>/campus247-release.tar (uncompressed: the models do not compress) and <out>/MANIFEST.json with the SHA-256 and
size of every file, the git commit and the index used. The output directory must not exist (nothing is overwritten).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Tracked code, as copied by infra/cloud/docker/Dockerfile, plus the web app (built on the server by build_frontend.sh).
# config/ holds the published policy rules, their vocabulary and the procedure playbooks the API loads at start.
CODE = ("pyproject.toml", "uv.lock", "scripts", "services", "packages", "contracts", "config", "infra/profiles", "infra/cloud",
        "infra/gcp", "evals/load", "evals/runners", "evals/datasets/rag-v2", "apps/web", "package.json", "pnpm-lock.yaml",
        "pnpm-workspace.yaml")
# Untracked runtime artifacts, as mounted by infra/cloud/docker/simulate.sh.
ARTIFACTS = ("infra/local/rag-fixture", "data/rag_v2_vendor")
SKIP_DIRS = {"__pycache__", ".pytest_cache", "node_modules", ".next", ".terraform", ".git"}
SECRET_PATTERNS = ("*credentials*.json", "*bootstrap-password*", ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx",
                   "*secret*", "*.token", "identity*.json", "*-identity.json", "local-connection.json", "*.tfstate*",
                   "terraform.tfvars", "restic-password*")


# Tracked code holds modules such as secret handling code; only files that are secrets by their very name are refused there.
CODE_SECRET_PATTERNS = ("*credentials*.json", "*bootstrap-password*", ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx",
                        "*.tfstate*", "terraform.tfvars")


# Public files whose names look like secrets: the CA bundle shipped inside verified packages (tokenizers-linux-20261115 is
# checked file by file) and Python modules named after secret handling.
NOT_SECRETS = ("cacert.pem",)


def is_secret(path: Path, patterns=SECRET_PATTERNS) -> bool:
    name = path.name.casefold()
    if name in NOT_SECRETS or (name.endswith(".py") and not name.startswith(".env")):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def unix_mode(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """Windows has no executable bit, so a bundle made there would unpack every script as 0644 (a unit or script that runs
    one directly then fails with 203/EXEC or "Permission denied"). Shell scripts get 0755, everything else 0644."""
    if info.isfile():
        info.mode = 0o755 if info.name.endswith(".sh") else 0o644
    return info


def tracked(paths) -> list[Path]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *paths], check=True, capture_output=True).stdout
    return [ROOT / p for p in out.decode("utf-8").split("\0") if p]


def walk(relative: str) -> list[Path]:
    base = ROOT / relative
    if not base.exists():
        raise SystemExit(f"MISSING_ARTIFACT: {relative}")
    files = []
    for path in base.rglob("*"):
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.is_symlink():
            raise SystemExit(f"SYMLINK_REFUSED: {path.relative_to(ROOT).as_posix()}")
        try:
            regular = path.is_file()
        except OSError:
            # A WSL/Linux symlink (e.g. libonnxruntime.so -> .so.1.30.0) that Windows cannot open: Python does not see it as a
            # link, and stat fails. Nothing loads through those names (the pinned record names the real file), so it is left
            # out and listed in the manifest instead of stopping the bundle.
            UNREADABLE_LINKS.append(path.relative_to(ROOT).as_posix())
            continue
        if regular:
            files.append(path)
    return files


UNREADABLE_LINKS: list[str] = []


def newest_models_state() -> str:
    states = sorted(p for p in (ROOT / "infra/local").glob("campus-run-*/models") if p.is_dir())
    if not states:
        raise SystemExit("MISSING_ARTIFACT: infra/local/campus-run-*/models (model server predecessor state)")
    return states[-1].relative_to(ROOT).as_posix()


def collect(index: str, extra_indexes=()) -> tuple[dict[str, list[Path]], list[str]]:
    groups: dict[str, list[Path]] = {"code (git)": [p for p in tracked(CODE) if p.is_file()]}
    for relative in (*ARTIFACTS, index, *extra_indexes, newest_models_state()):
        groups[relative] = walk(relative)
    refused = []
    for name, files in groups.items():
        kept = []
        patterns = CODE_SECRET_PATTERNS if name == "code (git)" else SECRET_PATTERNS
        for path in files:
            if is_secret(path, patterns):
                refused.append(path.relative_to(ROOT).as_posix())
            else:
                kept.append(path)
        groups[name] = kept
    return groups, sorted(refused)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # Must match CAMPUS247_RAG_V2_INDEX in infra/cloud/render_units.py (the unit reads only this one index).
    parser.add_argument("--index", default="data/rag_v2_index/embedded-layout-20261223f")
    # The API loads --index at start, then swaps to the index snapshot the knowledge registry names READY for the current
    # release (rag_v2_index_registry.path). Pass that snapshot here too, or the server keeps serving a stale index and
    # logs rag_v2_reload_failed (README step 7 shows the query).
    parser.add_argument("--extra-index", action="append", default=[], metavar="DIR")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    groups, refused = collect(args.index, args.extra_index)
    total = 0
    for name, files in groups.items():
        size = sum(p.stat().st_size for p in files)
        total += size
        print(f"{name:55s} {len(files):7d} files {size / 2**20:10.1f} MB")
    print(f"{'TOTAL':55s} {sum(len(f) for f in groups.values()):7d} files {total / 2**20:10.1f} MB")
    print(f"refused as secrets: {len(refused)}")
    print(f"unreadable links left out: {len(UNREADABLE_LINKS)}")
    for path in UNREADABLE_LINKS:
        print("  -", path)
    for path in refused:
        print("  -", path)
    if args.dry_run:
        return 0
    if args.out is None:
        parser.error("--out is required unless --dry-run")
    out = args.out.resolve()
    if out.exists():
        parser.error("OUTPUT_EXISTS: choose a new directory; nothing is overwritten")
    out.mkdir(parents=True)
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no", "--", *CODE],
                                check=True, capture_output=True, text=True).stdout.strip())
    entries = []
    with tarfile.open(out / "campus247-release.tar", "w", format=tarfile.PAX_FORMAT) as tar:
        for files in groups.values():
            for path in sorted(files):
                relative = path.relative_to(ROOT).as_posix()
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1 << 20), b""):
                        digest.update(block)
                entries.append({"path": relative, "size": path.stat().st_size, "sha256": digest.hexdigest()})
                tar.add(path, arcname=relative, recursive=False, filter=unix_mode)
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(), "git_commit": commit, "code_has_uncommitted_changes": dirty,
                "index": args.index, "extra_indexes": args.extra_index, "file_count": len(entries), "bytes": sum(e["size"] for e in entries),
                "refused_secret_paths": refused, "unreadable_links_left_out": UNREADABLE_LINKS, "files": entries}
    (out / "MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "files"}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
