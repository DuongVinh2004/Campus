"""The test cases of the acceptance round that come from the description of the application (contracts/openapi/v1/runtime.json).

  python scripts/uat/catalog.py            # counts by module and kind
Three families: QUYEN (every operation asked by every role), DULIEU (every field of every form with a value it must refuse or must
accept) and GIAOTHUC (wrong method, broken JSON, wrong type, foreign origin, odd address). Scenarios written by hand are in flows.py.
A case is a dict; `do` says how the runner performs it, the rest is what a person reads.
"""
from __future__ import annotations

import collections
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat")]
import rights  # noqa: E402

from tests.journeys import bodies  # noqa: E402

bodies.SAMPLES += ("active",)  # the one pattern of a query parameter that the samples of the journeys do not fit
DOCUMENT = json.loads((ROOT / "contracts/openapi/v1/runtime.json").read_text(encoding="utf-8"))
SHARED = DOCUMENT["components"]["schemas"]
SIGN_IN = "/v1/knowledge/platform/session"
WRITES = ("post", "put", "patch", "delete")
MODULES = (  # code, name, path pattern
    ("AUTH", "Đăng nhập, phiên, tài khoản", r"/v1/(auth|users|logout|knowledge/platform/session).*"),
    ("HETHONG", "Sức khỏe hệ thống, cờ tính năng công khai", r"/(health.*|mcp|v1/(features|capabilities|operations/.*))"),
    ("QUANTRI", "Quản trị hệ thống", r"/v1/admin/.*"),
    ("THONGBAO", "Thông báo chính thức", r"/v1/announcements.*"),
    ("NHACVIEC", "Thông báo cá nhân, nhắc việc", r"/v1/(notifications|nudges).*"),
    ("TROLY", "Trợ lý học vụ", r"/v1/(conversations|assistant|answer-|input).*"),
    ("TRITHUC", "Kho tri thức", r"/v1/knowledge/.*"),
    ("QUYCHE", "Quy chế: luật, mô phỏng, tác động", r"/v1/policy-.*"),
    ("RIENGTU", "Dữ liệu cá nhân", r"/v1/privacy/.*"),
    ("THUTUC", "Thủ tục một cửa của sinh viên", r"/v1/(procedures|student-preparations).*"),
    ("HOSO", "Hồ sơ, hàng đợi cán bộ", r"/v1/(tickets|staff|handovers|document-requests).*"),
    ("PHONG", "Đặt phòng", r"/v1/rooms.*"),
    ("LICH", "Lịch học, lịch thi, lịch cá nhân", r"/v1/students/me/schedule.*"),
    ("DANGKY", "Đăng ký học phần", r"/v1/registration.*"),
    ("DAOTAO", "Phòng Đào tạo", r"/v1/training.*"),
    ("HOCLIEU", "Học liệu", r"/v1/learning.*"),
    ("TAIKHOAN", "Hồ sơ cá nhân, mật khẩu, phiên của tôi", r"/v1/account/.*"),
    ("LOPHOCPHAN", "Lớp học phần, điểm danh, xin nghỉ", r"/v1/classes.*"),
    ("DIEM", "Bảng điểm, phúc khảo, hồ sơ học tập, chương trình đào tạo", r"/v1/(grades|student-records|programme).*"),
    ("COVAN", "Cố vấn học tập, cảnh báo", r"/v1/advising.*"),
    ("BAITAP", "Bài tập và bài nộp", r"/v1/assignments.*"),
    ("DUTHI", "Danh sách thi, hoãn thi", r"/v1/exam-lists.*"),
    ("TONGQUAN", "Tổng quan tuần", r"/v1/overview.*"),
)
HOSTILE = {"SQL": "' OR 1=1; DROP TABLE ops_tickets; --", "HTML": "<script>alert(1)</script><img src=x onerror=alert(1)>", "NUL": "a\u0000b",
           "Unicode": "Đặng Thị Ánh 👩‍🎓 \u202e tre\u0302n"}


