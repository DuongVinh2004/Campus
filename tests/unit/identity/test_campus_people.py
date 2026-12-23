"""One list of every account that can sign in: the administrator page, announcements and the training office all read it."""
import json
import secrets
from types import SimpleNamespace

from campus247.infrastructure.identity.local_student import LocalCampusIdentityAdapter


class _File:
    """An identity file: the campus adapter asks only whether it is there and what it says."""

    def __init__(self, value, path=None):
        self.value, self.path = value, path or SimpleNamespace(is_file=lambda: True)

    def directory(self):
        return self.value


def _secret(**row):
    return {**row, "salt": "00", "password_hash": secrets.token_hex(8), "signing_key": secrets.token_hex(8)}


def _adapter(**files):
    adapter = LocalCampusIdentityAdapter.__new__(LocalCampusIdentityAdapter)
    adapter.owner = _File(_secret(owner_id="o", username="owner"))
    adapter.student = _File(_secret(subject_id="s", username="student", student_code="LOCAL-STUDENT-001"))
    adapter.staff = files.get("staff")
    adapter.learning = files.get("learning")
    adapter.directory = files.get("directory")
    return adapter


def test_every_file_is_read_and_each_account_appears_once_without_its_secrets():
    adapter = _adapter(
        staff=_File(_secret(subject_id="t", username="staff", staff_code="LOCAL-STAFF-001")),
        learning=_File({"accounts": [_secret(subject_id="l", username="gv.demo01", role="LECTURER", display_name="Giảng viên A", department_code="BM-CNPM", heads_department=True),
                                     _secret(subject_id="a", username="admin", role="SYSTEM_ADMIN", display_name="Quản trị"),
                                     _secret(subject_id="s", username="student", role="STUDENT", display_name="Bản sao")]}),
        directory=_File({"accounts": [_secret(subject_id="d", username="sv.demo01", role="STUDENT", display_name="Sinh viên B", student_code="SIM-1", faculty_code="CNTT", class_code="66IT1")]}))
    people = {p["subject_id"]: p for p in adapter.people()}
    assert len(adapter.people()) == len(people) == 6
    assert people["l"]["roles"] == ["LECTURER", "DEPARTMENT_HEAD"] and people["l"]["department_code"] == "BM-CNPM"
    assert people["a"]["roles"] == ["SYSTEM_ADMIN"] and people["o"]["roles"] == ["KNOWLEDGE_ADMIN"]
    assert people["d"]["code"] == "SIM-1" and people["d"]["source"] == "directory"
    # The single student account studies in the class its timetable comes from, so a notice to that class reaches it.
    assert people["s"]["class_code"] == "66IT1" and people["s"]["faculty_code"] == "CNTT" and people["s"]["source"] == "local"
    assert not any(word in json.dumps(adapter.people()) for word in ("salt", "password_hash", "signing_key"))


def test_the_optional_files_may_be_absent():
    adapter = _adapter()
    assert [p["subject_id"] for p in adapter.people()] == ["o", "s"]
