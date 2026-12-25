"""The workbook of a round: overview (formulas over the case sheet), cases, requirements, defects, what was not decided."""
from __future__ import annotations

import collections
import json
from datetime import date
from pathlib import Path

import xlsxwriter

WORDS = {"DAT": "Đạt", "LOI": "Lỗi", "CHAN": "Bị chặn", "KHONG_CHAY": "Chưa chạy"}
SHEET = "'Ca kiểm thử'"


def write(target: Path, rows: list[dict], trace: list[dict], folder: Path) -> None:
    import report
    book = xlsxwriter.Workbook(str(target), {"strings_to_formulas": False, "strings_to_urls": False})
    book.formats[0].set_font_name("Arial")
    book.formats[0].set_font_size(10)
    base = {"font_name": "Arial", "font_size": 10, "valign": "top"}
    text = book.add_format(base | {"text_wrap": True})
    plain = book.add_format(base)
    number = book.add_format(base | {"num_format": "#,##0;-#,##0;-", "align": "right"})
    share = book.add_format(base | {"num_format": "0.0%", "align": "right"})
    total = book.add_format(base | {"num_format": "#,##0", "bold": True, "top": 1, "align": "right"})
    total_name = book.add_format(base | {"bold": True, "top": 1})
    total_share = book.add_format(base | {"num_format": "0.0%", "bold": True, "top": 1, "align": "right"})
    head = book.add_format(base | {"bold": True, "bg_color": "#1F3A5F", "font_color": "#FFFFFF", "text_wrap": True, "valign": "vcenter"})
    title = book.add_format(base | {"bold": True, "font_size": 16})
    part = book.add_format(base | {"bold": True, "font_size": 12})
    good, bad, wait = (book.add_format({"bg_color": back, "font_color": ink}) for back, ink in (("#E3F4E8", "#14532D"), ("#FBE1E1", "#8B1A1A"), ("#FFF3D1", "#6B4E00")))

    front = book.add_worksheet("Tổng quan")
    cases = book.add_worksheet("Ca kiểm thử")
    needs = book.add_worksheet("Truy vết yêu cầu")
    faults = book.add_worksheet("Sổ lỗi")
    left = book.add_worksheet("Chưa quyết được")

    # ---- every case
    columns = [("Mã", 26), ("Loại", 17), ("Phân hệ", 17), ("Ưu tiên", 8), ("Vai trò", 18), ("Tình huống", 58), ("Dữ liệu hoặc kỹ thuật", 34), ("Kết quả mong đợi", 50), ("Kết quả", 11),
               ("Bản lắp riêng", 12), ("Bản tại máy", 12), ("Bản deploy", 12), ("Ghi nhận khi không đạt, hoặc ghi chú", 70)]
    for index, (name, width) in enumerate(columns):
        cases.set_column(index, index, width, plain)
        cases.write(0, index, name, head)
    order = {"LOI": 0, "CHAN": 1, "KHONG_CHAY": 2, "DAT": 3}
    rows = sorted(rows, key=lambda r: (order[r["status"]], r["module"], r["id"]))
    for line, r in enumerate(rows, 1):
        said = [f"{report.ENVS[env]}: {v['detail']}" for env, v in r["results"].items() if v["detail"] and v["status"] != "DAT"]
        if r["status"] == "DAT":
            said = [v["detail"] for v in r["results"].values() if v["status"] == "DAT" and v["detail"] and r["kind"] == "NUT"]
        cells = [r["id"], report.KINDS[r["kind"]], report.MODULES.get(r["module"], r["module"]), r["priority"], r["role"], r["title"], r["data"], r["expected"], WORDS[r["status"]],
                 *(WORDS[r["results"][env]["status"]] if env in r["results"] else "" for env in report.ENVS), "; ".join([r.get("note", "")] * bool(r.get("note")) + said)[:900]]
        for index, cell in enumerate(cells):
            cases.write_string(line, index, "".join(ch for ch in str(cell or "") if ch >= " " or ch in "\n\t"), plain)
    last = len(rows) + 1
    cases.freeze_panes(1, 1)
    cases.autofilter(0, 0, last - 1, len(columns) - 1)
    for word, style in (("Đạt", good), ("Lỗi", bad), ("Bị chặn", wait), ("Chưa chạy", wait)):
        cases.conditional_format(1, 8, last - 1, 11, {"type": "cell", "criteria": "==", "value": f'"{word}"', "format": style})

    # ---- overview
    front.hide_gridlines(2)
    front.set_column(0, 0, 30, plain)
    front.set_column(1, 6, 13, plain)
    front.set_column(7, 7, 60, plain)
    front.write(0, 0, "Kiểm thử nghiệm thu Campus 24/7", title)
    front.write(1, 0, f"Ngày {date.today():%d/%m/%Y}. Mỗi con số dưới đây là công thức đếm trên trang Ca kiểm thử.", plain)
    statuses = ["DAT", "LOI", "CHAN", "KHONG_CHAY"]

    def table(at, name, column, words):
        front.write(at, 0, name, part)
        for index, cell in enumerate(["", *(WORDS[s] for s in statuses), "Tổng", "Tỷ lệ đạt"]):
            front.write(at + 1, index, cell, head)
        line = at + 2
        for word in words:
            mine = [r for r in rows if word == {"B": report.KINDS[r["kind"]], "C": report.MODULES.get(r["module"], r["module"]), "D": r["priority"]}[column]]
            front.write(line, 0, word, plain)
            for index, status in enumerate(statuses, 1):
                front.write_formula(line, index, f'=COUNTIFS({SHEET}!${column}$2:${column}${last},$A{line + 1},{SHEET}!$I$2:$I${last},{"BCDE"[index - 1]}${at + 2})', number, sum(r["status"] == status for r in mine))
            front.write_formula(line, 5, f"=SUM(B{line + 1}:E{line + 1})", number, len(mine))
            front.write_formula(line, 6, f"=IF(F{line + 1}=0,0,B{line + 1}/F{line + 1})", share, sum(r["status"] == "DAT" for r in mine) / max(1, len(mine)))
            line += 1
        front.write(line, 0, "Tổng", total_name)
        for index in range(1, 6):
            letter = "ABCDEF"[index]
            value = len(rows) if index == 5 else sum(r["status"] == statuses[index - 1] for r in rows)
            front.write_formula(line, index, f"=SUM({letter}{at + 3}:{letter}{line})", total, value)
        front.write_formula(line, 6, f"=IF(F{line + 1}=0,0,B{line + 1}/F{line + 1})", total_share, sum(r["status"] == "DAT" for r in rows) / len(rows))
        return line + 2
    at = table(3, "Theo loại ca", "B", [w for k, w in report.KINDS.items() if any(r["kind"] == k for r in rows)])
    at = table(at, "Theo phân hệ", "C", [w for k, w in report.MODULES.items() if any(r["module"] == k for r in rows)])
    at = table(at, "Theo mức ưu tiên", "D", ["P0", "P1", "P2"])
    front.write(at, 0, "Nơi chạy", part)
    for index, (env, word) in enumerate(report.ENVS.items(), 1):
        letter = "JKL"[index - 1]
        front.write(at + index, 0, word, plain)
        front.write_formula(at + index, 1, f'=COUNTIF({SHEET}!${letter}$2:${letter}${last},"Đạt")', number, sum(r["results"].get(env, {}).get("status") == "DAT" for r in rows))
        front.write_formula(at + index, 2, f'=COUNTIF({SHEET}!${letter}$2:${letter}${last},"Lỗi")', number, sum(r["results"].get(env, {}).get("status") == "LOI" for r in rows))
        front.write(at + index, 3, "đạt, lỗi", plain)
    notes = folder / "ghi-chu.json"
    for line, note in enumerate(json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else [], 4):
        front.write(line, 7, note, text)

    # ---- requirements
    import yaml
    known = yaml.safe_load((report.ROOT / "docs/01-product/requirements.yaml").read_text(encoding="utf-8"))
    known = {x["id"]: x for x in (known if isinstance(known, list) else known["requirements"])}
    names = [("Yêu cầu", 20), ("Ưu tiên", 8), ("Tên", 46), ("Số ca", 9), ("Đạt", 9), ("Lỗi", 9), ("Bị chặn", 9), ("Bộ test tự động", 48), ("Còn mở, hoặc ghi chú", 60)]
    for index, (name, width) in enumerate(names):
        needs.set_column(index, index, width, plain)
        needs.write(0, index, name, head)
    for line, t in enumerate(trace, 1):
        x = known[t["id"]]
        for index, cell in enumerate([t["id"], x["metadata"]["priority"], x["title"]]):
            needs.write_string(line, index, cell, text)
        for index, cell in enumerate([t["count"], t["DAT"], t["LOI"], t["CHAN"] + t["KHONG_CHAY"]], 3):
            needs.write_number(line, index, cell, number)
        needs.write_string(line, 7, "\n".join(t["tests"]), text)
        needs.write_string(line, 8, t["note"], text)
    needs.freeze_panes(1, 1)
    needs.autofilter(0, 0, len(trace), len(names) - 1)

    # ---- defects
    log = folder / "so-loi.json"
    log = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    names = [("Mã", 9), ("Mức", 7), ("Phân hệ", 15), ("Lỗi", 44), ("Cách thấy lại", 48), ("Mong đợi", 36), ("Thực tế", 44), ("Nguyên nhân", 46), ("Phản biện", 46), ("Đề xuất", 40), ("Trạng thái", 18)]
    for index, (name, width) in enumerate(names):
        faults.set_column(index, index, width, plain)
        faults.write(0, index, name, head)
    for line, d in enumerate(log, 1):
        for index, name in enumerate(("id", "severity", "module", "title", "steps", "expected", "actual", "cause", "critique", "proposal", "status")):
            faults.write_string(line, index, d.get(name, ""), text)
    faults.freeze_panes(1, 1)

    # ---- not decided
    groups = collections.defaultdict(list)
    for r in rows:
        if r["status"] in ("CHAN", "KHONG_CHAY"):
            why = next((v["detail"] for v in reversed(list(r["results"].values())) if v["status"] == "CHAN" and v["detail"]), "chưa có kết quả")
            groups[(report.MODULES.get(r["module"], r["module"]), report.KINDS[r["kind"]], why[:200])].append(r["id"])
    for index, (name, width) in enumerate((("Phân hệ", 18), ("Loại", 18), ("Lý do", 70), ("Số ca", 9), ("Ví dụ", 60))):
        left.set_column(index, index, width, plain)
        left.write(0, index, name, head)
    for line, ((module, kind, why), ids) in enumerate(sorted(groups.items(), key=lambda pair: -len(pair[1])), 1):
        for index, cell in enumerate((module, kind, why)):
            left.write_string(line, index, cell, text)
        left.write_number(line, 3, len(ids), number)
        left.write_string(line, 4, ", ".join(ids[:3]), text)
    left.freeze_panes(1, 0)
    book.close()
    print("workbook:", target)