def module(path: str) -> str:
    return next(code for code, _, pattern in MODULES if re.fullmatch(pattern, path))


def operations():
    for path, methods in sorted(DOCUMENT["paths"].items()):
        for method in methods:
            if method in ("get", *WRITES):
                yield method, path, methods[method]


def allowed_identity(method: str, path: str) -> str | None:
    """The least powerful identity that may call it."""
    for identity in ("guest", "student", "lecturer", "officer", "contributor", "head", "training", "board", "kadmin", "sysadmin"):
        if rights.expected(method, path, identity) == "allow":
            return identity
    return None


def priority(method: str, path: str) -> str:
    area = module(path)
    if area in ("AUTH", "RIENGTU", "QUANTRI", "HOSO", "DANGKY"):
        return "P0" if method != "get" else "P1"
    return "P1" if method != "get" else "P2"


def role_cases():
    texts = {"allow": "Được vào: không bị trả 401 hay 403; mã 404, 409, 422 vì định danh giả là chấp nhận được; không có lỗi 5xx",
             "deny": "Bị từ chối: 403, hoặc 404, 410 khi hệ thống không cho biết bản ghi có tồn tại; không ghi gì",
             "signin": "Bị đòi đăng nhập: 401, không lộ dữ liệu", "closed": "Đường dẫn không được mở trên bản deploy: không bao giờ trả 2xx"}
    for method, path, _ in operations():
        for identity in rights.IDENTITIES if path not in rights.ACTIONS else ():  # there the right depends on the act: action_cases
            want = rights.expected(method, path, identity)
            says = "Sai tên hoặc mật khẩu: 401, cùng một câu trả lời cho mọi tên" if path == SIGN_IN else texts[want]
            yield {"kind": "QUYEN", "module": module(path), "priority": "P0" if want in ("deny", "signin") and method != "get" else priority(method, path),
                   "role": identity, "title": f"{rights.LABELS[identity]} gọi {method.upper()} {path}", "data": "Biểu mẫu đúng, định danh giả",
                   "expected": says, "do": {"type": "role", "method": method, "path": path, "identity": identity, "want": want}}


def action_cases():
    """Every act of an address that does several, asked by every role. An act without a line in rights.ACTIONS is an error."""
    for path in rights.ACTIONS:
        form = resolve(DOCUMENT["paths"][path]["post"]["requestBody"]["content"]["application/json"]["schema"])
        for action in form["properties"]["action"]["enum"]:
            for identity in rights.IDENTITIES:
                want = rights.expected("post", path, identity, action)
                yield {"kind": "QUYEN", "module": module(path), "priority": "P0" if want != "allow" else "P1", "role": identity,
                       "title": f"{rights.LABELS[identity]} làm {action} qua POST {path}", "data": f"Thao tác {action}, nội dung trống",
                       "expected": {"allow": "Được vào: không bị trả 401 hay 403", "deny": "403, không ghi gì", "signin": "401"}[want],
                       "do": {"type": "role", "method": "post", "path": path, "identity": identity, "want": want, "set": {"action": action, "payload": {}}}}


def resolve(schema: dict) -> dict:
    while "$ref" in schema:
        schema = SHARED[schema["$ref"].rsplit("/", 1)[1]]
    for either in ("anyOf", "oneOf", "allOf"):
        if either in schema:
            choice = [s for s in schema[either] if s.get("type") != "null"]
            if len(choice) == 1 or either == "allOf":
                return {**resolve(choice[0]), "nullable": any(s.get("type") == "null" for s in schema[either])}
            return {"free": True}
    return schema


