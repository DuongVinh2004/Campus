"""Password-authenticated local student access, explicitly separate from HUCE SSO."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import replace
from datetime import UTC, datetime

from campus247.domain.accounts import session_life
from campus247.domain.shared.values import is_valid_uuid7
from campus247.infrastructure.identity.local_owner import ISSUER as OWNER_ISSUER
from campus247.infrastructure.identity.token_codec import decode_segment
from campus247.ports.identity import IdentityContext, IdentityRole

ISSUER = "urn:campus247:issuer:local-student"


class LocalStudentIdentityAdapter:
    limit_attempts = True  # LocalCampusIdentityAdapter turns this off when the shared count by name and address is in use

    def __init__(self, path, tenant):
        self.path, self.tenant = path, tenant
        self._attempts = {}

    def directory(self):
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if (value.get("schema") != "local-student-v1" or value.get("tenant") != self.tenant
            or value.get("issuer") != ISSUER or value.get("role") != "STUDENT"
            or value.get("university_identity_verified") is not False
            or not is_valid_uuid7(value.get("subject_id", ""))
            or not value.get("student_code", "").startswith("LOCAL-STUDENT-")):
            raise ValueError("Local student scope mismatch")
        return value

    def authenticate(self, username, password):
        now = time.monotonic()
        self._attempts = {name: recent for name, attempts in self._attempts.items()
            if (recent := [at for at in attempts if now-at < 60])}
        attempts = self._attempts.setdefault(username, [])
        if self.limit_attempts and len(attempts) >= 5:
            raise ValueError("Login rate limited")
        attempts.append(now)
        value = self.directory()
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(value["salt"]), n=16384, r=8, p=1).hex()
        if not (hmac.compare_digest(username.encode(), value["username"].encode()) and hmac.compare_digest(actual, value["password_hash"])):
            raise ValueError("Invalid credentials")
        self._attempts.pop(username, None)
        now = int(datetime.now(UTC).timestamp())
        claims = {"sub":value["subject_id"], "iss":ISSUER, "tenant":self.tenant,
            "iat":now, "exp":now+3600, "jti":secrets.token_urlsafe(24)}
        encoded = base64.urlsafe_b64encode(json.dumps(claims,sort_keys=True).encode()).decode()
        signature = hmac.new(bytes.fromhex(value["signing_key"]),encoded.encode(),hashlib.sha256).digest()
        return encoded+"."+base64.urlsafe_b64encode(signature).decode()

    def resolve_token(self, token):
        value = self.directory()
        encoded, signature = token.split(".")
        expected = hmac.new(bytes.fromhex(value["signing_key"]),encoded.encode(),hashlib.sha256).digest()
        if not hmac.compare_digest(expected,decode_segment(signature)):
            raise ValueError("Invalid signature")
        claims = json.loads(decode_segment(encoded))
        now = int(datetime.now(UTC).timestamp())
        if (claims.get("iss") != ISSUER or claims.get("tenant") != self.tenant
            or claims.get("sub") != value["subject_id"] or not claims.get("jti")
            or type(claims.get("iat")) is not int or type(claims.get("exp")) is not int
            or claims["iat"] > now or claims["exp"] <= now or not 0 < claims["exp"]-claims["iat"] <= 3600):
            raise ValueError("Invalid local student session")
        return IdentityContext(claims["sub"],"local-student:"+claims["sub"],ISSUER,
            (IdentityRole.STUDENT,),"Sinh viên local — tài khoản kiểm thử",
            datetime.fromtimestamp(claims["iat"],UTC),datetime.fromtimestamp(claims["exp"],UTC),
            tenant_id=self.tenant,session_id=claims["jti"],is_synthetic=False,
            student_code=value["student_code"],faculty_code="FIT")


class LocalCampusIdentityAdapter:
    """An unverified issuer only selects a verifier; each verifier checks its own signature."""
    def __init__(self, owner, student, learning=None, staff=None, directory=None, throttle=None):
        self.owner, self.student = owner, student
        self.accounts = None
        self.throttle = throttle  # shared across API processes, by name and address
        self.is_usual = None  # (subject, address) -> whether the account signed in from there before (SignInLog.is_usual)
        if throttle is not None:  # one count is enough, and the adapters count by name alone
            for adapter in (owner, student, learning, staff, directory):
                if adapter is not None:
                    adapter.limit_attempts = False
        self.learning = learning
        self.staff = staff
        self.directory = directory if directory is not None and directory.path.is_file() else None
        if learning is None and self.directory is None:
            return  # nothing extra to guard; an unreadable student file must not block the owner
        reserved = {owner.directory()["username"]}
        if student.path.is_file():
            reserved.add(student.directory()["username"])
        if staff is not None and staff.path.is_file():
            reserved.add(staff.directory()["username"])
        if learning is not None:
            if reserved.intersection(a["username"] for a in learning.directory()["accounts"]):
                raise ValueError("Learning accounts must not replace existing accounts")
            reserved.update(a["username"] for a in learning.directory()["accounts"])
        if self.directory is not None and reserved.intersection(self.directory.usernames()):
            raise ValueError("Directory accounts must not replace existing accounts")

    def use_accounts(self, overlay):
        """Lay what the web changed (AccountOverlay) over the account files, and refuse the sessions it closed."""
        self.accounts = overlay
        for adapter in (self.owner, self.learning, self.staff, self.directory):  # never the local student: its file is its only source
            if adapter is not None:
                adapter.overlay = overlay

    def _known_name(self, typed):
        """The account name a person meant: a phone keyboard writes a capital first letter or a space after it. Only the
        spelling of the name is forgiven, and only when it can mean one account; the password never is."""
        if not isinstance(typed, str) or typed == self.owner.directory()["username"]:
            return typed  # the owner's own sign-in does not depend on any other file being readable
        names = {a["username"] for a in self.learning.directory()["accounts"]} if self.learning is not None else set()
        names.update(self.directory.usernames() if self.directory is not None else ())
        names.update(x.directory()["username"] for x in (self.owner, self.staff, self.student)
                     if x is not None and (x is self.owner or x.path.is_file()))
        names.update(one["username"] for one in self.owner.directory().get("contributors", ()))
        if typed in names:
            return typed
        meant = [n for n in names if n.casefold() == typed.strip().casefold()]
        return meant[0] if len(meant) == 1 else typed

    def subject_of(self, username) -> str:
        """The account a typed name belongs to, for the sign-in log; "" when nobody has that name."""
        if not isinstance(username, str) or len(username) > 100:
            return ""
        name = self._known_name(username)
        return next((p["subject_id"] for p in self.people() if p["username"] == name), "")

    def authenticate(self, username, password, address=""):
        token = self._counted(username, password, address)
        if self.accounts is not None:
            self.accounts.refuse_expired(json.loads(decode_segment(token.split(".")[0]))["sub"])
        return token

    def _counted(self, username, password, address):
        if isinstance(username, str) and len(username) <= 100:
            username = self._known_name(username)
        if self.throttle is None:
            return self._authenticate(username, password)
        if not isinstance(username, str) or len(username) > 100:
            raise ValueError("Invalid credentials")
        usual = self.is_usual is not None and self.is_usual(self.subject_of(username), address)
        self.throttle.record(username, address, usual)
        token = self._authenticate(username, password)
        self.throttle.clear(username, address)
        return token

    def _authenticate(self, username, password):
        if self.learning is not None and any(a["username"] == username for a in self.learning.directory()["accounts"]):
            return self.learning.authenticate(username, password)
        if username == self.owner.directory()["username"]:
            return self.owner.authenticate(username,password)
        if self.staff is not None and self.staff.path.is_file() and username == self.staff.directory()["username"]:
            return self.staff.authenticate(username,password)
        if self.student.path.is_file() and username == self.student.directory()["username"]:
            return self.student.authenticate(username,password)
        if self.directory is not None and username in self.directory.usernames():
            return self.directory.authenticate(username, password)
        return self.owner.authenticate(username,password)

    def people(self) -> list[dict]:
        """Every account that can sign in here, each once: who they are and their place in the school, never a hash or a
        key. The administrator page, the audience of an announcement, the lecturers and students of the training office
        and the "is anyone else able to approve this" rule all read this one list, so none of them misses a file."""
        from campus247.infrastructure.identity.local_directory import account_roles
        from campus247.infrastructure.repositories.campus_ops_seed import LOCAL_STUDENT_CLASS

        def person(account, name, roles, source, code="", **place):
            return {"subject_id": account["subject_id"], "username": account.get("username", ""), "display_name": name,
                    "roles": [str(getattr(r, "value", r)) for r in roles], "code": code, "source": source, **place}

        fields = ("student_code", "staff_code", "faculty_code", "class_code", "department_code", "heads_department", "program_code", "cohort", "service_unit", "unit")
        listed = [(a, "directory") for a in (self.directory.directory()["accounts"] if self.directory is not None else [])]
        listed += [(a, "learning") for a in (self.learning.directory()["accounts"] if self.learning is not None else [])]
        owner = self.owner.directory()
        rows = [person({**owner, "subject_id": owner["owner_id"]}, owner.get("display_name") or "Chủ dự án", ("KNOWLEDGE_ADMIN",), "owner")]
        # Contributors live in the owner's file (scripts/provision_knowledge_contributor.py) and sign in like everybody else.
        rows += [person({**one, "subject_id": one["id"]}, one.get("display_name") or "Người đóng góp tri thức", ("KNOWLEDGE_CONTRIBUTOR",), "owner")
                 for one in owner.get("contributors", [])]
        if self.student.path.is_file():  # it studies in the class its timetable comes from
            one = self.student.directory()
            faculty = next((a.get("faculty_code") for a, _ in listed if a.get("class_code") == LOCAL_STUDENT_CLASS), None)
            rows.append(person(one, one.get("display_name") or "Sinh viên local", ("STUDENT",), "local", one["student_code"],
                               student_code=one["student_code"], class_code=LOCAL_STUDENT_CLASS, faculty_code=faculty))
        if self.staff is not None and self.staff.path.is_file():
            one = self.staff.directory()
            rows.append(person(one, one.get("display_name") or "Cán bộ local", ("SUPPORT_OFFICER",), "local", one["staff_code"], staff_code=one["staff_code"]))
        rows += [person(a, a["display_name"], account_roles(a), "app" if a.get("origin") == "APP" else source, a.get("student_code") or a.get("staff_code") or "",
                        **{key: a[key] for key in fields if key in a}) for a, source in listed]
        seen: set[str] = set()
        return [r for r in rows if not (r["subject_id"] in seen or seen.add(r["subject_id"]))]

    def learning_directory(self):
        """Existing local students may be enrolled without changing their identity or data."""
        rows = self.learning.public_directory() if self.learning is not None else []
        if self.student.path.is_file():
            student = self.student.directory()
            if not any(row["subject_id"] == student["subject_id"] for row in rows):
                rows.append({"subject_id": student["subject_id"], "display_name": "Sinh viên local",
                    "roles": ["STUDENT"], "is_synthetic": False})
        if self.directory is not None:
            known = {row["subject_id"] for row in rows}
            # The semester's students and lecturers come from the one campus directory (demo_semester.py catalog).
            rows += [row for role in ("STUDENT", "LECTURER") for row in self.directory.public_directory(role)
                     if row["subject_id"] not in known]
        return rows

    def resolve_token(self, token):
        identity = self._resolve(token)
        claims = json.loads(decode_segment(token.split(".")[0]))
        if "began" in claims:  # a renewed session is as old as its sign-in, whatever ends older sessions
            if type(claims["began"]) is not int or not session_life.is_possible(claims["began"], claims["iat"], claims["exp"]):
                raise ValueError("Invalid session times")
            identity = replace(identity, auth_time=datetime.fromtimestamp(claims["began"], UTC))
        if self.accounts is not None:
            self.accounts.check(identity)
            if self.accounts.has_second_step(identity.subject_id):
                identity = replace(identity, mfa=True)  # setting it up closed every session that had not passed it
        return identity

    def renew(self, token):
        """The same session for another hour: same id, same beginning, signed again. None when its working day is over, or when
        another system decides how long it lasts (the university's sign-in)."""
        identity = self.resolve_token(token)
        claims = json.loads(decode_segment(token.split(".")[0]))
        key = self._signing_key(claims["iss"])
        now, began = int(datetime.now(UTC).timestamp()), int(identity.auth_time.timestamp())
        until = session_life.renewed_until(began, now)
        if key is None or until is None or until <= claims["exp"]:
            return None
        encoded = base64.urlsafe_b64encode(json.dumps({**claims, "iat": now, "exp": until, "began": began}, sort_keys=True).encode()).decode()
        signature = hmac.new(bytes.fromhex(key), encoded.encode(), hashlib.sha256).digest()
        return encoded + "." + base64.urlsafe_b64encode(signature).decode()

    def _signing_key(self, issuer):
        from campus247.infrastructure.identity import local_directory, local_learning, local_staff
        held = {local_learning.ISSUER: self.learning, OWNER_ISSUER: self.owner, local_staff.ISSUER: self.staff, ISSUER: self.student,
                local_directory.ISSUER: self.directory}.get(issuer)
        return None if held is None else held.directory()["signing_key"]

    def _resolve(self, token):
        if not isinstance(token,str) or len(token) > 4096:
            raise ValueError("Invalid local session")
        claims = json.loads(decode_segment(token.split(".")[0]))
        if self.learning is not None:
            from campus247.infrastructure.identity.local_learning import ISSUER as LEARNING_ISSUER
            if claims.get("iss") == LEARNING_ISSUER:
                return self.learning.resolve_token(token)
        if claims.get("iss") == OWNER_ISSUER:
            return self.owner.resolve_token(token)
        if self.staff is not None and self.staff.path.is_file():
            from campus247.infrastructure.identity.local_staff import ISSUER as STAFF_ISSUER
            if claims.get("iss") == STAFF_ISSUER:
                return self.staff.resolve_token(token)
        if claims.get("iss") == ISSUER and self.student.path.is_file():
            return self.student.resolve_token(token)
        if self.directory is not None:
            from campus247.infrastructure.identity.local_directory import ISSUER as DIRECTORY_ISSUER
            if claims.get("iss") == DIRECTORY_ISSUER:
                return self.directory.resolve_token(token)
        oidc = getattr(self, "oidc", None)  # set by the runtime when sign-in with the university account is configured
        if oidc is not None:
            from campus247.infrastructure.identity.oidc_session import ISSUER as OIDC_ISSUER
            if claims.get("iss") == OIDC_ISSUER:
                return oidc.resolve_token(token)
        raise ValueError("Unrecognized local issuer")
