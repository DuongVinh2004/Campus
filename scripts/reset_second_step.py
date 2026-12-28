"""Take the second step of a sign-in off one account, on the server: for an administrator who lost the phone and the recovery codes.

    python scripts/reset_second_step.py --username admin             # says what would happen
    python scripts/reset_second_step.py --username admin --confirm   # does it, ends the sessions, writes the audit log

The other accounts are helped on the web, by an administrator (Quản trị hệ thống, tab Tài khoản). Safe while the runtime works.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src")]

from campus247.application.accounts.service import Accounts  # noqa: E402
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema  # noqa: E402
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402

STORE = ROOT / "infra/local/knowledge-platform-20261023/campus-ops.sqlite3"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--username", required=True)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--store", type=Path, default=STORE)
    args = parser.parse_args(argv)
    store = CampusOpsStore(args.store.resolve(strict=True))
    ensure_accounts_schema(store)
    accounts = Accounts(store, people=lambda: [], authenticate=lambda *_: "")
    on = store.one("SELECT id FROM acc_second_step WHERE username = ? AND confirmed_at IS NOT NULL", (args.username,))
    if on is None:
        print(f"{args.username}: no account of that name has a second step")
        return 1
    if not args.confirm:
        print(f"would take the second step off {args.username} and end its sessions; run again with --confirm")
        return 0
    with store.tx() as c:
        accounts.drop_second_step(c, on["id"])
        accounts.end_sessions(c, on["id"])
        store.audit(c, "system:server", "account.reset_second_step", on["id"], {"by": "scripts/reset_second_step.py"})
    print(f"{args.username} now signs in with the password alone; set the second step up again on the page Thông tin cá nhân")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
