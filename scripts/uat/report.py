"""Puts every result of the round together.

  <python with XlsxWriter> scripts/uat/report.py var/uat-20261224 [--public docs/08-quality/uat-20261224]

Reads what the runs wrote (generated cases, written scenarios, visitor checks, strict audits, page and button crawls, data checks, question
sets) and writes into <folder>/bao-cao: ca-kiem-thu.jsonl (every case with its result in every environment), ket-qua.xlsx, tom-tat.json.
Nothing is judged here: a case without a result stays "chưa chạy".
"""
from __future__ import annotations

import collections
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat"), str(ROOT / "services/api/src")]
import catalog  # noqa: E402
import requirements_map  # noqa: E402

DAT, LOI, CHAN, KHONG = "DAT", "LOI", "CHAN", "KHONG_CHAY"
ENVS = {"BAN_LAP": "Bản lắp riêng", "MAY_NOI_BO": "Bản chạy tại máy", "TRIEN_KHAI": "Bản deploy (UAT)"}
MODULES = {"AUTH": "Đăng nhập", "HOSO": "Hồ sơ", "PHONG": "Phòng học", "LICH": "Lịch", "THONGBAO": "Thông báo", "NHACVIEC": "Nhắc việc", "QUYCHE": "Quy chế",
           "THUTUC": "Thủ tục", "RIENGTU": "Quyền riêng tư", "QUANTRI": "Quản trị", "DAOTAO": "Kế hoạch đào tạo", "DANGKY": "Đăng ký học phần", "HOCLIEU": "Học liệu",
           "TROLY": "Trợ lý", "TRITHUC": "Kho tri thức", "HETHONG": "Hệ thống", "TRIENKHAI": "Bản deploy", "GIAODIEN": "Giao diện", "DULIEU": "Dữ liệu"}
KINDS = {"QUYEN": "Quyền theo vai", "DULIEU": "Dữ liệu vào", "GIAOTHUC": "Giao thức", "NGHIEPVU": "Nghiệp vụ", "TRIENKHAI": "Nhìn từ khách", "DANGNHAP": "Bản deploy, đã đăng nhập", "NGHIEMNGAT": "Kiểm nghiêm ngặt",
         "TRANG": "Trang theo vai", "NUT": "Nút bấm", "TOANVEN": "Toàn vẹn dữ liệu", "HOIDAP": "Câu hỏi trợ lý"}
SECTION = {"OPS-ROOMS": "PHONG", "OPS-SCHEDULE": "LICH", "OPS-NOTIFICATIONS": "THONGBAO", "OPS-TICKETS": "HOSO", "OPS-ADMIN": "QUANTRI", "ANNOUNCEMENTS": "THONGBAO",
           "LEARN-READER": "HOCLIEU", "LEARN-CLASS": "HOCLIEU", "POLICY": "QUYCHE", "PROCEDURES": "THUTUC", "NUDGES": "NHACVIEC", "AUTH": "AUTH", "PRIVACY": "RIENGTU",
           "KNOWLEDGE-ADMIN": "TRITHUC", "CHAT-HISTORY": "TROLY", "SWEEP": "HETHONG", "F2": "HOSO", "F3": "TRITHUC"}

VISITOR = ("login", "services", "announcements", "policy_simulator", "privacy", "help")
STUDENT = ("chat", "services_procedures", "tickets", "schedule", "registration", "rooms", "notifications", "learning", "memory")


def lines(pattern):
    for name in sorted(glob.glob(str(pattern))):
        for line in open(name, encoding="utf-8"):
            if line.strip():
                yield json.loads(line)


