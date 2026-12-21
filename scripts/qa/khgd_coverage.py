"""Run read_khgd_any over every curriculum PDF of the document catalog and report what is accepted or refused, and why.

Accepted means every printed total was reproduced (per-semester and programme); refused means the reader gave a precise
reason instead of a guess. Read-only: the PDFs and the catalog are not touched.

    PYTHONPATH=services/api/src python scripts/qa/khgd_coverage.py [--out report.json] [--root DIR]
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services" / "api" / "src")]
from campus247.domain.training.khgd import KhgdError  # noqa: E402
from campus247.infrastructure.training.khgd_table_pdf import read_khgd_any  # noqa: E402

CATALOG = Path("data/huce-discovery-20261020/catalog-20261021/master_control_catalog_v2.json")
DEFAULT_OUT = Path(r"C:\Users\Duong Vinh\AppData\Local\Temp\claude\s\482540889299\scratchpad\khgd\coverage.json")


def find_root(explicit: str | None) -> Path:
    """The checkout that holds the documents (a worktree has none; the main checkout is three levels up)."""
    candidates = [Path(explicit)] if explicit else [ROOT, *ROOT.parents[:3]]
    for c in candidates:
        if (c / CATALOG).is_file():
            return c
    raise SystemExit("Không tìm thấy master_control_catalog_v2.json; dùng --root.")


REASON_CLASSES = (
    ("Tệp PDF không có lớp chữ", "không có lớp chữ (bản quét/vector)"),
    ("Không tìm thấy hàng tiêu đề 'Học kỳ", "không có hàng tiêu đề học kỳ trong lớp chữ"),
    ("Tệp có", "nhiều sơ đồ trong một tệp"),
    ("Mã học phần in nhiều lần", "mã học phần in nhiều lần (lặp/tự chọn/in nhầm)"),
    ("Có mã học phần không đủ 6 chữ số", "mã học phần in sai (không đủ 6 chữ số)"),
    ("Tổng tín chỉ từng cột không khớp", "tổng một cột không khớp số in"),
    ("Từng cột khớp số in nhưng cộng lại", "các cột khớp nhưng tổng chương trình in khác"),
    ("Không tìm thấy dòng 'Tổng", "tài liệu không in tổng tín chỉ chương trình"),
    ("không có tên dưới mã", "ô học phần không ghép được tên"),
    ("Không tách được", "không tách được cột học kỳ"),
    ("Trang", "bảng có nhóm tự chọn/dòng bị ngắt"),
    ("Bảng không có dòng", "bảng không có dòng học phần"),
)


def reason_key(reason: str) -> str:
    """A short class of a refusal, so equal causes are counted together."""
    return next((label for prefix, label in REASON_CLASSES if reason.startswith(prefix) or reason.startswith("Học phần") and "tên" in prefix), reason[:80])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--root", default=None)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)  # pypdf warns once per font
    root = find_root(args.root)
    entries = [e for e in json.loads((root / CATALOG).read_text(encoding="utf-8"))["entries"]
               if e.get("category") == "curriculum" and e.get("file_type") == "application/pdf"]
    rows = []
    for e in entries:
        path = root / Path(PureWindowsPath(e["file_path"]).as_posix())
        row = {"id": e["id"], "major": e.get("major"), "cohort": e.get("cohort"), "sha256": e.get("sha256")}
        try:
            plan = read_khgd_any(path)
            row.update(status="accepted", courses=len(plan.items), counted_courses=sum(1 for i in plan.items if i.counts_toward_credits),
                       semesters=plan.semesters, total_credits=plan.total_credits, semester_totals=list(plan.semester_totals),
                       not_counted=[i.code for i in plan.items if not i.counts_toward_credits], excluded_note=plan.excluded_note)
        except KhgdError as exc:
            row.update(status="refused", reason=exc.reason)
        except Exception as exc:  # noqa: BLE001 - a crash is a result too, never a silent skip
            row.update(status="error", reason=f"{type(exc).__name__}: {exc}")
        rows.append(row)
    accepted = [r for r in rows if r["status"] == "accepted"]
    refused = [r for r in rows if r["status"] != "accepted"]
    print(f"{len(rows)} PDF kế hoạch giảng dạy: {len(accepted)} nhận, {len(refused)} từ chối có lý do")
    print(f"\n{'trạng thái':10} {'ngành':38} {'khóa':14} {'HP':>4} {'HK':>3} {'TC':>4}  lý do")
    for r in rows:
        tail = f"{r['courses']:>4} {r['semesters']:>3} {r['total_credits']:>4}" if r["status"] == "accepted" else f"{'':>4} {'':>3} {'':>4}  {reason_key(r['reason'])}"
        print(f"{r['status']:10} {(r['major'] or '')[:38]:38} {(r['cohort'] or '')[:14]:14} {tail}")
    counts = Counter(reason_key(r["reason"]) for r in refused)
    print("\nLý do từ chối:")
    for reason, n in counts.most_common():
        print(f"{n:>4}  {reason}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"total": len(rows), "accepted": len(accepted), "refused": len(refused),
                               "refusal_classes": counts.most_common(), "files": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nBáo cáo: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