def refused_values(field: dict):
    """(label, value) a field with this description must refuse."""
    kind = field.get("type")
    if field.get("free") or kind is None and not ({"enum", "const"} & set(field)):
        return
    if "enum" in field or "const" in field:
        yield "giá trị ngoài danh mục", "KHONG_CO_GIA_TRI_NAY"
    elif kind == "string":
        yield "sai kiểu (danh sách thay cho chữ)", ["x"]
        if field.get("minLength", 0) >= 1:
            yield "chuỗi rỗng", ""
        if field.get("minLength", 0) >= 2:
            yield f"ngắn hơn {field['minLength']} ký tự", "a" * (field["minLength"] - 1)
        if "maxLength" in field:
            yield f"dài hơn {field['maxLength']} ký tự", "a" * (field["maxLength"] + 1)
        if "pattern" in field:
            yield "sai mẫu ký tự", "!! ** !!"
        if field.get("format") in ("date", "date-time", "uuid", "time"):
            yield f"không phải {field['format']}", "2027-02-30Tkhong"
    elif kind in ("integer", "number"):
        yield "sai kiểu (chữ thay cho số)", "mười"
        if "minimum" in field:
            yield f"nhỏ hơn {field['minimum']}", field["minimum"] - 1
        if "exclusiveMinimum" in field:
            yield f"bằng {field['exclusiveMinimum']} (phải lớn hơn)", field["exclusiveMinimum"]
        if "maximum" in field:
            yield f"lớn hơn {field['maximum']}", field["maximum"] + 1
        if kind == "integer":
            yield "số lẻ", 1.5
    elif kind == "boolean":
        yield "sai kiểu (chữ thay cho đúng, sai)", "có lẽ"
    elif kind == "array":
        yield "sai kiểu (chữ thay cho danh sách)", "khong-phai-danh-sach"
        if field.get("minItems", 0) >= 1:
            yield "danh sách rỗng", []
        if "maxItems" in field and field["maxItems"] <= 2000:
            yield f"quá {field['maxItems']} phần tử", [bodies.example(field.get("items", {}), SHARED)] * (field["maxItems"] + 1)
    elif kind == "object":
        yield "sai kiểu (chữ thay cho đối tượng)", "khong-phai-doi-tuong"


def accepted_values(field: dict):
    """(label, value) at the edge of what the field allows."""
    if field.get("type") == "string" and not ({"pattern", "format", "enum"} & set(field)):
        if "maxLength" in field:
            yield f"đúng {field['maxLength']} ký tự", "a" * field["maxLength"]
        if field.get("minLength", 0) >= 1:
            yield f"đúng {field['minLength']} ký tự", "a" * field["minLength"]
    if field.get("type") in ("integer", "number"):
        for edge in ("minimum", "maximum"):
            if edge in field:
                yield f"đúng {field[edge]}", field[edge]