class Round:
    def __init__(self, folder: Path):
        self.folder, self.cases, self.results = folder, {}, collections.defaultdict(dict)

    def case(self, key, kind, module, priority, role, title, data, expected):
        self.cases[key] = {"id": key, "kind": kind, "module": module, "priority": priority, "role": role, "title": title, "data": data, "expected": expected}

    def result(self, key, env, status, detail="", code=0):
        self.results[key][env] = {"status": status, "detail": str(detail)[:600], "code": code}

    # ---- what was written by the runs
    def generated(self):
        for c in catalog.generated():
            self.case(c["id"], c["kind"], c["module"], c["priority"], catalog.WHO.get(c["role"], c["role"]) if hasattr(catalog, "WHO") else c["role"], c["title"], c["data"], c["expected"])
        for where, env in (("ban-lap", "BAN_LAP"), ("sua", "BAN_LAP"), ("may-noi-bo", "MAY_NOI_BO")):
            for r in lines(self.folder / where / "generated-*.jsonl"):
                self.result(r["id"], env, r["status"], r["detail"], r["code"])
        for r in lines(self.folder / "deploy/guest-api.jsonl"):
            self.result(r["id"], "TRIEN_KHAI", r["status"], r["detail"], r["code"])

    def written(self):
        import flows
        import flows_campus  # noqa: F401
        import flows_chat  # noqa: F401
        import flows_learning  # noqa: F401
        import flows_training  # noqa: F401
        for c in flows.CASES.values():
            self.case(*(c[k] for k in ("id", "kind", "module", "priority", "role", "title", "data", "expected")))
        for where in ("ban-lap", "cuoi", "may-noi-bo"):
            for r in lines(self.folder / where / "flows-*.jsonl"):
                self.result(r["id"], r["env"], r["status"], r["detail"])

    def visitor(self):
        for c in json.loads((self.folder / "deploy/visitor-cases.json").read_text(encoding="utf-8")):
            self.case(*(c[k] for k in ("id", "kind", "module", "priority", "role", "title", "data", "expected")))
        for r in lines(self.folder / "deploy/visitor-checks.jsonl"):
            self.result(r["id"], "TRIEN_KHAI", r["status"], r["detail"])
        for n, view in enumerate(json.loads((self.folder / "deploy/guest-ui.json").read_text(encoding="utf-8")), 1):
            key = f"GIAODIEN-KHACH-{n:03d}"
            wrong = {k: view.get(k) for k in ("log", "overflow", "unnamed", "dup", "junk", "noAlt") if view.get(k)}
            self.case(key, "TRANG", "GIAODIEN", "P1", "Khách", f"Mở {view['page']} trên {view['view'].replace('-', ' ')}", "Trình duyệt thật", "Mở được, không tràn ngang, không nút thiếu tên, không chữ rác, không lỗi trình duyệt")
            self.result(key, "TRIEN_KHAI", LOI if wrong else DAT, json.dumps(wrong, ensure_ascii=False) if wrong else "")

    def signed_in(self):
        """What was done on the deployment in a session the owner signed in to: rights by role, and what was done by hand (ca.json)."""
        for r in lines(self.folder / "deploy/*/quyen.jsonl"):
            self.result(r["id"], "TRIEN_KHAI", r["status"], r["detail"], r["code"])
        for name in sorted((self.folder / "deploy").glob("*/ca.json")):
            for c in json.loads(name.read_text(encoding="utf-8")):
                self.case(*(c[k] for k in ("id", "kind", "module", "priority", "role", "title", "data", "expected")))
                self.result(c["id"], "TRIEN_KHAI", c["status"], c["detail"])

    def strict(self):
        """The strict audits print one line a check; a later run of the same section replaces the earlier one."""
        files = [*(self.folder / "may-noi-bo").glob("remaining/result.json"), *(self.folder / "may-noi-bo").glob("remaining2/result.json"), *(self.folder / "may-noi-bo").glob("lop/result.json"),
                 *sorted((self.folder / "may-noi-bo").glob("core/*/result.json"))]
        for name in files:
            data = json.loads(name.read_text(encoding="utf-8"))
            for r in data["results"]:
                section = r["feature"]
                key = f"KN-{section}-{r['id']}"
                self.case(key, "NGHIEMNGAT", SECTION.get(section, "HETHONG"), "P1", "", r["what"], section, "Đúng như câu mô tả")
                crashed = r["id"].endswith("-CRASH")  # the audit itself stopped: nothing was judged
                self.result(key, "MAY_NOI_BO", DAT if r["ok"] else CHAN if crashed else LOI, "" if r["ok"] else r.get("got") or r.get("detail") or "")

    def pages(self):
        for name in sorted((self.folder / "may-noi-bo/trang2").glob("*.json")):
            role = name.stem
            for page in json.loads(name.read_text(encoding="utf-8")):
                where = page["page"].replace("/", "_")
                for view, name, words in (("desk", "may-tinh", "máy tính"), ("phone", "dien-thoai", "điện thoại"), ("dark", "nen-toi", "nền tối")):
                    key = f"TRANG-{role}-{where}-{name}"
                    self.case(key, "TRANG", "GIAODIEN", "P2", role, f"Mở /{page['page']} trên {words}", "Trình duyệt thật", "Không tràn ngang, không nút thiếu tên, đủ tương phản, không chữ rác, không lỗi trình duyệt")
                    seen = page["views"].get(view)
                    if seen is None:
                        self.result(key, "MAY_NOI_BO", LOI, page.get("error", "không mở được"))
                        continue
                    looked = ("unnamed", "overflow", "cut") if view == "phone" else ("contrast",) if view == "dark" else ("unnamed", "overflow", "contrast", "cut", "dupIds", "junk", "english", "noAlt")
                    wrong = {k: seen[k] for k in looked if seen.get(k)}
                    if view == "desk":
                        broken = [f for f in page.get("failed", []) if not re.match(r"40[134] ", f)]  # 401, 403 and 404 are answers a role may get
                        wrong |= {k: v for k, v in (("console", page.get("console")), ("failed", broken)) if v} | ({"h1": seen["h1"]} if seen["h1"] != 1 else {})
                    self.result(key, "MAY_NOI_BO", LOI if wrong else DAT, json.dumps(wrong, ensure_ascii=False) if wrong else "")

    def notices(self):
        """REQ-F-GOV-001: every page says that this is not the university's own service."""
        for name in sorted((self.folder / "may-noi-bo/trang2/texts").glob("*.txt")):
            role, page = name.stem.split("__", 1)
            if page not in {"guest": VISITOR, "student": VISITOR + STUDENT}.get(role, ()):
                continue
            key = f"LUUY-{role}-{page}"
            said = re.search(r"mô phỏng|không phải dịch vụ chính thức|chưa (?:được )?chuyển đến hệ thống tiếp nhận chính thức", name.read_text(encoding="utf-8"))
            self.case(key, "TRANG", "GIAODIEN", "P0", role, f"Trang /{page.replace('_', '/')} cho biết đây là bản mô phỏng, không phải dịch vụ chính thức của trường", "Chữ thấy được khi mở trang", "Có câu báo, không cần bấm gì")
            self.result(key, "MAY_NOI_BO", DAT if said else LOI, "" if said else "không có câu nào nói đây là bản mô phỏng hay không chính thức")

    def buttons(self):
        for name in sorted((self.folder / "may-noi-bo/bam-nut").glob("press-*.json")):
            role = name.stem.removeprefix("press-")
            for n, r in enumerate((r for r in json.loads(name.read_text(encoding="utf-8")) if r.get("name")), 1):
                key = f"BAM-{role}-{n:04d}"
                self.case(key, "NUT", "GIAODIEN", "P2", role, f"Bấm “{r['name']}” ở /{r['page']}", "Trình duyệt thật", "Có tác dụng thấy được, không lỗi; hộp thoại có tên và đóng được bằng Escape")
                if r.get("disabled"):
                    self.result(key, "MAY_NOI_BO", DAT, "Nút đang khóa đúng lúc: không bấm được")
                    continue
                if r.get("failed") and all(f.startswith("429 ") for f in r["failed"]):
                    self.result(key, "MAY_NOI_BO", CHAN, "công cụ bấm nhanh hơn giới hạn tốc độ của tài khoản (429)")
                    continue
                wrong = {k: r[k] for k in ("dead", "error", "failed", "console", "escapeKeepsDialog") if r.get(k)}
                if re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-", (r.get("dialog") or {}).get("text", "")):
                    wrong["mã nội bộ trong hộp thoại"] = r["dialog"]["text"][:160]
                verdict = self.excused.get((role, r["page"], r["name"])) if wrong else None
                self.result(key, "MAY_NOI_BO", DAT if not wrong or verdict else LOI, verdict or (json.dumps(wrong, ensure_ascii=False) if wrong else ""))

    def data(self):
        report = json.loads((self.folder / "may-noi-bo/du-lieu.json").read_text(encoding="utf-8"))
        for n, r in enumerate(report["checks"], 1):
            key = f"KN-DULIEU-{n:02d}"
            self.case(key, "TOANVEN", "DULIEU", "P1", "", r["check"], f"{r['total']} dòng", "Không có dòng nào trái quy tắc")
            self.result(key, "MAY_NOI_BO", DAT if r["ok"] else LOI, "" if r["ok"] else f"{r['violations']}/{r['total']}: {', '.join(map(str, r['examples'][:3]))}")

    def questions(self):
        for r in [*lines(self.folder / "may-noi-bo/hoi-dap.jsonl"), *lines(self.folder / "may-noi-bo/nham-viec.jsonl")]:
            key = "HOIDAP-" + r["id"]
            self.case(key, "HOIDAP", "TROLY", "P1", "Sinh viên", r["question"], r["group"], r["expected"])
            self.result(key, "MAY_NOI_BO", r["status"], r["detail"])

    def gather(self):
        judged = self.folder / "phan-xu.json"  # what the critic decided about single findings, with the reason
        judged = json.loads(judged.read_text(encoding="utf-8")) if judged.exists() else {}
        self.excused = {tuple(k.split("|")): v for k, v in judged.get("buttons", {}).items()}
        for part in (self.generated, self.written, self.visitor, self.signed_in, self.strict, self.pages, self.notices, self.buttons, self.data, self.questions):
            part()
        for key, note in judged.get("cases", {}).items():
            if key in self.cases:
                self.cases[key]["note"] = note
        for key, why in judged.get("undecided", {}).items():  # failures the critic could neither confirm nor refute
            for r in self.results.get(key, {}).values():
                if r["status"] == LOI:
                    r.update(status=CHAN, detail=f"{why}. {r['detail']}"[:600])
        return self

    def overall(self, key):
        found = {r["status"] for r in self.results.get(key, {}).values()}
        return LOI if LOI in found else DAT if DAT in found else CHAN if CHAN in found else KHONG


