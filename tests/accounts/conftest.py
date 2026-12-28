"""Real account files in a temporary folder, and two API processes over them: each has its own adapters, overlay and store object."""
import base64
import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from campus247.application.accounts.profile import Profiles
from campus247.application.accounts.second_step import SecondStep
from campus247.application.accounts.service import Accounts
from campus247.application.campus_ops.service import CampusOpsService
from campus247.application.identity.sign_in import PasswordSignIn
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity import local_directory, local_learning, local_owner, local_staff, local_student
from campus247.infrastructure.identity.account_overlay import AccountOverlay
from campus247.infrastructure.identity.login_throttle import SharedLoginThrottle
from campus247.infrastructure.identity.secret_box import SecretBox, shared_key
from campus247.infrastructure.identity.sign_in_log import SignInLog, network_of
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.campus_ops import OpsError

TENANT = "campus-test"
PASSWORD = "Mat-Khau-Cu-1"
HOME = "203.0.113.7"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def _password():
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "password_hash": hashlib.scrypt(PASSWORD.encode(), salt=salt, n=16384, r=8, p=1).hex()}


def _files(folder):
    ids = {name: generate_uuid7() for name in ("owner", "contributor", "student", "staff", "admin", "gv.hoc", "sv.an", "sv.binh", "gv.lan", "qldt", "bgh")}
    held, base = _password(), {"tenant": TENANT, "university_identity_verified": False, "signing_key": secrets.token_hex(32)}  # one hash is slow enough

    def person(name, role, label, **place):
        return {"username": name, "subject_id": ids[name], "role": role, "display_name": label, **place, **held}
    files = {
        "owner-identity": {**base, "issuer": local_owner.ISSUER, "username": "owner", "owner_id": ids["owner"], "agent_id": generate_uuid7(), **held,
                           "contributors": [{"id": ids["contributor"], "username": "contributor", "display_name": "Người đóng góp", **held}]},
        "student-identity": {**base, "schema": "local-student-v1", "issuer": local_student.ISSUER, "role": "STUDENT", "username": "student",
                             "subject_id": ids["student"], "student_code": "LOCAL-STUDENT-001", **held},
        "staff-identity": {**base, "schema": "local-staff-v1", "issuer": local_staff.ISSUER, "role": "SUPPORT_OFFICER", "username": "staff",
                           "subject_id": ids["staff"], "staff_code": "LOCAL-STAFF-001", **held},
        "learning": {**base, "schema": "local-learning-v1", "issuer": local_learning.ISSUER, "accounts": [
            {**person("admin", "SYSTEM_ADMIN", "Quản trị"), "is_synthetic": True},
            {**person("gv.hoc", "LECTURER", "Giảng viên Học", department_code="KHMT", heads_department=True), "is_synthetic": True}]},
        "directory": {**base, "schema": local_directory.SCHEMA, "issuer": local_directory.ISSUER, "simulated": True, "accounts": [
            person("sv.an", "STUDENT", "Nguyễn Văn An", student_code="SIM-0001", class_code="71CS1", program_code="CS", cohort="K71"),
            person("sv.binh", "STUDENT", "Trần Bình", student_code="SIM-0002", class_code="71CS1"),
            person("gv.lan", "LECTURER", "Lê Lan", staff_code="SIM-GV-01", department_code="CNPM"),
            person("qldt", "TRAINING_OFFICER", "Phòng Đào tạo", staff_code="SIM-CB-01"),
            person("bgh", "ACADEMIC_BOARD", "Ban giám hiệu", staff_code="SIM-CB-02")]}}
    for name, value in files.items():
        (folder / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return ids


class Process:
    """What one API process holds in memory."""

    def __init__(self, folder, clock, *, throttle=True):
        self.store = CampusOpsStore(folder / "ops.sqlite3")
        ensure_accounts_schema(self.store)
        self.adapter = local_student.LocalCampusIdentityAdapter(
            local_owner.LocalOwnerIdentityAdapter(folder / "owner-identity.json", TENANT),
            local_student.LocalStudentIdentityAdapter(folder / "student-identity.json", TENANT),
            local_learning.LocalLearningIdentityAdapter(folder / "learning.json", TENANT),
            local_staff.LocalStaffIdentityAdapter(folder / "staff-identity.json", TENANT),
            local_directory.LocalDirectoryIdentityAdapter(folder / "directory.json", TENANT),
            throttle=SharedLoginThrottle(folder / "throttle.sqlite3", per_name=50) if throttle else None)
        self.overlay = AccountOverlay(self.store)
        self.adapter.use_accounts(self.overlay)
        self.accounts = Accounts(self.store, people=self.adapter.people, authenticate=self.adapter.authenticate, network_of=network_of, clock=clock,
                                 can_create=lambda: self.adapter.directory is not None, departments=lambda: {"CNPM": "Công nghệ phần mềm", "KHMT": "Khoa học máy tính"},
                                 programmes=lambda: {"CNTT": "Chương trình Công nghệ thông tin K66 (dữ liệu mô phỏng)", "KTPM": "Kỹ thuật phần mềm"})
        self.profiles = Profiles(self.accounts)
        self.ops = CampusOpsService(self.store)
        self.ops.on_unlock = self.accounts.end_sessions
        self.log = SignInLog(folder / "sign-ins.sqlite3")
        self.adapter.is_usual = self.log.is_usual
        self.required = False  # the switch account.second_step
        self.second_step = SecondStep(self.accounts, SecretBox(shared_key(folder / "second-step.key")), lambda: self.required)
        self.sign_in = PasswordSignIn(self.adapter, self.ops.is_locked, self.log, self.accounts, self.second_step)


class AccountsWorld:
    def __init__(self, folder):
        self.folder, self.ids, self.ahead = folder, _files(folder), timedelta()
        self.bytes = {f.name: f.read_bytes() for f in folder.glob("*.json")}
        self.a, self.b = Process(folder, self.clock), Process(folder, self.clock)

    def clock(self):
        return datetime.now(UTC) + self.ahead

    def enter(self, name, password=PASSWORD, *, process=None, agent=CHROME, code="", address=HOME):
        """(token, identity) of a new session."""
        token, identity = (process or self.a).sign_in(name, password, address, agent, code)
        return SimpleNamespace(token=token, identity=identity)

    def lives(self, session):
        """Whether both processes still accept the session's token."""
        answers = set()
        for process in (self.a, self.b):
            try:
                process.adapter.resolve_token(session.token)
                answers.add(True)
            except ValueError:
                answers.add(False)
        assert len(answers) == 1, "the two processes disagree"
        return answers.pop()

    def act(self, who, action, **payload):
        preview = self.a.accounts.preview(who.identity, action, payload)
        return self.a.accounts.confirm(who.identity, preview["preview_id"], generate_uuid7())

    def reset(self, admin, name, reason="Quên mật khẩu, đã kiểm tra thẻ"):
        return self.act(admin, "account.reset_password", subject_id=self.ids[name], reason=reason)["accounts"][0]["temporary_password"]

    @staticmethod
    def refused(call):
        """(status, code) of the refusal; the test fails when the call goes through."""
        with pytest.raises(OpsError) as told:
            call()
        return told.value.status, told.value.code

    def everything_stored(self):
        """Every byte the processes wrote, as text."""
        import sqlite3
        out = []
        for file in self.folder.glob("*.sqlite3"):
            with sqlite3.connect(file) as held:
                out += [repr(row) for (table,) in held.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                        for row in held.execute(f'SELECT * FROM "{table}"').fetchall()]
        return "\n".join(out)


def claims(token):
    return json.loads(base64.urlsafe_b64decode(token.split(".")[0]))


@pytest.fixture()
def aw(tmp_path):
    world = AccountsWorld(tmp_path)
    yield world
    assert {f.name: f.read_bytes() for f in tmp_path.glob("*.json")} == world.bytes, "an account file changed"