def field_cases():
    for method, path, operation in operations():
        identity = allowed_identity(method, path)
        if identity is None:
            continue
        content = operation.get("requestBody", {}).get("content", {})
        base = {"kind": "DULIEU", "module": module(path), "role": identity}
        where = f"{method.upper()} {path}"

        def case(what, expected, do, level="P2", base=base, where=where, method=method, path=path, identity=identity):
            return {**base, "priority": level, "title": f"{where}: {what}", "data": what, "expected": expected,
                    "do": {"type": "field", "method": method, "path": path, "identity": identity, **do}}
        refuse = "Từ chối bằng 4xx (thường là 422) có mã lỗi và mã yêu cầu; không ghi gì; không có 5xx"
        accept = "Không bị từ chối vì chính trường này; không có 5xx"
        body = resolve(content["application/json"]["schema"]) if "application/json" in content else {}
        for name, raw in (body.get("properties") or {}).items():
            field = resolve(raw)
            if name in body.get("required", []):
                yield case(f"thiếu trường bắt buộc '{name}'", refuse, {"drop": name, "want": "refuse"}, "P1")
            for label, value in refused_values(field):
                yield case(f"trường '{name}' {label}", refuse, {"set": {name: value}, "want": "refuse"})
            for label, value in accepted_values(field):
                yield case(f"trường '{name}' {label} (biên hợp lệ)", accept, {"set": {name: value}, "want": "accept", "field": name})
            if field.get("type") == "string" and not ({"pattern", "format", "enum", "const"} & set(field)) and field.get("maxLength", 999) >= 60:
                for label, value in HOSTILE.items():
                    yield case(f"trường '{name}' chứa chuỗi {label}", "Coi là chữ thường hoặc từ chối 4xx; không có 5xx", {"set": {name: value}, "want": "safe"},
                               "P1" if label in ("SQL", "HTML") else "P2")
        for parameter in operation.get("parameters", []):
            field, name = resolve(parameter["schema"]), parameter["name"]
            if parameter["in"] == "query":
                if parameter.get("required"):
                    yield case(f"thiếu tham số '{name}'", refuse, {"drop_query": name, "want": "refuse"}, "P1")
                for label, value in refused_values(field):
                    if not isinstance(value, (list, dict)) and not (field.get("type") == "string" and value == ""):
                        yield case(f"tham số '{name}' {label}", refuse, {"query": {name: value}, "want": "refuse"})
                if field.get("type") == "string" and "pattern" not in field and "enum" not in field:
                    yield case(f"tham số '{name}' chứa chuỗi SQL", "Coi là chữ hoặc từ chối 4xx; không trả thừa dữ liệu, không có 5xx",
                               {"query": {name: HOSTILE["SQL"]}, "want": "safe"}, "P1")
            elif parameter["in"] == "path":
                for label, value in (("định danh sai dạng", "khong-phai-ma"), ("định danh chứa SQL", "'%20OR%201=1--"), ("định danh dài 3000 ký tự", "a" * 3000)):
                    yield case(f"'{name}' {label}", "Trả 4xx, không có 5xx, không lộ bản ghi nào", {"path_value": {name: value}, "want": "refuse_soft"})


def protocol_cases():
    for method, path, operation in operations():
        identity = allowed_identity(method, path)
        if identity is None:
            continue
        where = f"{method.upper()} {path}"
        rows = []
        if method in WRITES:
            rows.append(("gửi từ trang lạ (Origin khác)", "403, không ghi gì", "foreign", "P0"))
            if "application/json" in operation.get("requestBody", {}).get("content", {}):
                rows += [("nội dung không phải JSON", "4xx có mã lỗi, không có 5xx", "broken", "P1"),
                         ("nội dung là một danh sách thay cho đối tượng", "4xx có mã lỗi, không có 5xx", "list", "P2"),
                         ("gửi kiểu text/plain", "Từ chối 4xx, không coi là JSON", "plain", "P1")]
        else:
            rows.append(("gọi hai lần liền nhau", "Hai lần cùng mã trả lời: đọc không làm đổi dữ liệu", "twice", "P2"))
        for what, expected, how, level in rows:
            yield {"kind": "GIAOTHUC", "module": module(path), "priority": level, "role": identity, "title": f"{where}: {what}", "data": what, "expected": expected,
                   "do": {"type": "protocol", "method": method, "path": path, "identity": identity, "how": how}}


def numbered(cases) -> list[dict]:
    counters, out = collections.Counter(), []
    for case in cases:
        head = f"{case['module']}-{case['kind']}"
        counters[head] += 1
        out.append({"id": f"{head}-{counters[head]:04d}", **copy.deepcopy(case)})
    return out


def generated() -> list[dict]:
    return numbered([*role_cases(), *field_cases(), *protocol_cases(), *action_cases()])


if __name__ == "__main__":
    cases = generated()
    table = collections.Counter((c["module"], c["kind"]) for c in cases)
    print(len(cases), dict(collections.Counter(c["kind"] for c in cases)))
    for code, name, _ in MODULES:
        print(code, name, {kind: table[(code, kind)] for kind in ("QUYEN", "DULIEU", "GIAOTHUC")})