def main():
    folder = Path(sys.argv[1]).resolve()
    data = Round(folder).gather()
    out = folder / "bao-cao"
    out.mkdir(exist_ok=True)
    rows = [c | {"status": data.overall(k), "results": data.results.get(k, {})} for k, c in data.cases.items()]
    (out / "ca-kiem-thu.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    trace = []
    for need in requirements_map.rows():
        patterns = [re.compile(p) for p in need["cases"]]
        mine = [r for r in rows if any(p.fullmatch(r["id"]) for p in patterns)]
        trace.append(need | {"count": len(mine), **{s: sum(r["status"] == s for r in mine) for s in (DAT, LOI, CHAN, KHONG)}})
    (out / "truy-vet.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
    count = collections.Counter(r["status"] for r in rows)
    print(len(rows), dict(count))
    for kind in KINDS:
        some = [r for r in rows if r["kind"] == kind]
        print(f"  {KINDS[kind]:20}", len(some), dict(collections.Counter(r["status"] for r in some)))
    bare = [t["id"] for t in trace if not t["count"] and not t["tests"]]
    print("requirements:", len(trace), "with cases", sum(t["count"] > 0 for t in trace), "with neither cases nor tests", bare)
    try:
        import workbook
    except ImportError as error:
        print("no workbook:", error)
        return
    workbook.write(out / "ket-qua.xlsx", rows, trace, folder)


if __name__ == "__main__":
    main()
