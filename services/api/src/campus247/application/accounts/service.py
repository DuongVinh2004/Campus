"""Accounts on top of the account files: temporary passwords, a person's own password and sessions, making and changing accounts.

Three kinds of account stay managed by their file on the server, so one way in always remains: the knowledge owner, the system
administrators and the local student. A password is never stored, logged or put in a preview; a temporary one is told once, in the
answer that made it. Whatever ends a person's sessions here also counts in the other API process (infrastructure/identity/account_overlay.py).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from campus247.application.two_step import Plan, Row, Step, TwoStep, conflict, invalid, missing, only, reason_of
from campus247.domain.accounts import passwords as rules
from campus247.domain.accounts.people import birth_date_of, field_of_study
from campus247.domain.service_units import UNITS
from campus247.domain.shared.plain_text import has_hidden, plain
from campus247.domain.training.timetable import iso
from campus247.ports.campus_ops import CampusOpsStorePort, uuid7
from campus247.ports.identity import IdentityContext

NOTIFY = "ACCOUNT"
ROLES = {"STUDENT": "Sinh viên", "LECTURER": "Giảng viên", "SUPPORT_OFFICER": "Cán bộ Một cửa", "TRAINING_OFFICER": "Phòng Đào tạo",
         "ACADEMIC_BOARD": "Ban giám hiệu"}
FIELDS = {"username": "tên đăng nhập", "role": "vai trò", "display_name": "họ tên", "student_code": "mã sinh viên", "staff_code": "mã cán bộ",
          "class_code": "lớp", "program_code": "ngành", "cohort": "khóa", "department_code": "bộ môn", "heads_department": "trưởng bộ môn",
          "service_unit": "đơn vị xử lý hồ sơ",
          "birth_date": "ngày sinh"}
OF_ROLE = {"STUDENT": ("student_code", "class_code", "program_code", "cohort"), "LECTURER": ("department_code", "heads_department"),
           "SUPPORT_OFFICER": ("service_unit",)}
CHANGEABLE = ("display_name", "role", "class_code", "program_code", "cohort", "department_code", "heads_department", "service_unit", "birth_date")
RIGHTS = ("role", "department_code", "heads_department", "service_unit")  # what decides what somebody may read and do
WRITTEN_BY_THE_PERSON = ("personal_email", "phone", "address", "emergency_name", "emergency_phone", "emergency_relation")
MAX_IMPORT, HASHERS = 200, 4
KEEP_SESSIONS = timedelta(days=7)
_USERNAME, _CODE = re.compile(r"[a-z0-9][a-z0-9._-]{2,59}"), re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,39}")
FILE_MANAGED = ("Tài khoản này được quản lý bằng tệp trên máy chủ, không đổi được trên web. Người vận hành máy chủ đổi mật khẩu bằng "
                "kịch bản cấp tài khoản đã dùng khi cài đặt.")
HOW_TO_READ = {"directory", "learning", "app"}

Authenticate = Callable[[str, str, str], str]


def digest(password: str) -> tuple[str, str]:
    """(salt, scrypt hash), with the cost the account files use."""
    salt = secrets.token_bytes(16)
    return salt.hex(), hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


def temporary_password() -> str:
    """Twelve characters that satisfy every rule, without the ones people confuse when they copy them."""
    sets = (rules.LOWER, rules.UPPER, rules.DIGITS, rules.SPECIAL)
    chars = [secrets.choice(s) for s in sets] + [secrets.choice(rules.LOWER + rules.UPPER + rules.DIGITS) for _ in range(8)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def device_of(user_agent: str) -> str:
    """"Chrome trên Windows": enough to recognise a session, less than what the browser sends."""
    browser = next((name for mark, name in (("Edg", "Edge"), ("OPR/", "Opera"), ("coc_coc", "Cốc Cốc"), ("SamsungBrowser", "Samsung Internet"),
                                            ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari")) if mark in user_agent), "Trình duyệt khác")
    system = next((name for mark, name in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"), ("Mac OS", "macOS"),
                                           ("Linux", "Linux")) if mark in user_agent), "")
    return f"{browser} trên {system}" if system else browser


class Accounts(TwoStep):
    previews = "acc_previews"

    def __init__(self, store: CampusOpsStorePort, *, people: Callable[[], Iterable[Mapping[str, Any]]], authenticate: Authenticate,
                 can_create: Callable[[], bool] = lambda: True, departments: Callable[[], Mapping[str, str]] | None = None,
                 programmes: Callable[[], Mapping[str, str]] = dict, network_of: Callable[[str], str] = lambda address: "", clock: Callable[[], datetime] | None = None):
        """`people` as LocalCampusIdentityAdapter.people(); `authenticate(username, password, address)` checks a password with the
        shared count of wrong guesses and returns a session token; `departments()` names the departments, when they are known;
        `programmes()` gives the code and the curriculum's name of the study programmes the training office keeps."""
        super().__init__(store, clock)
        self._programmes = programmes
        self._people, self._authenticate, self._can_create, self._departments, self._network = people, authenticate, can_create, departments, network_of
        self.steps["account.create"] = Step(("account.manage",), "Đã tạo tài khoản", self._plan_create, self._create, self._hashes)
        self.steps["account.import"] = Step(("account.manage",), "Đã tạo các tài khoản", self._plan_import, self._import, self._hashes)
        self.steps["account.update"] = Step(("account.manage",), "Đã lưu tài khoản", self._plan_update, self._update)
        self.steps["account.clear_contact"] = Step(("account.manage",), "Đã xóa thông tin liên hệ", self._plan_clear, self._clear)
        self.steps["account.reset_second_step"] = Step(("account.manage",), "Đã gỡ xác thực hai bước", self._plan_unset, self._unset)
        self.steps["account.reset_password"] = Step(("account.manage",), "Đã cấp mật khẩu tạm", self._plan_reset, self._reset, self._hashes)

    # ------------------------------------------------------------------------------------------------------ who it is
    def people(self) -> list[Mapping[str, Any]]:
        return list(self._people())

    def person(self, subject_id: Any) -> Mapping[str, Any]:
        found = next((p for p in self._people() if p["subject_id"] == subject_id), None)
        if found is None:
            raise missing("tài khoản")
        return found

    @staticmethod
    def has_web_password(person: Mapping[str, Any]) -> bool:
        """Whether the password of this account can be changed on the web."""
        roles = set(person["roles"])
        if roles & {"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"}:
            return False
        return person["source"] in HOW_TO_READ or roles == {"KNOWLEDGE_CONTRIBUTOR"} or (person["source"] == "local" and roles == {"SUPPORT_OFFICER"})

    @staticmethod
    def is_editable(person: Mapping[str, Any]) -> bool:
        """Whether the web may change who this person is: the accounts of the two lists, never an administrator."""
        return person["source"] in HOW_TO_READ and set(person["roles"]) - {"DEPARTMENT_HEAD"} <= set(ROLES)

    def department_names(self) -> Mapping[str, str]:
        return self._departments() if self._departments else {}

    def faculty_names(self) -> Mapping[str, str]:
        """code -> name, as the accounts of its lecturers carry it: the only list of faculties there is."""
        return {str(p["faculty_code"]): str(p["unit"]) for p in self._people() if p.get("faculty_code") and p.get("unit") and p.get("department_code")}

    def programme_names(self) -> Mapping[str, str]:
        return {code: field_of_study(name) or code for code, name in self._programmes().items()}

    def _managed(self, subject_id: Any, *, password: bool = False) -> Mapping[str, Any]:
        person = self.person(subject_id)
        if not (self.has_web_password(person) if password else self.is_editable(person)):
            raise conflict("FILE_MANAGED", FILE_MANAGED)
        return person

    def credentials(self, r: Any, subject_id: str) -> Row | None:
        found: Row | None = r.one("SELECT * FROM acc_credentials WHERE id = ?", (subject_id,))
        return found

    # ------------------------------------------------------------------------------------------------------- the writes
    @staticmethod
    def _bump(c: Any) -> None:
        c.execute("UPDATE acc_stamp SET version = version + 1 WHERE id = 1")

    def _set_credentials(self, c: Any, subject_id: str, values: Mapping[str, Any]) -> None:
        stamp = self.stamp()
        c.execute("""INSERT INTO acc_credentials(id, created_at, updated_at, source) VALUES(?,?,?,'APP') ON CONFLICT(id) DO NOTHING""", (subject_id, stamp, stamp))
        self.update(c, "acc_credentials", subject_id, values)
        c.execute("UPDATE acc_credentials SET at_version = (SELECT version + 1 FROM acc_stamp WHERE id = 1) WHERE id = ?", (subject_id,))

    def end_sessions(self, c: Any, subject_id: str) -> None:
        """Every session of the person stops, in every API process, from now on (also called when an account is unlocked)."""
        self._set_credentials(c, subject_id, {"sessions_valid_from": iso(self.now().replace(microsecond=0))})
        c.execute("UPDATE acc_sessions SET revoked_at = ?, updated_at = ?, revision = revision + 1 WHERE subject_id = ? AND revoked_at IS NULL",
                  (self.stamp(), self.stamp(), subject_id))
        self._bump(c)

    def _temporary(self, c: Any, subject_id: str, hashed: tuple[str, str], actor: str) -> str:
        until = iso(self.now() + rules.TEMPORARY_FOR)
        self._set_credentials(c, subject_id, {"salt": hashed[0], "password_hash": hashed[1], "must_change": 1, "temp_expires_at": until,
                                              "changed_at": self.stamp(), "changed_by": actor})
        return until

    @staticmethod
    def _hashes(payload: Row) -> list[tuple[str, tuple[str, str]]]:
        """A temporary password and its hash for each account of the request."""
        made = [temporary_password() for _ in payload.get("rows") or [None]]
        with ThreadPoolExecutor(max_workers=HASHERS, thread_name_prefix="account-hash") as pool:  # scrypt releases the interpreter
            return list(zip(made, pool.map(digest, made), strict=True))

    # ----------------------------------------------------------------------------------------------------- one account
    def _checked(self, given: Mapping[str, Any], taken: Mapping[str, set[str]], *, old: Mapping[str, Any] | None = None) -> tuple[Row, list[str]]:
        """(the account's fields, what is wrong with them). `old` when an account is changed."""
        problems: list[str] = []
        values: Row = {}
        for key in FIELDS:
            value = given.get(key)
            if key == "heads_department":
                if value not in (None, "", True, False):
                    problems.append("Ô “trưởng bộ môn” chỉ nhận có hoặc không.")
                values[key] = value is True
                continue
            if value is not None and not isinstance(value, str):
                raise invalid(f"{FIELDS[key].capitalize()} không hợp lệ.")
            values[key] = " ".join((value or "").split())
        role = values["role"]
        if role not in ROLES:  # which other fields belong to the account depends on it: say this first
            return values, [f"Vai trò phải là một trong: {', '.join(ROLES.values())}."]
        problems += [f"{FIELDS[key].capitalize()} có ký tự ẩn không nhìn thấy. Gõ lại thay vì dán." for key in FIELDS
                     if key != "heads_department" and has_hidden(values[key])]
        if not 2 <= len(values["display_name"]) <= 100:
            problems.append("Họ tên cần từ 2 đến 100 ký tự.")
        code_key = "student_code" if role == "STUDENT" else "staff_code"
        if old is None:
            values["username"] = values["username"].lower()
            if not _USERNAME.fullmatch(values["username"]):
                problems.append("Tên đăng nhập cần từ 3 đến 60 ký tự: chữ thường không dấu, số, dấu chấm, gạch nối, gạch dưới.")
            elif values["username"].casefold() in taken["username"]:
                problems.append(f"Tên đăng nhập {values['username']} đã có người dùng.")
            if not _CODE.fullmatch(values[code_key]):
                problems.append(f"Thiếu {FIELDS[code_key]}, hoặc mã có ký tự không hợp lệ.")
            elif values[code_key].casefold() in taken["code"]:
                problems.append(f"{FIELDS[code_key].capitalize()} {values[code_key]} đã thuộc một tài khoản khác.")
        for key in (key for keys in OF_ROLE.values() for key in keys):
            if values[key] and key not in OF_ROLE.get(role, ()):
                problems.append(f"{ROLES.get(role, 'Vai trò này')} không có mục “{FIELDS[key]}”.")
        for key in ("class_code", "program_code", "cohort", "department_code"):
            if values[key] and not _CODE.fullmatch(values[key]):
                problems.append(f"{FIELDS[key].capitalize()} có ký tự không hợp lệ.")
        known = self.department_names()
        if values["department_code"] and known and values["department_code"] not in known:
            problems.append(f"Không có bộ môn mang mã {values['department_code']}.")
        if values["service_unit"] and values["service_unit"] not in UNITS:
            problems.append(f"Đơn vị xử lý hồ sơ phải là một trong: {', '.join(UNITS.values())}.")
        if values["heads_department"] and not values["department_code"]:
            problems.append("Trưởng bộ môn cần có bộ môn.")
        if values["birth_date"]:
            try:
                values["birth_date"] = birth_date_of(values["birth_date"], self.today()).isoformat()
            except ValueError as exc:
                problems.append(str(exc))
        return values, problems

    def _doubts(self, rows: Iterable[Mapping[str, Any]]) -> list[str]:
        """A programme nobody has entered yet may still come, so it is said and not refused; its students would find no programme."""
        known = set(self._programmes())
        unknown = sorted({str(v["program_code"]) for v in rows if v["program_code"]} - known) if known else []
        return [f"Chưa có chương trình đào tạo nào mang mã ngành {', '.join(unknown)}. Kiểm tra lại mã: sinh viên sẽ không xem được chương trình của mình."] if unknown else []

    def _taken(self) -> dict[str, set[str]]:
        people = list(self._people())
        return {"username": {str(p["username"]).casefold() for p in people},
                "code": {str(p[key]).casefold() for p in people for key in ("student_code", "staff_code", "code") if p.get(key)}}

    def _need_directory(self) -> None:
        if not self._can_create():
            raise conflict("NO_DIRECTORY", "Máy chủ này chưa có tệp danh bạ nên chưa tạo được tài khoản trên web.")

    def _describe(self, v: Mapping[str, Any]) -> str:
        code = v.get("student_code") or v.get("staff_code") or ""
        return f"{v['display_name']} ({code}), {ROLES.get(str(v.get('role')), '').lower()}"

    def _plan_create(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, set(FIELDS))
        self._need_directory()
        values, problems = self._checked(payload, self._taken())
        return Plan(effects=[f"Tạo tài khoản {values['username']} cho {self._describe(values)}.",
                             f"Máy sinh một mật khẩu tạm, hiện đúng một lần, dùng được {int(rules.TEMPORARY_FOR.total_seconds() // 3600)} giờ. "
                             "Người dùng phải đổi mật khẩu ở lần đăng nhập đầu."],
                    problems=[{"code": "BAD_ACCOUNT", "message": m} for m in problems], warnings=self._doubts([values]) if not problems else [], data={"values": values})

    def _add(self, c: Any, values: Mapping[str, Any], prepared: tuple[str, tuple[str, str]], actor: str) -> tuple[str, Row]:
        person = {k: values[k] or None for k in FIELDS if k not in ("birth_date", "heads_department")}
        new = self.insert(c, "acc_people", {"origin": "APP", **person, "heads_department": int(values["heads_department"])})
        until = self._temporary(c, new, prepared[1], actor)
        self._set_birth(c, new, values["birth_date"])
        return new, {"username": values["username"], "display_name": values["display_name"], "code": values["student_code"] or values["staff_code"],
                     "temporary_password": prepared[0], "expires_at": until}

    def _create(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        values = plan.data["values"]
        new, once = self._add(c, values, plan.data["prepared"][0], identity.subject_id)
        self._bump(c)
        return {"subject_id": new, "username": values["username"], "_once": {"accounts": [once]}, "_audit": {"resource": new, "role": values["role"]}}

    def _set_birth(self, c: Any, subject_id: str, value: str) -> None:
        stamp = self.stamp()
        c.execute("""INSERT INTO acc_profiles(id, birth_date, created_at, updated_at, source) VALUES(?,?,?,?,'APP')
                     ON CONFLICT(id) DO UPDATE SET birth_date = excluded.birth_date, updated_at = excluded.updated_at, revision = revision + 1""",
                  (subject_id, value or None, stamp, stamp))

    # --------------------------------------------------------------------------------------------------- many accounts
    HEADINGS = {**{label: key for key, label in FIELDS.items()}, "họ và tên": "display_name"}

    def template(self, identity: IdentityContext) -> Row:
        """An empty table with the columns a file of accounts has, and one example of a student and of a lecturer."""
        self.require(identity, "account.manage")
        keys = [key for key in FIELDS]
        examples = ({"username": "sv.vidu", "role": ROLES["STUDENT"], "display_name": "Nguyễn Văn Ví Dụ", "student_code": "SIM-0000001", "class_code": "71CS1"},
                    {"username": "gv.vidu", "role": ROLES["LECTURER"], "display_name": "Trần Thị Ví Dụ", "staff_code": "SIM-GV-001", "department_code": "KHMT"})
        return {"name": "mau-tai-khoan", "sheet": "Tài khoản", "title": [], "columns": [FIELDS[key].capitalize() for key in keys],
                "rows": [[row.get(key, "") for key in keys] for row in examples]}

    def import_preview(self, identity: IdentityContext, rows: list[list[Any]]) -> Row:
        """Accounts read from a table: the first row names the columns. One wrong row and nothing is made."""
        self.require(identity, "account.manage")
        titles = {plain(label): key for label, key in self.HEADINGS.items()}
        head = [titles.get(plain(v)) for v in rows[0]] if rows else []
        if "username" not in head or "display_name" not in head or "role" not in head:
            raise invalid("Dòng đầu của tệp phải có các cột: Tên đăng nhập, Họ tên, Vai trò.", "NO_COLUMNS")
        twice = {FIELDS[key] for key in head if key and head.count(key) > 1}
        if twice:
            raise invalid(f"Cột “{', '.join(sorted(twice))}” xuất hiện hai lần. Mỗi thông tin một cột.", "NO_COLUMNS")
        named, offices = ({plain(label): key for key, label in labels.items()} for labels in (ROLES, UNITS))
        yes = {**dict.fromkeys(("x", "co", "1", "true"), True), **dict.fromkeys(("", "khong", "0", "false"), False)}
        found: list[Row] = []
        numbers: dict[int, str] = {}
        for no, row in enumerate(rows[1:], 2):
            values = {key: ("" if v is None else str(v).strip()) for key, v in zip(head, row, strict=False) if key}
            if any(values.values()):
                values["role"] = named.get(plain(values.get("role")), str(values.get("role", "")).upper())
                if office := values.get("service_unit"):
                    values["service_unit"] = offices.get(plain(office), office)
                heads = values.get("heads_department", "")
                found.append({**values, "row": no, "heads_department": yes.get(plain(heads), heads)})
                numbers |= {no: str(v) for key, v in zip(head, row, strict=False) if key in ("student_code", "staff_code") and type(v) is int}
        preview = self.preview(identity, "account.import", {"rows": found})
        # A spreadsheet turns the code 0212367 into the number 212367: a number shorter than the codes around it is worth a look.
        usual = max((len(code) for code in (*self._taken()["code"], *numbers.values()) if code.isdigit()), default=0)
        ignored = [str(title).strip() for title, key in zip(rows[0], head, strict=True) if key is None and plain(title)]
        preview["warnings"] = [
            *preview["warnings"], *(f"Dòng {no}: mã {code} ngắn hơn các mã khác. Nếu mã thật bắt đầu bằng số 0, đặt cột mã ở dạng văn bản rồi nhập lại."
                                    for no, code in numbers.items() if len(code) < usual),
            *([f"Không dùng các cột: {', '.join(ignored)[:200]}."] if ignored else [])]
        return preview

    def _plan_import(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"rows"})
        self._need_directory()
        rows = payload.get("rows")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_IMPORT or not all(isinstance(x, dict) for x in rows):
            raise invalid(f"Tệp cần có từ 1 đến {MAX_IMPORT} tài khoản.")
        taken, checked = self._taken(), []
        plan = Plan()
        for row in rows:
            only(row, {*FIELDS, "row"})
            no = row.get("row")
            values, problems = self._checked(row, taken)
            plan.problems += [{"code": "BAD_ACCOUNT", "row": no, "message": f"Dòng {no}: {m}"} for m in problems]
            taken["username"].add(str(values["username"]).casefold())  # two rows of the file may not take the same name or code either
            taken["code"].add(str(values["student_code"] or values["staff_code"]).casefold())
            checked.append(values)
        counts = {label: n for role, label in ROLES.items() if (n := sum(v["role"] == role for v in checked))}
        plan.effects = [f"Tạo {len(checked)} tài khoản: {', '.join(f'{n} {label.lower()}' for label, n in counts.items())}.",
                        "Mỗi tài khoản có một mật khẩu tạm, hiện đúng một lần ngay sau khi xác nhận. Lưu lại danh sách trước khi rời trang."]
        plan.view = {"rows": [{k: v[k] for k in ("username", "display_name", "role")} | {"code": v["student_code"] or v["staff_code"]} for v in checked]}
        plan.warnings += self._doubts(checked) if not plan.problems else []
        plan.data = {"rows": checked}
        return plan

    def _import(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        made = [self._add(c, values, prepared, identity.subject_id)[1] for values, prepared in zip(plan.data["rows"], plan.data["prepared"], strict=True)]
        self._bump(c)
        return {"created": len(made), "_once": {"accounts": made}, "_audit": {"resource": "acc_people", "accounts": len(made)}}

    # -------------------------------------------------------------------------------------------------- change, reset
    def _plan_update(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"subject_id", *CHANGEABLE})
        person = self._managed(payload.get("subject_id"))
        held = r.one("SELECT birth_date FROM acc_profiles WHERE id = ?", (person["subject_id"],))
        role = next(x for x in person["roles"] if x != "DEPARTMENT_HEAD")
        now = {**{key: person.get(key) or "" for key in CHANGEABLE}, "role": role, "heads_department": bool(person.get("heads_department")),
               "birth_date": (held or {}).get("birth_date") or ""}
        if payload.get("role", role) != role and "STUDENT" in (payload["role"], role):
            raise conflict("OTHER_KIND", "Không đổi qua lại giữa sinh viên và cán bộ. Tạo tài khoản mới rồi khóa tài khoản cũ.")
        values, problems = self._checked({**now, **{k: v for k, v in payload.items() if k != "subject_id"}}, self._taken(), old=person)
        changed = [key for key in CHANGEABLE if values[key] != now[key]]
        plan = Plan(problems=[{"code": "BAD_ACCOUNT", "message": m} for m in problems], data={"person": person, "values": values, "changed": changed, "before": now})
        if not changed and not problems:
            raise conflict("NOTHING_CHANGED", "Không có gì thay đổi để lưu.")
        row = r.one("SELECT revision FROM acc_people WHERE id = ?", (person["subject_id"],))
        plan.expect = {"person": row["revision"] if row else 0}
        plan.effects = [f"Sửa {', '.join(FIELDS[key] for key in changed)} của {person['display_name']} ({person['code']})."]
        if set(RIGHTS) & set(changed):
            plan.effects.append("Quyền thay đổi nên mọi phiên đang đăng nhập của người này sẽ kết thúc.")
        if "program_code" in changed and not problems:
            plan.warnings += self._doubts([values])
        if "heads_department" in changed and values["heads_department"]:
            other = [p["display_name"] for p in self._people() if p.get("heads_department") and p.get("department_code") == values["department_code"]]
            if other:
                plan.warnings.append(f"Bộ môn này đang có trưởng bộ môn: {', '.join(other)}.")
        return plan

    def _update(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        person, values, changed = plan.data["person"], plan.data["values"], plan.data["changed"]
        subject = person["subject_id"]
        fields = {key: int(values[key]) if key == "heads_department" else values[key] for key in changed if key != "birth_date"}
        if fields:
            stamp = self.stamp()
            c.execute("INSERT INTO acc_people(id, origin, created_at, updated_at, source) VALUES(?,'FILE',?,?,'APP') ON CONFLICT(id) DO NOTHING",
                      (subject, stamp, stamp))
            self.update(c, "acc_people", subject, fields)
        if "birth_date" in changed:
            self._set_birth(c, subject, values["birth_date"])
        if set(RIGHTS) & set(changed):
            self.end_sessions(c, subject)
        self._bump(c)
        # What decides somebody's rights is written down as it was and as it is; a name or a birthday is not copied into the log.
        rights = {f"{key}_{when}": state[key] for key in RIGHTS if key in changed
                  for when, state in (("before", plan.data["before"]), ("after", values))}
        return {"subject_id": subject, "_audit": {"resource": subject, "fields": changed, **rights}}

    def _plan_clear(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """For a request to delete personal data: what the person wrote goes, what the school keeps stays (QĐ 1486 Điều 21.2)."""
        only(payload, {"subject_id", "reason"})
        person, reason = self.person(payload.get("subject_id")), reason_of(payload)
        held = r.one("SELECT * FROM acc_profiles WHERE id = ?", (person["subject_id"],))
        if held is None or not any(held[key] for key in WRITTEN_BY_THE_PERSON):
            raise conflict("NOTHING_TO_CLEAR", "Người này chưa ghi thông tin liên hệ nào.")
        return Plan(effects=[f"Xóa email, điện thoại, địa chỉ và liên hệ khẩn cấp của {person['display_name']} ({person['code']}). Không khôi phục được.",
                             "Kết quả học tập, điểm danh và thông tin định danh được giữ, vì trường phải lưu trữ."],
                    expect={"profile": held["revision"]}, data={"person": person, "reason": reason},
                    notices=[{"to": person["subject_id"], "kind": NOTIFY, "title": "Thông tin liên hệ của bạn đã được xóa",
                              "body": "Quản trị hệ thống đã xóa email, điện thoại, địa chỉ và liên hệ khẩn cấp bạn từng ghi.", "link": "/account"}])

    def _clear(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        subject = plan.data["person"]["subject_id"]
        self.update(c, "acc_profiles", subject, dict.fromkeys(WRITTEN_BY_THE_PERSON, ""))
        return {"subject_id": subject, "_audit": {"resource": subject, "reason": plan.data["reason"]}}

    def _plan_reset(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"subject_id", "reason"})
        person, reason = self._managed(payload.get("subject_id"), password=True), reason_of(payload)
        if person["subject_id"] == identity.subject_id:
            raise conflict("OWN_ACCOUNT", "Bạn đổi mật khẩu của mình ở trang Thông tin cá nhân.")
        held = self.credentials(r, person["subject_id"])
        return Plan(effects=[f"Cấp mật khẩu tạm cho {person['display_name']} ({person['username']}). Mật khẩu cũ và mọi phiên đang đăng nhập hết hiệu lực ngay.",
                             f"Mật khẩu tạm hiện đúng một lần, dùng được {int(rules.TEMPORARY_FOR.total_seconds() // 3600)} giờ và phải đổi khi đăng nhập."],
                    warnings=["Chỉ đưa mật khẩu sau khi đã kiểm tra đúng người (gặp trực tiếp, hoặc qua kênh liên lạc của trường)."],
                    expect={"credentials": held["revision"] if held else 0}, data={"person": person, "reason": reason},
                    notices=[{"to": person["subject_id"], "kind": NOTIFY, "title": "Mật khẩu của bạn đã được cấp lại",
                              "body": "Quản trị hệ thống vừa cấp mật khẩu tạm cho tài khoản này. Nếu bạn không yêu cầu, hãy báo ngay cho quản trị hệ thống.",
                              "link": "/account"}])

    def _reset(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        person, (password, hashed) = plan.data["person"], plan.data["prepared"][0]
        until = self._temporary(c, person["subject_id"], hashed, identity.subject_id)
        self.end_sessions(c, person["subject_id"])
        once = {"username": person["username"], "display_name": person["display_name"], "code": person["code"], "temporary_password": password, "expires_at": until}
        return {"subject_id": person["subject_id"], "_once": {"accounts": [once]}, "_audit": {"resource": person["subject_id"], "reason": plan.data["reason"]}}

    # -------------------------------------------------------------------------------------- the second step of a sign-in
    def has_second_step(self, subject_id: str) -> bool:
        return self.store.one("SELECT 1 AS found FROM acc_second_step WHERE id = ? AND confirmed_at IS NOT NULL", (subject_id,)) is not None

    def changed(self, c: Any) -> None:
        """Something the API processes hold in memory about accounts is no longer so (account_overlay.py)."""
        self._bump(c)

    def drop_second_step(self, c: Any, subject_id: str) -> None:
        c.execute("DELETE FROM acc_second_step WHERE id = ?", (subject_id,))
        self._bump(c)

    def _plan_unset(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """For somebody who lost the phone and the recovery codes. The administrators' own is taken off on the server only
        (scripts/reset_second_step.py): one stolen administrator session must not open the others."""
        only(payload, {"subject_id", "reason"})
        person, reason = self._managed(payload.get("subject_id"), password=True), reason_of(payload)
        if person["subject_id"] == identity.subject_id:
            raise conflict("OWN_ACCOUNT", "Bạn đổi điện thoại của mình ở trang Thông tin cá nhân.")
        held = r.one("SELECT revision FROM acc_second_step WHERE id = ? AND confirmed_at IS NOT NULL", (person["subject_id"],))
        if held is None:
            raise conflict("SECOND_STEP_OFF", "Tài khoản này chưa bật xác thực hai bước.")
        return Plan(effects=[f"Gỡ xác thực hai bước của {person['display_name']} ({person['username']}). Mọi phiên đang đăng nhập của người này kết thúc.",
                             "Lần sau người này đăng nhập chỉ cần mật khẩu, rồi thiết lập lại với điện thoại mới."],
                    warnings=["Chỉ gỡ sau khi đã kiểm tra đúng người (gặp trực tiếp, hoặc qua kênh liên lạc của trường)."],
                    expect={"second_step": held["revision"]}, data={"person": person, "reason": reason},
                    notices=[{"to": person["subject_id"], "kind": NOTIFY, "title": "Xác thực hai bước của bạn đã được gỡ",
                              "body": "Quản trị hệ thống vừa gỡ xác thực hai bước của tài khoản này. Nếu bạn không yêu cầu, hãy báo ngay cho quản trị hệ thống.",
                              "link": "/account"}])

    def _unset(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        subject = plan.data["person"]["subject_id"]
        self.drop_second_step(c, subject)
        self.end_sessions(c, subject)
        return {"subject_id": subject, "_audit": {"resource": subject, "reason": plan.data["reason"]}}

    # ------------------------------------------------------------------------------------------------- one's own password
    def sign_in_name(self, identity: IdentityContext) -> str:
        return str(self._managed(identity.subject_id, password=True)["username"])

    def change_password(self, identity: IdentityContext, current: str, new: str, address: str = "") -> None:
        """Change one's own password and end every session of the person."""
        self.require(identity, "account.password")
        person = self._managed(identity.subject_id, password=True)
        problems = rules.password_problems(new, (person["username"], person["code"], identity.student_code))
        if new == current:
            problems.append("Mật khẩu mới phải khác mật khẩu hiện tại.")
        if problems:
            raise invalid(" ".join(problems), "WEAK_PASSWORD")
        before = self.credentials(self.store, person["subject_id"])
        self._authenticate(person["username"], current, address)  # counts a wrong guess like a sign-in does
        salt, hashed = digest(new)
        with self.store.tx() as c:
            row = c.execute("SELECT revision FROM acc_credentials WHERE id = ?", (person["subject_id"],)).fetchone()
            if (row["revision"] if row else 0) != (before["revision"] if before else 0):
                raise conflict("PASSWORD_MOVED", "Mật khẩu vừa được đổi ở nơi khác. Đăng nhập lại rồi thử.")
            self._set_credentials(c, person["subject_id"], {"salt": salt, "password_hash": hashed, "must_change": 0, "temp_expires_at": None,
                                                            "changed_at": self.stamp(), "changed_by": identity.subject_id})
            self.end_sessions(c, person["subject_id"])
            self.store.audit(c, identity.subject_id, "account.password", person["subject_id"], {})
            self.store.notify(c, person["subject_id"], NOTIFY, "Mật khẩu của bạn vừa được đổi",
                              "Nếu không phải bạn đổi, hãy báo ngay cho quản trị hệ thống để khóa tài khoản.", "/account")

    # ------------------------------------------------------------------------------------------------------- sessions
    def mark(self) -> int:
        """Taken before a password is checked, for `opened`."""
        row = self.store.one("SELECT version FROM acc_stamp WHERE id = 1")
        return int(row["version"]) if row else 0

    def opened(self, identity: IdentityContext, address: str, user_agent: str, mark: int) -> None:
        """Record a session that just began. ValueError when the password changed, the second step was turned on, or the sessions were
        ended, since `mark`: the check of the old password and the change may have run at the same moment."""
        now = self.now()
        with self.store.tx() as c:
            held = c.execute("SELECT max(at_version) AS at_version FROM (SELECT at_version FROM acc_credentials WHERE id = ? UNION ALL SELECT at_version FROM acc_second_step WHERE id = ?)",
                             (identity.subject_id, identity.subject_id)).fetchone()
            if held is not None and (held["at_version"] or 0) > mark:
                raise ValueError("How this account signs in changed during the sign-in")
            c.execute("DELETE FROM acc_sessions WHERE expires_at < ?", (iso(now - KEEP_SESSIONS),))
            c.execute("""INSERT INTO acc_sessions(id, token_hash, subject_id, expires_at, device, network, created_at, updated_at, source)
                         VALUES(?,?,?,?,?,?,?,?,'APP') ON CONFLICT(token_hash) DO NOTHING""",
                      (uuid7(), hashlib.sha256(identity.session_id.encode()).hexdigest(), identity.subject_id, iso(identity.expires_at),
                       device_of(user_agent), self._network(address), iso(now), iso(now)))

    def extended(self, identity: IdentityContext, until: datetime) -> None:
        """A session goes on until then. ValueError when it was closed: a sign-out and a renewal may run at the same moment."""
        token = hashlib.sha256(identity.session_id.encode()).hexdigest()
        with self.store.tx() as c:
            row = c.execute("SELECT id, revoked_at FROM acc_sessions WHERE token_hash = ?", (token,)).fetchone()
            if row is None or row["revoked_at"]:
                raise ValueError("Session closed")
            self.update(c, "acc_sessions", row["id"], {"expires_at": iso(until)})

    def _live(self, identity: IdentityContext) -> list[Row]:
        self.require(identity, "account.profile")
        return self.store.query("SELECT * FROM acc_sessions WHERE subject_id = ? AND revoked_at IS NULL AND expires_at > ? ORDER BY created_at DESC",
                                (identity.subject_id, iso(self.now())))

    def sessions(self, identity: IdentityContext) -> Row:
        mine = hashlib.sha256(identity.session_id.encode()).hexdigest()
        return {"items": [{"id": s["id"], "device": s["device"], "network": s["network"], "created_at": s["created_at"], "expires_at": s["expires_at"],
                           "current": s["token_hash"] == mine} for s in self._live(identity)]}

    def close_sessions(self, identity: IdentityContext, session_row: str | None = None) -> Row:
        """Close one session of the caller, or all but the one they are using."""
        mine = hashlib.sha256(identity.session_id.encode()).hexdigest()
        chosen = [s for s in self._live(identity) if (s["id"] == session_row if session_row else s["token_hash"] != mine)]
        if session_row and not chosen:
            raise missing("phiên đăng nhập")
        self._close(identity.subject_id, [s["id"] for s in chosen], log=True)
        return {"closed": len(chosen)}

    def closed(self, identity: IdentityContext) -> None:
        """A sign-out: the session leaves the list (its token is refused by the revocation store as before)."""
        token = hashlib.sha256(identity.session_id.encode()).hexdigest()
        self._close(identity.subject_id, [s["id"] for s in self.store.query("SELECT id FROM acc_sessions WHERE token_hash = ? AND revoked_at IS NULL", (token,))])

    def _close(self, subject_id: str, ids: list[str], *, log: bool = False) -> None:
        if not ids:
            return
        with self.store.tx() as c:
            for one in ids:
                self.update(c, "acc_sessions", one, {"revoked_at": self.stamp()})
            self._bump(c)
            if log:
                self.store.audit(c, subject_id, "account.sessions_closed", subject_id, {"sessions": len(ids)})

    # ----------------------------------------------------------------------------------------------- for the admin page
    def describe(self, person: Mapping[str, Any]) -> Row:
        """What the administrator's page may offer for an account."""
        return {"editable": self.is_editable(person), "can_reset": self.has_web_password(person)}

    def one(self, identity: IdentityContext, subject_id: str) -> Row:
        self.require(identity, "account.manage")
        person = self.person(subject_id)
        held, profile = self.credentials(self.store, subject_id), self.store.one("SELECT * FROM acc_profiles WHERE id = ?", (subject_id,)) or {}
        return {**{key: person.get(key) for key in ("subject_id", "username", "display_name", "roles", "code", "class_code", "program_code", "cohort",
                                                    "department_code", "service_unit", "source")},
                "heads_department": bool(person.get("heads_department")), "birth_date": profile.get("birth_date"), **self.describe(person),
                "has_contact": any(profile.get(key) for key in WRITTEN_BY_THE_PERSON),
                "must_change": bool(held and held["must_change"]), "temp_expires_at": held["temp_expires_at"] if held and held["must_change"] else None,
                "second_step": self.has_second_step(subject_id), "password_changed_at": held["changed_at"] if held else None, "roles_allowed": ROLES,
                "departments": dict(self.department_names()), "service_units": UNITS}
