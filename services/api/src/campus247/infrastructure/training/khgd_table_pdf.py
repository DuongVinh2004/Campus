"""Read the KHGD layouts the first reader (khgd_pdf.py) does not understand: the row TABLE and the diagram whose text is
split into fragments (plan §8.2).

Most HUCE teaching-plan PDFs are the same column diagram as KHMT K71, but their text layer is cut into pieces at every
accented letter and several course boxes share one fragment ("21 20 22 …", "608829 – 2   428801 - 3"). The tokens are
therefore rebuilt from position: fragments on the same baseline whose gap is smaller than a word space are one run, and
a code or number inside a run is located by the widths of the characters before it (digits are exact in Times New Roman,
which is all the codes and totals need). A semester column is the header "Học kỳ k" a code box sits under; the
semester totals are the all-number row under the columns; the programme total is the "Tổng …TC" line.

Hard rule: never guess. The reader returns a plan only when every printed number is reproduced: the credits of each
column equal its printed total (when the PDF prints one), and the credits of all counted courses equal the printed
programme total. Courses the PDF's own note leaves out of that total ("Không tính HP giáo dục thể chất, giáo dục quốc
phòng …") are kept with counts_toward_credits=False. Anything else raises KhgdError with the precise reason, in
Vietnamese, for the training office to check by hand.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

from campus247.domain.training.khgd import KhgdError, KhgdItem, KhgdPlan
from campus247.infrastructure.training.khgd_pdf import parse_khgd

MERGE_GAP = 0.55  # em: fragments closer than this on one baseline are one run (a word space is 0.25 em)
HEADER_BAND = 6.0  # points: header cells this close in y are one band
BASELINE = 0.6  # points: fragments whose baselines differ by less are on one line
CODE = re.compile(r"(?<![\d.])(\d{6}|\d{2,4}[xX]{2,4})\s*[-–]\s*(\d{1,2})(?!\d)")
LOOSE_CODE = re.compile(r"(?<![\d.])(\d{3,8}|\d{3,6}[xX]{2})\s*[-–]\s*(\d{1,2})(?!\d)")
HEADER = re.compile(r"[Hh][ọo]c\s*k[ỳyì]\s*(\d{1,2})")
TOTAL = re.compile(r"Tổng(?:\s*số)?(?:\s*TC|\s*tín\s*chỉ)?\s*(?:toàn\s*khóa)?\s*:?\s*(\d(?:\s?\d){0,3})\s*TC|"
                   r"(?<!\d)(\d{3})\s*Tín\s*chỉ\s*\((?:Không|Chưa)\s*tính", re.I)
NOT_COUNTED_NOTE = re.compile(r"\(\s*(?:Không|Chưa)\s+tính([^)]*)\)?", re.I)
TABLE_HEADER = re.compile(r"^\s*STT\s+Mã\s*(?:HP|học\s*phần)\b", re.I)
TABLE_ROW = re.compile(r"^\s*(\d{1,3})\s+(\d{6}|\d{2,4}[xX]{2,4})\s+(.+)\s+(\d{1,2})(?:\s+([^\d\s].*))?$")  # greedy: the credits are the last number before the group
SEMESTER_ROW = re.compile(r"^\s*Học\s*kỳ\s*(\d{1,2})\s*$", re.I)
PHYSICAL_EDUCATION = re.compile(r"(?:Giáo\s*d\s*ục|GD)\s*(?:thể|thế)\s*chất", re.I)
NAME_TOLERANCE = 22.0  # points: a name line belongs to the code above it when their centres are this close
FIRST_LINE_EM, NEXT_LINE_EM = 3.4, 2.4  # vertical distance (in font sizes) from a code to its name, and between name lines


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def _char_em(ch: str) -> float:
    """Width of one character in em for Times New Roman; exact for digits, space and dashes, close for letters."""
    if ch.isdigit() or ch in "–":
        return 0.5
    if ch == " ":
        return 0.25
    if ch == "-":
        return 0.333
    if ch.isupper():
        return 0.68
    if ch.isalpha():
        return 0.46
    return 0.3


@dataclass
class _Run:
    """Text on one baseline made of fragments that touch; ``starts`` gives the x of each fragment for offsets."""

    y: float
    size: float
    text: str
    x0: float
    page: int
    starts: list[tuple[int, float]] = field(default_factory=list)  # (offset in text, x of that fragment)
    x1: float = 0.0

    def x_at(self, index: int) -> float:
        offset, x = 0, self.x0
        for off, fx in self.starts:
            if off <= index:
                offset, x = off, fx
        return x + sum(_char_em(c) for c in self.text[offset:index]) * self.size

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2


def _width(text: str, size: float) -> float:
    return sum(_char_em(c) for c in text) * size


def _runs(page, page_no: int) -> list[_Run]:
    raw: list[tuple[float, float, str, float]] = []

    def visit(text, cm, tm, _font, size):
        if text and text.strip():
            raw.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[5] * cm[3] + tm[4] * cm[1] + cm[5], text,
                        (size or 10.0) * abs(tm[3] * cm[3] or 1.0)))
    page.extract_text(visitor_text=visit)
    raw.sort(key=lambda f: (-f[1], f[0]))
    lines: list[list[tuple[float, float, str, float]]] = []
    for frag in raw:
        if lines and abs(lines[-1][0][1] - frag[1]) < BASELINE:
            lines[-1].append(frag)
        else:
            lines.append([frag])
    runs: list[_Run] = []
    for line in lines:
        line.sort(key=lambda f: f[0])
        current: _Run | None = None
        for x, y, text, size in line:
            if current is not None and x - current.x1 <= MERGE_GAP * size:
                gap = x - current.x1
                if gap > 0.4 * size and not current.text.endswith(" ") and not text.startswith(" "):
                    current.text += " "
                current.starts.append((len(current.text), x))
                current.text += text
                current.x1 = x + _width(text, size)
                continue
            if current is not None:
                runs.append(current)
            current = _Run(y, size, text, x, page_no, [(0, x)], x + _width(text, size))
        if current is not None:
            runs.append(current)
    return runs


def _page_text(runs: list[_Run]) -> list[str]:
    rows: dict[float, list[_Run]] = defaultdict(list)
    for r in runs:
        rows[round(r.y)].append(r)
    return [_norm("  ".join(r.text for r in sorted(rs, key=lambda r: r.x0))) for _, rs in sorted(rows.items(), reverse=True)]


@dataclass(frozen=True)
class _Box:
    code: str
    credits: int
    x0: float
    x1: float
    y: float
    size: float
    page: int
    star: bool = False

    @property
    def center(self) -> float:
        return (self.x0 + self.x1) / 2


def _boxes(runs: list[_Run]) -> list[_Box]:
    out = []
    for r in runs:
        for m in CODE.finditer(r.text):
            out.append(_Box(m.group(1), int(m.group(2)), r.x_at(m.start()), r.x_at(m.end()), r.y, r.size, r.page,
                            r.text[m.end():m.end() + 1] == "*"))
    return out


def _title(page_texts: list[str]) -> str:
    keep = [t for t in page_texts[:12] if "KẾ HOẠCH GIẢNG DẠY" in t.upper() or re.match(r"^(NGÀNH|CHUYÊN NGÀNH)\b", t.strip(), re.I)
            or "KHUNG CHƯƠNG TRÌNH" in t.upper()]
    return _norm(" ".join(keep))[:300]


def _excluded_phrases(text: str) -> tuple[str, list[str]]:
    """What the printed note leaves out of the total, as the note's own wording and as name phrases to match."""
    m = NOT_COUNTED_NOTE.search(text)
    if m is None:
        return "", []
    note = _norm("Không tính" + m.group(1)).rstrip(" ;,.")
    body = re.sub(r"(?i)^không tính\s*(?:HP|học phần)?\s*", "", note)
    body = re.sub(r"(?i)quốc phòng\s*(?:và|,)\s*an ninh", "quốc phòng", body)
    phrases = []
    for part in re.split(r"[,;]| và ", body):
        part = _norm(part).lower().strip(" ;,.*")
        if part and not part.startswith(("theo ", "các ", "hp ")) and len(part) > 3 and part != "an ninh":
            phrases.append(part.removeprefix("hp ").strip())
    return note, phrases


