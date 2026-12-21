"""Write docs/00-governance/UAM_MATRIX.md from the UAM table in services/api/src/campus247/domain/access_matrix.py.

    python scripts/uam_matrix.py          # rewrite the document
    python scripts/uam_matrix.py --check  # exit 1 when the document is out of date

The table in code is the reference; this document is its readable copy (tests/unit/test_access_matrix.py checks it).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/api/src"))

from campus247.domain import access_matrix as uam  # noqa: E402

OUT = ROOT / "docs/00-governance/UAM_MATRIX.md"
MARK = {uam.ALL: "✔", uam.OWN: "Của mình", uam.MEMBER: "Lớp mình", uam.REQUEST: "Yêu cầu", uam.OTHERS: "Người khác"}


def render() -> str:
    head = ["# Ma trận phân quyền (UAM) — Campus 24/7", "",
            "Bản đọc của bảng quyền trong `services/api/src/campus247/domain/access_matrix.py`. Bảng trong code là nguồn",
            "chuẩn; tệp này được sinh bằng `python scripts/uam_matrix.py`, đừng sửa tay. `tests/unit/test_access_matrix.py`",
            "kiểm các tập vai trong code khớp bảng.", "",
            "## Vai", ""]
    head += [f"- **{uam.ROLE_LABELS[r]}** (`{r}`)" for r in uam.ROLES]
    head += ["", f"{uam.ROLE_LABELS[uam.DEPARTMENT_HEAD]} không đứng riêng: danh bạ gán vai này cho giảng viên phụ trách một "
             f"bộ môn, cùng vai {uam.ROLE_LABELS[uam.LECTURER]}; cột của vai chỉ ghi phần thêm cho trưởng bộ môn."]
    head += ["", "## Phạm vi", ""]
    head += [f"- **{MARK[s]}** — {uam.SCOPE_LABELS[s]}" for s in (uam.ALL, uam.OWN, uam.MEMBER, uam.REQUEST, uam.OTHERS)]
    head += ["- **—** — không có quyền", "",
             "Phòng tự học, phòng họp nhóm: " + ", ".join(sorted(uam.SELF_SERVICE_ROOM_KINDS)) + " (xác nhận ngay). "
             "Giảng đường, phòng thí nghiệm, xưởng, hội trường: " + ", ".join(sorted(uam.TEACHING_ROOM_KINDS))
             + " (gửi yêu cầu, cán bộ duyệt).", ""]
    body = []
    area = None
    columns = " | ".join(uam.ROLE_LABELS[r] for r in uam.ROLES)
    notes = []
    for p in uam.MATRIX:
        if p.area != area:
            area = p.area
            body += ["", f"## {area}", "", f"| Quyền | Mã | {columns} |", "|---|---|" + "---|" * len(uam.ROLES)]
        held = dict(p.grants)
        cells = " | ".join(MARK.get(held.get(r, ""), "—") for r in uam.ROLES)
        mark = ""
        if p.note:
            notes.append((p.key, p.note))
            mark = f" [{len(notes)}]"
        body.append(f"| {p.title}{mark} | `{p.key}` | {cells} |")
    tail = ["", "## Ghi chú", ""] + [f"{n}. `{key}`: {text}" for n, (key, text) in enumerate(notes, 1)]
    return "\n".join(head + body + tail) + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("UAM_MATRIX.md is out of date: run python scripts/uam_matrix.py")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
