"""Read a HUCE teaching-plan PDF (KHGD) with pypdf: course boxes clustered into semester columns by x (plan §8.2).

Each text fragment comes with its position. A course box starts with a "mã – tín chỉ" fragment (6 characters, the last
two may be "xx" for a group such as defence education, a hyphen or en dash, the credits); the lines right under it, in
the same column, are its name. The columns are the N clusters of box x positions, N = the semesters named in the
"Học kỳ 1 … Học kỳ N" header. The semester totals are the row of numbers under the columns and the programme total the
"Tổng: …TC" line, whose bracket says which courses it leaves out (physical and defence education: certificate courses,
QĐ 1486 Điều 3.2b). The reader refuses, with the reason, whenever a column or a total does not add up: the training
office then checks the document by hand instead of importing a wrong plan.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from pypdf import PdfReader

from campus247.domain.training.khgd import KhgdError, KhgdItem, KhgdPlan

CODE = re.compile(r"^([0-9]{4}[0-9xX]{2})\s*[-–]\s*(\d{1,2})$")
HEADER = re.compile(r"Học\s*kỳ\s*(\d+)")
TOTAL = re.compile(r"Tổng\s*:?\s*(\d+)\s*TC")
NOT_COUNTED = ("giáo dục thể chất", "giáo dục quốc phòng")
FIRST_LINE_GAP, LINE_GAP = 15.0, 13.0  # points: a name starts right under its code and its lines are close together


@dataclass(frozen=True)
class _Frag:
    raw: str
    x: float
    y: float

    @property
    def text(self) -> str:
        return self.raw.strip()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def _fragments(page) -> list[_Frag]:
    out: list[_Frag] = []

    def visit(text, cm, tm, _font, _size):
        if text and text.strip():
            out.append(_Frag(text, round(tm[4] * cm[0] + cm[4], 1), round(tm[5] * cm[3] + cm[5], 1)))
    page.extract_text(visitor_text=visit)
    return out


def _columns(xs: list[float], n: int) -> list[float]:
    """Centers of n clusters of x positions, split at the n-1 widest gaps."""
    xs = sorted(xs)
    if len(xs) < n:
        raise KhgdError(f"Chỉ tìm thấy {len(xs)} ô học phần cho {n} cột học kỳ.")
    gaps = sorted(range(1, len(xs)), key=lambda i: xs[i] - xs[i - 1], reverse=True)[:n - 1]
    cuts = sorted(gaps)
    groups = [xs[a:b] for a, b in zip([0, *cuts], [*cuts, len(xs)], strict=True)]
    widths = [g[-1] - g[0] for g in groups]
    narrowest_gap = min((xs[i] - xs[i - 1] for i in cuts), default=float("inf"))
    if widths and narrowest_gap <= 2 * max(widths):
        raise KhgdError(f"Không tách được {n} cột học kỳ: các ô học phần không xếp thành cột rõ ràng.")
    return [sum(g) / len(g) for g in groups]


def _nearest(x: float, centers: list[float]) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


def _line_text(frags: list[_Frag]) -> str:
    return _norm("".join(f.raw for f in sorted(frags, key=lambda f: f.x)))


def parse_khgd(path: Path | str) -> KhgdPlan:
    data = Path(path).read_bytes()
    reader = PdfReader(Path(path))
    items: list[KhgdItem] = []
    totals: dict[int, int] = {}
    printed_total, excluded, title, semesters = None, "", "", 0
    for page_no, page in enumerate(reader.pages, start=1):
        frags = _fragments(page)
        header = [f for f in frags if HEADER.search(f.text)]
        for f in frags:
            if (m := TOTAL.search(f.text)) is not None:
                printed_total = int(m.group(1))
            if f.text.startswith("(Không tính"):
                excluded = _norm(f.text.strip("()"))
            if "KẾ HOẠCH GIẢNG DẠY" in f.text or f.text.startswith("NGÀNH"):
                title = _norm(f"{title} {f.text}")
        if not header:
            continue
        numbers = sorted({int(n) for f in header for n in HEADER.findall(f.text)})
        if numbers != list(range(1, len(numbers) + 1)):
            raise KhgdError(f"Trang {page_no}: hàng tiêu đề học kỳ không liên tục ({numbers}).")
        semesters = max(semesters, len(numbers))
        top = min(f.y for f in header)
        codes = [(f, CODE.match(f.text)) for f in frags if f.y < top]
        codes = [(f, m) for f, m in codes if m]
        if not codes:
            raise KhgdError(f"Trang {page_no}: không tìm thấy ô học phần dạng 'mã – tín chỉ' dưới hàng tiêu đề.")
        centers = _columns([f.x for f, _ in codes], len(numbers))
        lowest = min(f.y for f, _ in codes)
        number_rows: dict[float, list[_Frag]] = defaultdict(list)
        for f in frags:
            if f.y < lowest and f.text.isdigit():
                number_rows[f.y].append(f)
        if not number_rows:
            raise KhgdError(f"Trang {page_no}: không tìm thấy hàng tổng tín chỉ dưới các cột.")
        row = number_rows[max(number_rows, key=lambda y: len(number_rows[y]))]
        by_column: dict[int, list[_Frag]] = defaultdict(list)
        for f in row:
            by_column[_nearest(f.x, centers)].append(f)
        if len(by_column) != len(numbers):
            raise KhgdError(f"Trang {page_no}: hàng tổng có {len(by_column)} số cho {len(numbers)} cột học kỳ.")
        for col, parts in by_column.items():
            totals[col + 1] = int("".join(p.text for p in sorted(parts, key=lambda p: p.x)))
        code_frags = {id(f) for f, _ in codes}
        text_by_column: dict[int, list[_Frag]] = defaultdict(list)
        for f in frags:
            if id(f) not in code_frags and lowest - 60 < f.y < top and not f.text.isdigit():
                text_by_column[_nearest(f.x, centers)].append(f)
        for f, m in codes:
            col = _nearest(f.x, centers)
            below = sorted({g.y for g in text_by_column[col] if g.y < f.y}, reverse=True)
            next_code = max((g.y for g, _ in codes if _nearest(g.x, centers) == col and g.y < f.y), default=-1.0)
            lines, last = [], f.y
            for y in below:
                if y <= next_code or last - y > (FIRST_LINE_GAP if last == f.y else LINE_GAP):
                    break
                lines.append(_line_text([g for g in text_by_column[col] if g.y == y]))
                last = y
            name = _norm(" ".join(lines))
            if not name:
                raise KhgdError(f"Trang {page_no}: học phần {m.group(1)} không có tên dưới mã.")
            counted = not any(word in name.lower() for word in NOT_COUNTED)
            items.append(KhgdItem(col + 1, m.group(1), int(m.group(2)), name, page_no, counted))
    if not semesters:
        raise KhgdError("Không tìm thấy hàng tiêu đề 'Học kỳ 1 … Học kỳ N': tài liệu không phải sơ đồ kế hoạch giảng dạy theo cột.")
    if printed_total is None:
        raise KhgdError("Không tìm thấy dòng 'Tổng: …TC' để đối chiếu tổng tín chỉ.")
    plan = KhgdPlan(title, semesters, tuple(sorted(items, key=lambda i: (i.semester, i.code))),
                    tuple(totals.get(s, 0) for s in range(1, semesters + 1)), printed_total, excluded,
                    hashlib.sha256(data).hexdigest())
    wrong = [f"học kỳ {s}: đọc được {plan.semester_credits(s)}, in {plan.semester_totals[s - 1]}"
             for s in range(1, semesters + 1) if plan.semester_credits(s) != plan.semester_totals[s - 1]]
    if wrong:
        raise KhgdError("Tổng tín chỉ từng cột không khớp (" + "; ".join(wrong) + "). Kiểm tra tay trước khi nhập.")
    if sum(plan.semester_totals) != printed_total or plan.counted_credits != printed_total:
        raise KhgdError(f"Tổng tín chỉ đọc được {plan.counted_credits}, tổng các cột {sum(plan.semester_totals)}, "
                        f"tổng in trên tài liệu {printed_total}: không khớp.")
    codes = [i.code for i in plan.items]
    if len(set(codes)) != len(codes):
        raise KhgdError("Một mã học phần xuất hiện hai lần trong sơ đồ.")
    return plan


CATALOG = Path("data/huce-discovery-20261020/catalog-20261021/master_control_catalog_v2.json")


class CatalogKhgdReader:
    """``reader(catalog_id)`` -> (plan, metadata) for a curriculum PDF of the document catalog. Files are read only; the
    stored sha256 is checked before parsing, so a changed or swapped file is refused."""

    def __init__(self, roots: Sequence[Path | str]):
        self.roots = [Path(r) for r in roots]

    def _first(self, relative: Path) -> Path | None:
        return next((root / relative for root in self.roots if (root / relative).is_file()), None)

    def entries(self) -> list[dict]:
        path = self._first(CATALOG)
        if path is None:
            raise KhgdError("Không tìm thấy danh mục tài liệu (master_control_catalog_v2.json).")
        data = json.loads(path.read_text(encoding="utf-8"))
        return [e for e in data.get("entries", []) if e.get("category") == "curriculum" and e.get("file_type") == "application/pdf"]

    def documents(self) -> list[dict]:
        """What the office can import, by the names people know: {id, major, cohort}."""
        try:
            entries = self.entries()
        except KhgdError:
            return []
        return [{"id": e["id"], "major": e.get("major") or "", "cohort": e.get("cohort") or ""} for e in entries if e.get("id")]

    def __call__(self, catalog_id: str) -> tuple[KhgdPlan, dict]:
        entry = next((e for e in self.entries() if e.get("id") == catalog_id), None)
        if entry is None:
            raise KhgdError(f"Danh mục không có kế hoạch giảng dạy dạng PDF mã {catalog_id}.")
        relative = Path(PureWindowsPath(entry["file_path"]).as_posix())
        if relative.is_absolute() or ".." in relative.parts:
            raise KhgdError("Đường dẫn tệp trong danh mục không hợp lệ.")
        path = self._first(relative)
        if path is None:
            raise KhgdError("Tệp PDF của tài liệu này chưa có trên máy.")
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry.get("sha256"):
            raise KhgdError("Tệp PDF không khớp mã băm trong danh mục; không đọc.")
        # Every layout the repository reads (this diagram, the split diagram, the table); imported here because
        # khgd_table_pdf builds on this module.
        from campus247.infrastructure.training.khgd_table_pdf import read_khgd_any
        plan = read_khgd_any(path)
        return plan, {"catalog_id": catalog_id, "major": entry.get("major"), "cohort": entry.get("cohort"),
                      "official_url": entry.get("official_url"), "sha256": entry.get("sha256")}