def _canon(text: str) -> str:
    """Lower-case, without spaces, the abbreviations and typos the plans use for one course ("GD QP", "Thế chất") unified;
    spaces go because the text layer drops or adds them inside words ("thểchất", "Giáo d ục")."""
    low = unicodedata.normalize("NFC", text).lower()
    low = re.sub(r"\s+", "", low)
    low = re.sub(r"gdqp|giáodụcqp|gdquốcphòng", "giáodụcquốcphòng", low)
    low = re.sub(r"gdtc|gdthểchất|gdthếchất", "giáodụcthểchất", low)
    return low.replace("thếchất", "thểchất")


def _is_not_counted(name: str, phrases: list[str]) -> bool:
    low = _canon(name)
    return any(low.startswith(_canon(p)) for p in phrases)


class _NotThisLayout(KhgdError):
    """The file is not the layout this reader reads at all (as opposed to being that layout and failing a check)."""


# ------------------------------------------------------------------------------------------------ split diagram
def _header(runs: list[_Run]) -> tuple[list[tuple[int, float]], float] | None:
    """The "Học kỳ k" cells of one band (cells of one row differ by a point or two in baseline, and a wide plan may print
    its semesters on two rows): (number, centre x) sorted by x, and the y of the band's lowest cell."""
    hits = [(int(m.group(1)), (r.x_at(m.start()) + r.x_at(m.end())) / 2, r.y) for r in runs for m in HEADER.finditer(r.text)]
    best: list[tuple[int, float, float]] = []
    for _, _, y in hits:
        band = [h for h in hits if abs(h[2] - y) <= HEADER_BAND]
        if len({h[0] for h in band}) > len({h[0] for h in best}):
            best = band
    if len({h[0] for h in best}) < 2:
        return None
    return [(n, x) for n, x, _ in sorted(best, key=lambda h: h[1])], min(h[2] for h in best)


