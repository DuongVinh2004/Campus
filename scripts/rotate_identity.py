"""Replace a password or a signing key in a local account file (the owner runs this; nothing calls it).

    python scripts/rotate_identity.py password    --identity <file> --username <name>
    python scripts/rotate_identity.py signing-key --identity <file>

For a leaked password, a lost laptop or a copied backup. `password` writes a new random password for one account and also
replaces the signing key, because a session somebody already holds would otherwise live on for up to an hour; --keep-sessions
leaves the key alone. `signing-key` signs out everyone of that file and changes no password.

Works on every local account file (owner with its contributors, staff, student, learning, campus directory). The file is
copied first and replaced atomically. The new password goes to a new file next to it and is never printed. The API reads the
file again on the next request, so no restart is needed."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import sys
from datetime import datetime
from pathlib import Path


def accounts_of(directory: dict) -> list[dict]:
    """Every entry that holds a password: the file's own account, its contributors, or its list of accounts."""
    own = [directory] if "password_hash" in directory else []
    return own + list(directory.get("contributors", [])) + list(directory.get("accounts", []))


def _write_private(path: Path, value: dict, *, exclusive: bool) -> None:
    flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def rotate(identity: Path, *, username: str | None, new_key: bool, now: datetime | None = None) -> dict[str, Path | None]:
    """Change one password (`username`) and/or the signing key. Returns the copy of the old file and the new credentials file."""
    directory = json.loads(identity.read_text(encoding="utf-8"))
    if len(bytes.fromhex(directory.get("signing_key", ""))) != 32 or not accounts_of(directory):
        raise ValueError("not a local account file")
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    credentials = None
    if username is not None:
        account = next((a for a in accounts_of(directory) if a["username"] == username), None)
        if account is None:
            raise ValueError("no account with this username in the file")
        password, salt = secrets.token_urlsafe(18), secrets.token_bytes(16)
        account["salt"] = salt.hex()
        account["password_hash"] = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()
        credentials = identity.with_name(f"{identity.stem}-new-password-{stamp}.json")
    if new_key:
        directory["signing_key"] = secrets.token_hex(32)
    copy = identity.with_name(f"{identity.name}.bak-{stamp}")
    if copy.exists():
        raise ValueError("a copy with this time already exists; run again in a second")
    if credentials is not None:  # written first: a password nobody can read would lock the person out
        _write_private(credentials, {"username": username, "password": password}, exclusive=True)
    shutil.copy2(identity, copy)
    staged = identity.with_name(identity.name + ".new")
    _write_private(staged, directory, exclusive=False)
    shutil.copystat(identity, staged)
    os.replace(staged, identity)
    return {"copy": copy, "credentials": credentials}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    password = commands.add_parser("password", help="a new random password for one account")
    password.add_argument("--username", required=True)
    password.add_argument("--keep-sessions", action="store_true", help="do not replace the signing key")
    key = commands.add_parser("signing-key", help="sign out everyone of this file")
    for command in (password, key):
        command.add_argument("--identity", type=Path, required=True, help="the account file, e.g. owner-identity.json")
    args = parser.parse_args(argv)
    try:
        done = rotate(args.identity, username=getattr(args, "username", None),
                      new_key=args.command == "signing-key" or not args.keep_sessions)
    except (ValueError, OSError, KeyError, AttributeError) as error:
        print(f"ROTATE_FAILED: {error}", file=sys.stderr)
        return 1
    if done["credentials"]:
        print(f"New password for '{args.username}': {done['credentials']} (not printed). Hand it over, then delete the file.")
    if args.command == "signing-key" or not args.keep_sessions:
        print("Signing key replaced: everyone of this file has to sign in again.")
    print(f"Old file: {done['copy']}. It holds the old hashes and key: delete it once sign-in works.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
