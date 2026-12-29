"""Deterministic intent and answer-changing slot detection for HUCE source reads."""
from __future__ import annotations

import re
from collections.abc import Sequence

from campus247.rag_v2.scope_ranges import cohort_of
from campus247.rag_v2.types import Understanding
from campus247.rag_v2.understanding.normalize import fold, normalize_query

_TOPICS = {
    "hoc_phi": ("hoc phi", "muc thu", "dong tien hoc"),
    "hoc_bong": ("hoc bong",), "hoc_phan": ("hoc phan", "dang ky", "rut mon", "tin chi"),
    # "bị cảnh báo" said by a student is the academic warning ("em bị cảnh báo rồi thì sao").
    "quy_che": ("quy che", "quy dinh", "buoc thoi hoc", "canh bao hoc", "bi canh bao", "bao luu", "nghi hoc"),
    "tot_nghiep": ("tot nghiep",), "ky_tuc_xa": ("ky tuc xa",),
    "thu_vien": ("thu vien",), "chuong_trinh": ("chuong trinh", "nganh", "tien quyet", "song hanh"),
    "thu_tuc": ("thu tuc", "ho so", "bang diem", "giay xac nhan"),
    "lich": ("lich thi", "lich hoc", "nghi tet", "khai giang"),
}
# Codes and names denote the same scope; retrieval also uses this function on
# source scopes. Generic degree/program tracks remain explicit (not inferred).
def _load_programmes() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Reviewed programme keys and names from rag_v2/data/programmes.json (plan 6.6.2: data, not code)."""
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[1] / "data" / "programmes.json").read_text(encoding="utf-8"))
    if data.get("schema") != "rag-v2-programmes-v1":
        raise ValueError("unknown programmes schema")
    return tuple((str(p["key"]), tuple(str(n) for n in p["names"])) for p in data["programmes"])


_PROGRAMS = _load_programmes()
_TRACKS = ("chat luong cao", "tien tien", "vua lam vua hoc", "lien thong", "dai tra", "chinh quy")
_TRACK_LABELS = ("chất lượng cao", "tiên tiến", "vừa làm vừa học", "liên thông", "đại trà", "chính quy")
# Words that name no subject. A word typed with its marks is compared with its marks: "muộn" (late) is not "muốn" (want), "máy" is not
# "mấy", "khí" is not "khi". Typed without them it can be either and counts as the empty one, as before.
_NO_SUBJECT = frozenset(("là gì nào thế sao ai đâu ở bao nhiêu mấy khi lúc có không được chưa nhé ạ đã dạ đi với ơi "
                         "vậy thì và của về cho tôi em mình bạn anh chị thầy xin hỏi biết giúp cần muốn hay này đó do "
                         "kia cái việc chuyện làm như một những các rất quá chút nữa rồi sẽ phải nên từ đến vì tại "
                         "bị mà nếu thủ tục quy định thông tin vấn đề hướng dẫn nội dung trường huce sinh viên nhà "
                         "chỗ nơi nói để vẫn hãy thấy nhưng lắm đúng dùng hồi").split())
_CHAT_SHORTHAND = frozenset("bn mn mng e c b z v vs k kh r t ak nha hen nhen ne ha oi".split())      # "bao nhiêu", "mọi người", "em", "vậy", ...
_NO_SUBJECT_FOLDED = frozenset(map(fold, _NO_SUBJECT)) | _CHAT_SHORTHAND
# Words that say something about a subject and need one: "Em phải nộp ở đâu?", "Hạn là khi nào?", "Mẫu nào em cần dùng?".
_NEEDS_SUBJECT = frozenset(("nộp hạn thời trễ muộn sớm mẫu đủ thiếu nhóm thuộc loại mục đợt lần khoản phần bên người họ ad bảo hợp cách "
                            "lịch kết quả giải quyết áp dụng tính bước xong tiếp chấp nhận bắt buộc gồm hoãn đổi giữ lâu ký vụ kiểu giờ ngày tháng").split())
_NEEDS_SUBJECT_FOLDED = frozenset(map(fold, _NEEDS_SUBJECT))
_POINTERS = frozenset({"đó", "này", "kia", "nó"})
SLOT_PHRASES = {"cohort|academic_year": "khóa hoặc năm học", "program": "ngành, hệ hoặc chương trình đào tạo",
                "semester|academic_year": "học kỳ hoặc năm học"}
_SUGGEST = "Bạn muốn hỏi về học phí, học bổng, đăng ký học phần, bảo lưu, tốt nghiệp hay ký túc xá?"
_EXEMPTION_OBJECTS = ("hoc phi", "thi", "hoc phan", "mon hoc", "ngoai ngu", "gdtc", "gdqp",
                      "giao duc the chat", "giao duc quoc phong", "nghia vu", "le phi")


def contains(text: str, phrase: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text))


def _without(words: list[str], known: frozenset[str], folded: frozenset[str]) -> list[str]:
    return [w for w in words if w not in (known if fold(w) != w else folded)]


def _points_back(words: list[str]) -> bool:
    """Whether a pointer ("cái đó", "điểm này", "nó") stands in the question. In a text typed with marks "do" (because) and "nay" are
    not pointers, and "độ", "nợ" never are; "kỳ này", "hôm nay" name a time."""
    marked = any(fold(w) != w for w in words)
    known = _POINTERS if marked else frozenset(map(fold, _POINTERS))
    return any(w in known and not (fold(w) == "nay" and i and fold(words[i - 1]) in {"hom", "nam", "ky", "thang", "tuan", "hien"})
               and not (fold(w) == "do" and i and fold(words[i - 1]) == "tu") for i, w in enumerate(words))


def _as_typed(*phrases: str, marked: Sequence[str] = ()) -> re.Pattern:
    """Finds phrases whose words carry their own diacritics or none: "toán khoa" folds to "toàn khóa" but is not it.
    The `marked` ones count only with their diacritics."""
    either = [r"\s+".join(f"(?:{word}|{fold(word)})" for word in phrase.split())
              for phrase in sorted(phrases, key=len, reverse=True)]
    return re.compile(r"(?<!\w)(?:" + "|".join([*either, *marked]) + r")(?!\w)")


# Total credits of a whole programme. _TOTAL_WORDS are the words such a question can be made of without saying which programme it
# means. They belong to the question, never to a document: a programme, class code, course or document, known today or added
# later, is not among them, so a question that names one is always looked up. A word missing here costs one look-up, never a
# dead end; a word that could be a name by itself ("may", "anh", "nhi") is listed inside a phrase or only with its diacritics.
_WHOLE_TOTAL = _as_typed("tổng", "toàn khóa", "toàn khoá", "ra trường")
_TOTAL_WORDS = _as_typed(
    "tổng", "tổng số", "tổng cộng", "tín chỉ", "số tín chỉ", "bao nhiêu", "bn", "mấy tín chỉ", "là mấy",
    "toàn khóa", "toàn khoá", "cả khóa", "cả khoá", "toàn bộ", "chương trình", "chương trình đào tạo", "ngành", "lớp", "trường",
    "ra trường", "tốt nghiệp", "tích lũy", "tích luỹ", "hoàn thành", "đang", "học", "hết", "xong", "đủ",
    "cho", "hỏi", "xin", "muốn", "biết", "với", "anh chị", "sinh viên", "em", "e", "mình", "tôi", "ad", "admin", "ơi",
    "của", "trong", "để", "là", "thì", "có", "cần", "phải", "này", "vậy", "v", "z", "thế", "ạ", "a",
    marked=("khóa học", "khoá học", "hệ", "được", "dạ", "nhỉ", "nhé"))
WHICH_PROGRAMME = ("Tổng số tín chỉ khác nhau theo ngành và chương trình đào tạo. Bạn học ngành nào, "
                   "hệ kỹ sư, kiến trúc sư hay cử nhân, khóa nào? Bạn cho biết để mình tra đúng chương trình.")
# Shown under an answer found without a recognised programme. It is true whether the user named theirs in words we do not know or
# named none, so nothing has to guess which: one programme's total is never passed off as the user's own.
PROGRAMME_ASK_BACK = ("Nội dung trên áp dụng đúng cho chương trình hoặc đối tượng ghi trong nguồn được dẫn. Nếu bạn học ngành, hệ "
                      "hoặc khóa khác, bạn cho biết để mình tra đúng nhé.")
# Added when such a look-up finds nothing. It asks for the full name, which also helps someone who did write a short one.
PROGRAMME_NOT_FOUND = ("Tổng số tín chỉ khác nhau theo ngành và chương trình đào tạo. Bạn ghi tên đầy đủ của ngành, hệ (kỹ sư, "
                       "kiến trúc sư hay cử nhân) và khóa để mình tra lại nhé.")
_COHORT_OR_YEAR = re.compile(r"\b(?:(?:khóa|khoá|khoa)\s+)?k\s*\d{2,3}\b|\b(?:khóa|khoá|khoa)\s+\d{2,3}\b"
                             r"|\b(?:(?:năm|nam)\s+(?:(?:học|hoc)\s+)?)?20\d{2}(?:-20\d{2})?\b")


def _names_nothing(query: str) -> bool:
    """Whether a total-credits question has no word left that could tell one programme from another (a cohort does not)."""
    return not re.search(r"\w", _TOTAL_WORDS.sub(" ", _COHORT_OR_YEAR.sub(" ", query.lower())))


def _exemption_object(query: str) -> bool:
    # Folding makes the conjunction "thì" indistinguishable from the exam "thi".
    return (any(contains(fold(query), p) for p in _EXEMPTION_OBJECTS if p != "thi")
            or contains(query, "thi"))


def program_key(value: str) -> str:
    text = fold(normalize_query(value))
    for code, names in _PROGRAMS:
        if any(contains(text, name) for name in names):
            return code
    return text


_NOT_A_CLASS_CODE = frozenset({"tc", "tin", "tiet", "sv", "sinh", "mon", "hp", "lop", "diem", "phut", "gio", "ngay",
                               "thang", "nam", "ky", "buoi", "tuan", "dong", "trieu", "nghin"})


# "Em trúng tuyển năm 2019", "sinh viên nhập học 2021", "khóa tuyển sinh năm 2022": the year a person entered names the cohort. A calendar,
# a score or a round of admission of a year names none, and "từ khóa tuyển sinh 2024" is a range.
_ENTERED = re.compile(
    r"(?<!\blich )(?<!\bdiem )(?<!\bdot )(?<!\bngay )(?<!\bhan )(?<!\bthu tuc )(?<!\bho so )(?<!\bthong bao )(?<!\bke hoach )(?<!\bgiay )(?<!\bgiay bao )"
    r"(?<!\btu )(?:\b(?:trung tuyen|nhap hoc|nhap truong|vao truong|vao hoc|do dai hoc)|(?<!\btu )\b(?:khoa|sinh vien|sv) tuyen sinh)"
    r"\s+(?:vao\s+|hoi\s+|tu\s+)?(?:nam\s+)?(20[1-3]\d)\b(?!\s*(?:-|–|den\b|toi\b|tro\b|ve\b|va sau\b|va truoc\b))")


def _cohorts(text: str) -> list[str]:
    """Cohort numbers named as "K71", "K71CD" or by a class code such as "71CS" / "66XD1" (a number then letters)."""
    found = [m[1] for m in re.finditer(r"\bk\s*(\d{2,3})(?=[a-z]|\b)", text)]
    # "khóa 67" (folded "khoa 67") names cohort K67, as the source snapshot reads it.
    found += [m[1] for m in re.finditer(r"\bkhoa\s+(\d{2})\b", text)]
    for m in re.finditer(r"\b(\d{2})([a-z]{2,})\d?\b", text):
        if 55 <= int(m[1]) <= 80 and m[2] not in _NOT_A_CLASS_CODE:
            found.append(m[1])
    if not found and (year := _ENTERED.search(text)) and 2010 <= int(year[1]) <= 2035:
        found.append(str(cohort_of(int(year[1]))))
    return found


def _document_majors(text: str, vocabulary) -> list[str]:
    """Majors the documents themselves name (Vocabulary.majors, folded) that the question mentions, longest first."""
    majors = getattr(vocabulary, "majors", ()) if vocabulary is not None else ()
    found = [m for m in sorted(majors, key=len, reverse=True) if contains(text, m)]
    return [m for m in found if not any(m != other and m in other for other in found)]


def _many(text: str, vocabulary=None):
    """Whether the question names more than one cohort, year or programme ("so sánh K70 và K71")."""
    cohorts = set(_cohorts(text))
    # "K70 trở xuống" / "từ K69 trở đi" name a range, not one cohort: it must not filter to that single cohort.
    ranged = bool(re.search(r"\b(?:k\s*|khoa\s+)\d{2,3}\s*(?:tro xuong|tro ve truoc|ve truoc|va truoc|tro len|tro di|tro ve sau|va sau)\b", text))
    years = set(re.findall(r"\b20\d{2}-20\d{2}\b", text))
    programs = {code for code, names in _PROGRAMS if any(contains(text, name) for name in names)}
    programs |= set(re.findall(r"\b7\d{6}\b", text))
    programs |= {program_key(m) for m in _document_majors(text, vocabulary)}
    return len(cohorts) > 1 or ranged, len(years) > 1, len(programs) > 1


def _scope(text: str, vocabulary=None):
    many_cohort, many_year, many_program = _many(text, vocabulary)
    # Several named values are not a filter: keeping only the first would silently drop the others' sources.
    cohort_numbers = [] if many_cohort else _cohorts(text)
    cohort = [None, cohort_numbers[0]] if cohort_numbers else None
    year = None if many_year else re.search(r"\b20\d{2}-20\d{2}\b", text)
    program = None if many_program else next((code for code, names in _PROGRAMS if any(contains(text, name) for name in names)), None)
    if program is None and not many_program:
        # A major the documents name, not one of the reviewed entries: its folded name is its key (plan 6.6.2).
        majors = _document_majors(text, vocabulary)
        program = program_key(majors[0]) if majors else None
    if program is None and not many_program:
        code = re.search(r"\b7\d{6}\b", text)
        program = code[0] if code else next((label for key, label in zip(_TRACKS, _TRACK_LABELS)
                                            if contains(text, key)), None)
    return ("K" + cohort[1] if cohort else None, program, year[0] if year else None)


def analyze(question: str, history_turns: Sequence[str] = (), vocabulary=None) -> Understanding:
    query = normalize_query(question)
    text = fold(query)
    # "miễn phí" (free of charge) is not an exemption question.
    exemption = bool(re.search(r"\bmien\b(?!\s+phi\b)", text))
    unnamed_exemption = exemption and not _exemption_object(query)
    topics = tuple(key for key, phrases in _TOPICS.items() if any(contains(text, p) for p in phrases))
    # A correction ("à nhầm, em K70 chứ không phải K69") names the value it withdraws: that value is not the scope.
    scope_text = re.sub(r"\b(?:chu\s+)?khong phai(?:\s+la)?\s+(?:k\s*\d{2,3}|khoa\s+\d{2}|20\d{2}-20\d{2})\b", " ", text)
    correction = bool(re.match(r"(?:a\s+|a ma\s+|oi\s+)?nham\b", text)) or scope_text != text
    cohort, program, year = _scope(scope_text, vocabulary)
    many_cohort, many_year, many_program = _many(scope_text, vocabulary)
    semester = bool(re.search(r"\bhoc ky\s*(?:[123]|i{1,3})\b", text))
    # Carry context only for elliptical follow-ups and corrections, never for a new named topic.
    elliptical = bool(re.fullmatch(
        r"(?:con |the con |vay )?(?:k\s*\d{2,3}|20\d{2}-20\d{2}|hoc ky\s*[123]|bao nhieu|khi nao|bao gio)[?!. ]*", text))
    followup = bool(history_turns) and (elliptical or unnamed_exemption or correction
                                        or text.startswith(("con ", "the con ", "vay ")))
    if followup:
        for previous in reversed(history_turns[-4:]):
            prior = analyze(previous, ())
            # An earlier exemption question ("được miễn GDTC không") has a subject without a topic. Unaccented "thì sao"
            # folds to the exam word "thi", so only a turn that speaks of miễn/giảm counts as one.
            exempting = bool(re.search(r"\b(?:mien|giam)\b", fold(prior.search_query))) and _exemption_object(prior.search_query)
            if (not prior.topics and not exempting) or prior.out_of_scope:
                continue
            if topics and not set(topics).intersection(prior.topics):
                break
            cohort, program, year = cohort or prior.cohort, program or prior.program, year or prior.academic_year
            if not topics:
                topics = prior.topics
                query = prior.search_query + " ; " + query
                text = fold(query)
            semester = semester or bool(re.search(r"\bhoc ky\s*(?:[123]|i{1,3})\b", fold(prior.search_query)))
            break

    # Ask what is exempted only when "miễn" is nearly the whole question ("em được miễn không?"). A question that
    # carries its own subject ("hồ sơ miễn giảm kỳ này nộp ở đâu", "tín chỉ tích lũy có tính môn được miễn không")
    # is answerable from the sources even though no exemption kind is named.
    typed = re.findall(r"\w+", query)
    words = _without(typed, _NO_SUBJECT, _NO_SUBJECT_FOLDED)
    others = [w for w in words if fold(w) not in {"mien", "giam"}]
    unnamed_exemption = exemption and not _exemption_object(query) and len(others) <= 2

    foreign_school = bool(re.search(
        r"\b(?:bach khoa|ngoai thuong|kinh te quoc dan|fpt|vinuni|hust|hcmut|harvard|stanford)\b", text)
        # "nếu" folds to "neu", so only the all-caps acronym names the university.
        or re.search(r"\bNEU\b", question))
    other_school = bool(re.search(
        r"\b(?:truong|dai hoc|dh|hoc vien|cao dang)\s+(?:y ha noi|y duoc|luat|thuong mai|su pham|thuy loi|"
        r"giao thong van tai|giao thong|cong nghiep|hang hai|nong nghiep|mo dia chat|tai nguyen|kien truc ha noi|"
        r"kien truc tp|quoc gia|phenikaa|van lang|duy tan|hoa sen|rmit|fpt|bach khoa|ngoai thuong|kinh te quoc dan|"
        r"cong nghe|tai chinh|ngan hang|bao chi|dien luc|thang long|hoa binh)\b", text))
    own_school = any(contains(text, p) for p in ("huce", "xay dung ha noi", "dhxdhn"))
    # "quy chế của trường khác" names no school, but "học tại trường khác" inside a rule question is ordinary.
    other_school = other_school or bool(re.search(r"(?:^|\bcua )(?:truong|dai hoc) khac\b", text))
    # A comparison that names the own school keeps its own-school part answerable (decided 2026-10-31), but a question that
    # asks for the other school's own content ("kể quy chế bên đó") is about that school, whatever else it names.
    other_content = bool(re.search(r"\b(?:ben do|ben ay|ben kia|truong do|truong ay|truong kia|cua ho)\b", text))
    out = ((foreign_school or other_school) and (not own_school or other_content)) or any(contains(text, p) for p in (
        "thoi tiet", "du bao mua", "gia bitcoin", "ty gia", "ket qua bong da", "tu vi"))
    qtype = "lookup"
    if out:
        qtype = "oos"
    elif any(contains(text, p) for p in ("han nop", "han dong", "han cuoi", "bao gio", "khi nao", "ngay nao")):
        qtype = "deadline"
    elif any(contains(text, p) for p in ("so sanh", "khac nhau")):
        qtype = "compare"
    elif any(contains(text, p) for p in ("lien he", "email", "dien thoai", "o dau")):
        qtype = "contact"
    elif any(contains(text, p) for p in ("thu tuc", "ho so", "cach", "nhu the nao")):
        qtype = "procedure"
    elif any(contains(text, p) for p in ("dieu kien", "duoc khong", "co duoc", "tien quyet")):
        qtype = "condition"
    elif any(contains(text, p) for p in ("bao nhieu", "may tien", "muc thu", "don gia")):
        qtype = "number"
    elif text in {"xin chao", "chao", "hello", "hi", "cam on"}:
        qtype = "smalltalk"

    # The total credits of a programme differ by major and degree. A question that names nothing to look up by has no one answer:
    # ask which programme. One that names anything is looked up; when no programme is recognised in it the slot stays open, so the
    # answer says whose total it is, and a look-up that finds nothing asks for the programme (service).
    # A per-semester load or a debt count is a different question.
    total_credits = (contains(text, "tin chi") and bool(_WHOLE_TOTAL.search(query.lower()))
                     and not any(contains(text, p) for p in ("hoc ky", "ky nay", "dang ky", "toi da", "toi thieu", "no",
                                                             "hoc phi", "tien", "mien")))
    which_programme = total_credits and not program and _names_nothing(query)

    required, missing = [], []
    # A general explanation, rule, contact or procedure remains answerable even
    # when a concrete amount/date in a second facet needs more context.
    partial = any(contains(text, p) for p in (
        "quy dinh", "quy che", "dieu kien", "thu tuc", "cach", "lien he", "la gi", "nguyen tac",
        "gom nhung", "cau truc", "phuong thuc", "mien giam", "chinh sach", "doi tuong"))
    # A named decision fixes its own scope ("Quyết định 924 …"); a degree level selects the fee row like a programme.
    named_document = bool(re.search(r"\b(?:quyet dinh|thong bao|van ban|nghi dinh|cong van)\s+\d+", text))
    degree = bool(re.search(r"\b(?:cu nhan|ky su|kien truc su|ks|kts)\b", text))
    benefit = (bool(re.search(r"\b(?:mien|giam)\b.{0,80}\bhoc phi\b|\bhoc phi\b.{0,80}\b(?:mien|giam)\b", text))
               or contains(text, "ho tro chi phi hoc tap"))
    if not out and not partial and not named_document:
        if "hoc_phi" in topics and qtype == "number" and not benefit:
            required = ["cohort|academic_year", "program"]
            missing = (["cohort|academic_year"] if not (cohort or year or many_cohort or many_year) else []) + (
                ["program"] if not (program or degree or many_program) else [])
        elif qtype == "deadline" and ("hoc_phi" in topics or contains(text, "mien giam") or contains(text, "hoc bong")):
            required = ["semester|academic_year"]
            missing = [] if semester or year else required.copy()
        elif total_credits and not which_programme:
            class_code = _cohorts(_COHORT_OR_YEAR.sub(" ", text))  # "K71KTE": letters after the cohort name the programme
            required = ["program"]
            missing = [] if program or degree or many_program or class_code else required.copy()
    prompt = None
    subject = _without(words, _NEEDS_SUBJECT, _NEEDS_SUBJECT_FOLDED)
    # "Cách tính điểm đó?" with no earlier turn: the pronoun points at nothing we can see.
    dangling = (not topics and not history_turns and len(words) <= 4 and not re.search(r"\d", text) and _points_back(typed))
    # A letter grade ("điểm B+ là từ bao nhiêu", "điểm C là mấy") is a complete subject: the grading scale.
    letter_grade = bool(re.search(r"\bdiem\s+(?:chu\s+)?[a-f]\b", text))
    # One named thing is a subject, however short the question ("Phúc khảo là gì?", "Canvas là gì?"): the sources decide.
    unclear = not letter_grade and (dangling or not topics and (
        not subject or (len(words) == 1 and fold(words[0]) in {"diem", "thi", "hoc", "phi", "lop", "mon"})))
    if not out and which_programme:
        qtype, prompt = "unclear", WHICH_PROGRAMME
    elif not out and unnamed_exemption:
        qtype, prompt = "unclear", "Bạn muốn hỏi điều kiện miễn học phí, miễn thi, miễn học phần, ngoại ngữ hay giáo dục thể chất?"
    elif not out and qtype != "smalltalk" and unclear:
        qtype, prompt = "unclear", "Câu hỏi chưa rõ nội dung. " + _SUGGEST
    ask_back = None
    if missing and not prompt:
        # Answer first from whatever the sources hold per scope, then invite the user to narrow it down.
        # Blocking here made "học phí bao nhiêu?" a dead end although the fee table is public.
        ask_back = PROGRAMME_ASK_BACK if required == ["program"] else (
            "Mức này phụ thuộc vào " + " và ".join(SLOT_PHRASES[s] for s in missing) +
            ". Bạn cho biết thêm để mình chỉ đúng mức hoặc thời hạn áp dụng cho bạn nhé.")
    from campus247.rag_v2.vocabulary import EMPTY
    expansion = (vocabulary or EMPTY).expand(question)
    if expansion and expansion not in fold(query):
        # An initialism ("QLĐT") matches nothing in the documents' words; its full name does.
        query = query + " " + expansion
    return Understanding(question, query, topics, cohort, program, year, qtype,
                         tuple(required), tuple(missing), prompt, out, ask_back,
                         scope_terms=(vocabulary or EMPTY).terms_in(question))