def _column(x: float, centers: list[float]) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


def _column_centers(xs: list[float], n: int, header: list[float]) -> list[float]:
    """Centres of the n columns the code boxes form: split the sorted box positions at the n-1 widest gaps. The header
    cannot place them (its letters are too wide to measure), the boxes can (codes are digits, exact)."""
    xs = sorted(xs)
    try:
        if len(xs) < n:
            raise KhgdError(f"Chỉ tìm thấy {len(xs)} ô học phần cho {n} cột học kỳ.")
        cuts = sorted(sorted(range(1, len(xs)), key=lambda i: xs[i] - xs[i - 1], reverse=True)[:n - 1])
        groups = [xs[a:b] for a, b in zip([0, *cuts], [*cuts, len(xs)], strict=True)]
        widest = max(g[-1] - g[0] for g in groups)
        narrowest_gap = min((xs[i] - xs[i - 1] for i in cuts), default=float("inf"))
        if narrowest_gap <= 2 * widest or narrowest_gap < 15:
            raise KhgdError(f"Không tách được {n} cột học kỳ: các ô học phần không xếp thành cột rõ ràng.")
        return [sum(g) / len(g) for g in groups]
    except KhgdError:
        # A semester without any coded box leaves fewer clusters than headers; then the header cells place the columns,
        # but only if every box sits right under one of them.
        spacing = min((b - a for a, b in zip(header, header[1:])), default=0.0)
        if spacing > 30 and all(min(abs(c - x) for c in header) <= 0.2 * spacing for x in xs):
            return header
        raise


