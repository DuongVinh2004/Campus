"""One's own page: who the school says one is, and the contact details one keeps up to date oneself."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.accounts.service import FILE_MANAGED, Accounts
from campus247.application.two_step import Row, conflict, invalid, only
from campus247.domain.accounts.passwords import RULES
from campus247.domain.accounts.people import RELATIONS, email_of, phone_of
from campus247.domain.shared.plain_text import has_hidden
from campus247.ports.identity import IdentityContext

CONTACT = {"personal_email": ("Email cá nhân", 254), "phone": ("Số điện thoại", 30), "address": ("Địa chỉ", 200)}
EMERGENCY = {"emergency_name": ("Tên người liên hệ khẩn cấp", 100), "emergency_phone": ("Điện thoại người liên hệ khẩn cấp", 30),
             "emergency_relation": ("Quan hệ", 30)}
READ_AS: dict[str, Callable[[str], str]] = {"personal_email": email_of, "phone": phone_of, "emergency_phone": phone_of}
PLACE = {"class_code": "Lớp", "program_code": "Ngành", "cohort": "Khóa", "department_code": "Bộ môn", "faculty_code": "Khoa"}


class Profiles:
    def __init__(self, accounts: Accounts):
        self.accounts, self.store = accounts, accounts.store

    def contact(self, subject_id: str) -> Row:
        """What the person wrote, empty where nothing was; for their own page and for the staff allowed to see it."""
        row = self.store.one("SELECT * FROM acc_profiles WHERE id = ?", (subject_id,)) or {}
        return {key: row.get(key) or "" for key in (*CONTACT, *EMERGENCY)}

    def mine(self, identity: IdentityContext) -> Row:
        self.accounts.require(identity, "account.profile")
        # An account that signs in with the university has no row in the lists: its token says who it is.
        person: Mapping[str, Any] = next((p for p in self.accounts.people() if p["subject_id"] == identity.subject_id), {})
        row = self.store.one("SELECT birth_date, revision, updated_at, source FROM acc_profiles WHERE id = ?", (identity.subject_id,)) or {}
        held = self.accounts.credentials(self.store, identity.subject_id)
        student = identity.has_role("STUDENT")
        changeable = bool(person) and self.accounts.allows(identity, "account.password") and self.accounts.has_web_password(person)
        contact = self.contact(identity.subject_id)
        names = {"department_code": self.accounts.department_names() if person.get("department_code") else {}, "faculty_code": self.accounts.faculty_names(),
                 "program_code": self.accounts.programme_names() if person.get("program_code") else {}}
        return {
            "display_name": person.get("display_name") or identity.display_name, "roles": [r.value for r in identity.roles],
            "code": person.get("student_code") or person.get("staff_code") or identity.student_code or person.get("code") or "",
            "code_label": "Mã sinh viên" if student else "Mã cán bộ", "birth_date": row.get("birth_date"),
            "place": [{"key": key, "label": label, "value": names.get(key, {}).get(person[key], person[key])}
                      for key, label in PLACE.items() if person.get(key)],
            "sample": row.get("source", "APP") != "APP",  # written by the script of the simulated data
            "heads_department": bool(person.get("heads_department")),
            "contact": {key: contact[key] for key in CONTACT}, "emergency": {key: contact[key] for key in EMERGENCY} if student else None,
            "relations": RELATIONS, "revision": row.get("revision") or 0, "updated_at": row.get("updated_at"), "verified": False,
            "username": person.get("username") or "",
            "password": {"changeable": changeable, "why": "" if changeable else FILE_MANAGED if person else
                         "Bạn đăng nhập bằng tài khoản của trường. Đổi mật khẩu tại hệ thống của trường.",
                         "rules": RULES, "changed_at": held["changed_at"] if held else None, "must_change": bool(held and held["must_change"])}}

    def update(self, identity: IdentityContext, changes: Mapping[str, Any], revision: int) -> Row:
        """Save one's own contact details. Any other field (a name, a code, a role) is refused, not ignored."""
        self.accounts.require(identity, "account.profile")
        fields = {**CONTACT, **(EMERGENCY if identity.has_role("STUDENT") else {})}
        only(changes, fields)
        values: dict[str, str] = {}
        for key, given in changes.items():
            label, longest = fields[key]
            text = " ".join(given.split()) if isinstance(given, str) else None
            if text is None or len(text) > longest or has_hidden(text):
                raise invalid(f"{label} không hợp lệ (tối đa {longest} ký tự, không có ký tự ẩn).")
            if key == "emergency_relation" and text and text not in RELATIONS:
                raise invalid(f"{label} phải là một trong: {', '.join(RELATIONS)}.")
            try:
                values[key] = READ_AS[key](text) if text and key in READ_AS else text
            except ValueError as exc:
                raise invalid(f"{label}: {exc}") from None
        now = {**self.contact(identity.subject_id), **values}
        if (now["emergency_name"] or now["emergency_phone"] or now["emergency_relation"]) and not (now["emergency_name"] and now["emergency_phone"]):
            raise invalid("Liên hệ khẩn cấp cần có cả tên và số điện thoại.")
        stamp = self.accounts.stamp()
        with self.store.tx() as c:
            c.execute("INSERT INTO acc_profiles(id, created_at, updated_at, source, revision) VALUES(?,?,?,'APP',0) ON CONFLICT(id) DO NOTHING",
                      (identity.subject_id, stamp, stamp))
            before = dict(c.execute("SELECT * FROM acc_profiles WHERE id = ?", (identity.subject_id,)).fetchone())
            same = before["revision"] == revision + 1 and all(before[key] == value for key, value in values.items())  # this very save: its first answer was lost
            if before["revision"] != revision and not same:
                raise conflict("STALE_PROFILE", "Thông tin vừa được sửa ở nơi khác. Tải lại trang rồi sửa tiếp.")
            changed = [key for key, value in values.items() if before[key] != value]
            if changed:
                self.accounts.update(c, "acc_profiles", identity.subject_id, {key: values[key] for key in changed})
                self.store.audit(c, identity.subject_id, "account.profile", identity.subject_id, {"fields": changed})
        return self.mine(identity)