def _total_row(runs: list[_Run], below: float, floor: float, count: int) -> tuple[list[int], float] | None:
    """The semester totals: a row of only numbers, ``count`` of them, under the lowest course box."""
    rows: dict[float, list[tuple[float, int]]] = defaultdict(list)
    for r in runs:
        if floor < r.y < below and re.fullmatch(r"\d{1,2}(?:\s*TC)?(?:\s+\d{1,2}(?:\s*TC)?)*", r.text.strip()):
            for m in re.finditer(r"\d+", r.text):
                rows[round(r.y)].append((r.x_at(m.start()), int(m.group())))
    found = [([v for _, v in sorted(vals)], y) for y, vals in sorted(rows.items(), reverse=True) if len(vals) == count]
    return found[0] if len(found) == 1 else None


def _names(boxes: list[_Box], runs: list[_Run], column_of, floor: float) -> dict[int, str]:
    """A name line belongs to the nearest code above it whose centre is within NAME_TOLERANCE; lines must follow each
    other without a gap."""
    lines: dict[int, list[_Run]] = defaultdict(list)
    for r in runs:
        text = r.text.strip()
        if r.y <= floor or not text or re.fullmatch(r"[\d\s.,*]+", text) or CODE.search(text) or HEADER.search(text):
            continue
        if re.search(r"Tổng|Ghi chú|Chú thích|Người lập|Trưởng|HPTCBB|Học (?:trong|phần)", text):
            continue
        cx = r.center
        best, best_gap = None, None
        for i, b in enumerate(boxes):
            gap = b.y - r.y
            if gap > 0 and abs(b.center - cx) <= NAME_TOLERANCE + (r.x1 - r.x0) / 8 and column_of(b.center) == column_of(cx) \
                    and (best_gap is None or gap < best_gap):
                best, best_gap = i, gap
        if best is not None:
            lines[best].append(r)
    out: dict[int, str] = {}
    for i, rs in lines.items():
        b, last, parts = boxes[i], boxes[i].y, []
        for r in sorted(rs, key=lambda r: -r.y):
            limit = (FIRST_LINE_EM if not parts else NEXT_LINE_EM) * max(r.size, b.size)
            if last - r.y > limit:
                break
            text = r.text
            if parts and (m := PHYSICAL_EDUCATION.search(text)) is not None:
                text = text[:m.start()].strip()  # the box beside it: physical education has no credits in the column
                if not text:
                    break
            parts.append(text)
            last = r.y
        out[i] = _norm(" ".join(parts))
    return out


def parse_split_diagram(path: Path | str) -> KhgdPlan:
    data = Path(path).read_bytes()
    reader = PdfReader(Path(path))
    pages = [_runs(p, n) for n, p in enumerate(reader.pages, start=1)]
    if not any(pages):
        raise _NotThisLayout("Tệp PDF không có lớp chữ (bản quét hoặc chữ đã chuyển thành hình): không đọc được tự động.")
    blocks = [(n, runs, h) for n, runs in enumerate(pages, start=1) if (h := _header(runs)) is not None]
    if not blocks:
        raise _NotThisLayout("Không tìm thấy hàng tiêu đề 'Học kỳ 1 … Học kỳ N' trong lớp chữ của tệp: không phải sơ đồ kế hoạch giảng dạy theo cột.")
    if len(blocks) > 1:
        listed = "; ".join(f"trang {n}: {_title(_page_text(runs)) or 'không có tiêu đề'}" for n, runs, _ in blocks)
        raise KhgdError(f"Tệp có {len(blocks)} sơ đồ học kỳ ({listed}): không biết sơ đồ nào là chương trình cần nhập, kiểm tra tay.")
    page_no, runs, (header, header_y) = blocks[0]
    numbers = [n for n, _ in header]
    if numbers != list(range(1, len(numbers) + 1)):
        raise KhgdError(f"Hàng tiêu đề học kỳ không liên tục hoặc bị trùng ({numbers}).")
    semesters = len(numbers)
    body = [r for r in runs if r.y < header_y - 1]
    texts = _page_text(runs)
    boxes = _boxes(body)
    if not boxes:
        raise KhgdError("Không tìm thấy ô học phần dạng 'mã – tín chỉ' dưới hàng tiêu đề học kỳ.")
    loose = [m.group(0) for r in body for m in LOOSE_CODE.finditer(r.text) if not CODE.fullmatch(m.group(0).strip())]
    full_text = "\n".join(line for runs_ in pages for line in _page_text(runs_))
    printed = [int(re.sub(r"\s", "", m.group(1) or m.group(2))) for m in TOTAL.finditer(full_text)]
    if not printed:
        raise KhgdError("Không tìm thấy dòng 'Tổng: …TC' để đối chiếu tổng tín chỉ.")
    if len(set(printed)) > 1:
        raise KhgdError(f"Tệp in nhiều tổng tín chỉ khác nhau ({sorted(set(printed))}): không biết tổng nào của chương trình.")
    printed_total = printed[0]
    note, phrases = _excluded_phrases(full_text)
    total_line_y = max((r.y for r in body if TOTAL.search(r.text)), default=0.0)
    lowest = min(b.y for b in boxes)
    centers = _column_centers([b.center for b in boxes], semesters, [x for _, x in header])
    found = _total_row(body, lowest, total_line_y, semesters)
    row, row_y = found if found else (None, total_line_y)

    def column_of(x: float) -> int:
        return _column(x, centers)
    names = _names(boxes, body, column_of, row_y)
    items, missing = [], []
    for i, b in enumerate(boxes):
        name = names.get(i, "")
        if not name:
            missing.append(b.code)
            continue
        items.append(KhgdItem(column_of(b.center) + 1, b.code, b.credits, name, b.page, not _is_not_counted(name, phrases)))
    if missing:
        raise KhgdError(f"Học phần {', '.join(missing[:5])}{'…' if len(missing) > 5 else ''} không có tên dưới mã: không ghép được ô học phần.")
    plan_notes = ["Tổng từng học kỳ không in thành một hàng trên PDF; tính từ các ô học phần."] if row is None else []
    for n, other in enumerate(pages, start=1):
        extra = [b.code for b in _boxes(other)] if n != page_no else []
        if extra:
            plan_notes.append(f"Trang {n} có {len(extra)} ô học phần ngoài sơ đồ chính (học phần theo hướng, bản phụ) không nhập tự động: "
                              + ", ".join(extra[:8]) + ("…" if len(extra) > 8 else "") + ".")
    plan = KhgdPlan(_title(texts), semesters, tuple(sorted(items, key=lambda i: (i.semester, i.code))),
                    tuple(row) if row else tuple(sum(i.credits for i in items if i.semester == s and i.counts_toward_credits)
                                                 for s in range(1, semesters + 1)),
                    printed_total, note, hashlib.sha256(data).hexdigest(), tuple(plan_notes))
    if loose:
        raise KhgdError(f"Có mã học phần không đủ 6 chữ số ({', '.join(sorted(set(loose))[:4])}): in sai trên tài liệu, không đoán lại.")
    _verify(plan)
    where: dict[str, list[int]] = defaultdict(list)
    for i in plan.items:
        where[i.code].append(i.semester)
    dup = {code: sems for code, sems in where.items() if len(sems) > 1}
    if dup:
        listed = ", ".join(f"{code} ({len(sems)} ô, học kỳ {' và '.join(map(str, sorted(set(sems))))})" for code, sems in sorted(dup.items())[:6])
        raise KhgdError(f"Mã học phần in nhiều lần trong sơ đồ: {listed}{'…' if len(dup) > 6 else ''}; không biết đó là học phần "
                        "lặp lại, phương án tự chọn hay in nhầm (các tổng in đều khớp), kiểm tra tay.")
    return plan


def _verify(plan: KhgdPlan) -> None:
    wrong = [f"học kỳ {s}: đọc được {plan.semester_credits(s)}, in {plan.semester_totals[s - 1]}"
             for s in range(1, plan.semesters + 1) if plan.semester_credits(s) != plan.semester_totals[s - 1]]
    if wrong:
        raise KhgdError("Tổng tín chỉ từng cột không khớp (" + "; ".join(wrong) + "). Kiểm tra tay trước khi nhập.")
    if plan.counted_credits != plan.total_credits:
        raise KhgdError(f"Từng cột khớp số in nhưng cộng lại được {plan.counted_credits} tín chỉ, tổng chương trình in trên tài liệu là "
                        f"{plan.total_credits}: chính tài liệu không tự khớp (hoặc có học phần ngoài các ô), kiểm tra tay.")


# ------------------------------------------------------------------------------------------------ row table
def parse_table(path: Path | str) -> KhgdPlan:
    """The row table: "STT  Mã HP  Tên học phần  Số TC …" under "Học kỳ k" rows."""
    data = Path(path).read_bytes()
    reader = PdfReader(Path(path))
    texts: list[tuple[int, str]] = []
    for n, page in enumerate(reader.pages, start=1):
        texts += [(n, line) for line in _page_text(_runs(page, n))]
    if not any(TABLE_HEADER.match(t) for _, t in texts):
        raise _NotThisLayout("Không tìm thấy hàng tiêu đề bảng 'STT / Mã HP / Tên học phần / Số TC'.")
    items, semester, last_stt = [], 0, 0
    for n, line in texts:
        if (m := SEMESTER_ROW.match(line)) is not None:
            semester, last_stt = int(m.group(1)), 0
            continue
        if semester and (m := TABLE_ROW.match(line)) is not None:
            stt, code, name, credits = int(m.group(1)), m.group(2), m.group(3), int(m.group(4))
            if stt != last_stt + 1:
                raise KhgdError(f"Trang {n}: học kỳ {semester} có dòng số {stt} sau dòng số {last_stt} (dòng giữa là nhóm học phần tự chọn "
                                "hoặc bị ngắt, tín chỉ từng mã không đọc được chắc chắn): không đoán, kiểm tra tay.")
            last_stt = stt
            items.append(KhgdItem(semester, code, credits, _norm(name), n))
    if not items:
        raise KhgdError("Bảng không có dòng học phần nào dưới các hàng 'Học kỳ k'.")
    semesters = max(i.semester for i in items)
    full = "\n".join(t for _, t in texts)
    printed = [int(re.sub(r"\s", "", m.group(1) or m.group(2))) for m in TOTAL.finditer(full)]
    if not printed:
        raise KhgdError(f"Bảng đọc được {len(items)} học phần, {sum(i.credits for i in items)} tín chỉ nhưng tài liệu "
                        "không in tổng tín chỉ chương trình nên không đối chiếu được.")
    note, phrases = _excluded_phrases(full)
    items = [KhgdItem(i.semester, i.code, i.credits, i.name, i.page, not _is_not_counted(i.name, phrases)) for i in items]
    plan = KhgdPlan(_title([t for _, t in texts]), semesters, tuple(items),
                    tuple(sum(i.credits for i in items if i.semester == s and i.counts_toward_credits) for s in range(1, semesters + 1)),
                    printed[0], note, hashlib.sha256(data).hexdigest(),
                    ("Tổng từng học kỳ không in trên PDF; tính từ các dòng học phần.",))
    _verify(plan)
    return plan


def _recognised(exc: KhgdError) -> bool:
    return not isinstance(exc, _NotThisLayout) and not exc.reason.startswith("Không tìm thấy hàng tiêu đề")


def read_khgd_any(path: Path | str) -> KhgdPlan:
    """The first reader that understands the file and whose totals match. When none does, the error is the reason of the
    reader that recognised the layout and then refused it (a total that does not add up says more than "not a table")."""
    errors: list[KhgdError] = []
    for reader in (parse_khgd, parse_split_diagram, parse_table):
        try:
            return reader(path)
        except KhgdError as exc:
            errors.append(exc)
    old, split, table = errors
    best = next((e for e in (table, split, old) if _recognised(e)), split)
    raise KhgdError(best.reason)
