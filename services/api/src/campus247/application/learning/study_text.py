"""Text handling of the lecture assistant, without a model, a store or a network.

  Veil          what must not leave the server is replaced before a model reads it. Contact details, student and citizen codes and
                keys are dropped for good; a network address or a long number, which a lecture may be about, becomes a numbered
                sign ("[ĐỊA_CHỈ_1]") that is turned back in the answer, so the model never sees it and the student still does.
  find_quote    the passage of a source a quoted text stands for, as the source writes it.
  model_json    the JSON object of a model's reply, with the LaTeX backslashes models forget to escape.
  pages_asked   the pages a question names: "trang 12", "slide 3 đến 5", "trang trước".
"""
from __future__ import annotations

import ipaddress
import json
import re
from collections import Counter

from campus247.application.learning.lecture_index import clean, fold
from campus247.domain.contact_values import EMAIL_PATTERN, IP_PATTERN, PHONE_PATTERN, STUDENT_ID_PATTERN, mask_person

_KEYS = (re.compile(r"(?i)\bbearer\s+[a-z0-9_\-.]{16,}"), re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_\-]{20,})"),
         re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"))
_SIGN = re.compile(r"(?<!\w)\\?\[?(ĐỊA\\?_CHỈ|SỐ)\\?_(\d+)(?:\\?\])?")
_SPECIAL = {"0.0.0.0": "là địa chỉ toàn số 0 (với /0 là tuyến mặc định)",  # noqa: S104 -- a fact about the address, nothing is bound
            "255.255.255.255": "là địa chỉ quảng bá giới hạn (cũng là mặt nạ /32)"}
_MASK = re.compile(r"1+0*")
_PRIVATE = tuple(ipaddress.IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


class Veil:
    """One lecture's signs; `child()` adds those of one question without touching the lecture's."""

    def __init__(self, values: dict[str, str] | None = None):
        self.values = dict(values or {})                 # sign -> what it stands for
        self._signs = {v: k for k, v in self.values.items()}

    def child(self) -> Veil:
        return Veil(self.values)

    def _sign(self, kind: str, value: str) -> str:
        sign = self._signs.get(value)
        if sign is None:
            sign = f"{kind}_{len(self.values) + 1}"
            self.values[sign], self._signs[value] = value, sign
        return f"[{sign}]"

    def mask(self, text: str) -> str:
        text = text or ""
        for pattern in _KEYS:
            text = pattern.sub("[khóa bí mật]", text)
        text = STUDENT_ID_PATTERN.sub("[mã sinh viên]", mask_person(EMAIL_PATTERN.sub("[email]", text)))
        text = IP_PATTERN.sub(lambda m: self._sign("ĐỊA_CHỈ", m.group(0)), text)
        # What the outbound policy would still take for a telephone number is a figure of the lecture ("210000000000", a bit pattern,
        # the digits of 0,0497870683): it comes back in the answer.
        return PHONE_PATTERN.sub(lambda m: self._sign("SỐ", m.group(0)), text)

    def facts(self, asked: str, read: str) -> list[str]:
        """What code can say about the addresses of a question that the model sees only as signs: which kind each one is, and which
        blocks of the pages it lies in. Without this a model guesses, and "192.168.1.10" was put into the block 172.16.0.0/12."""
        signs = [s for s in dict.fromkeys(self._name(m) for m in _SIGN.finditer(asked)) if s.startswith("ĐỊA_CHỈ")]
        blocks = dict.fromkeys((m.group(1), int(m.group(2))) for m in re.finditer(r"\[(ĐỊA_CHỈ_\d+)\]\s*/\s*(\d{1,2})(?!\d)", f"{asked}\n{read}"))
        out = []
        for sign in signs:
            try:
                address = ipaddress.IPv4Address(self.values[sign])
            except (KeyError, ValueError):
                continue
            text = str(address)
            if text in _SPECIAL:
                out.append(f"[{sign}] {_SPECIAL[text]}.")
                continue
            if text.startswith("255.") and _MASK.fullmatch(f"{int(address):032b}"):
                out.append(f"[{sign}] là mặt nạ mạng /{bin(int(address)).count('1')}.")
                continue
            kind = ("loopback" if address.is_loopback else "link-local" if address.is_link_local else "multicast" if address.is_multicast
                    else "riêng (private)" if any(address in block for block in _PRIVATE)
                    else "công cộng (public), không thuộc khối riêng nào" if address.is_global else None)
            if kind:
                out.append(f"[{sign}] nếu là một địa chỉ IPv4 thì là địa chỉ {kind}.")
            for name, bits in blocks:
                try:
                    network = ipaddress.IPv4Network(f"{self.values[name]}/{bits}", strict=False)
                except (KeyError, ValueError):
                    continue
                if name != sign and address in network and bits:
                    last = " và là địa chỉ quảng bá của khối đó" if bits < 31 and address == network.broadcast_address else ""
                    out.append(f"[{sign}] nằm trong khối [{name}]/{bits}{last}.")
        return out[:12]

    def restore(self, text: str) -> str:
        return _SIGN.sub(lambda m: self.values.get(self._name(m), m.group(0)), text or "")

    @staticmethod
    def _name(match: re.Match) -> str:
        """The sign, whatever a model did to its brackets or underscores ("\\_" in LaTeX)."""
        return f"{match.group(1)}_{match.group(2)}".replace("\\", "")


# ---------------------------------------------------------------------------------------------------------------- quotes
_SAME = {"⋅": "·", "∙": "·", "•": "·", "×": "x", "✕": "x", "−": "-", "–": "-", "—": "-", "‐": "-", "‑": "-", "“": '"', "”": '"', "„": '"',
         "«": '"', "»": '"', "‘": "'", "’": "'", "′": "'", "…": ""}
_ENDS = re.compile(r"^(?:\s|\.{2,}|…)+|(?:\s|\.{2,}|…)+$")
MIN_QUOTE = 8


def _visible(text: str) -> tuple[str, list[int]]:
    """(the characters that count when two texts are compared, where each stands in `text`)."""
    letters, places = [], []
    for at, char in enumerate(text):
        if char.isspace():
            continue
        for same in _SAME.get(char, char).casefold():
            letters.append(same)
            places.append(at)
    return "".join(letters), places


def find_quote(quote: str, source: str) -> str | None:
    """The passage of `source` this quote is, or None. Whitespace, letter case, quotation marks, dashes, multiplication signs and
    dots at the ends may differ; a digit or a word may not. A quote too short to prove anything counts only as a formula."""
    source = clean(source)
    wanted, _ = _visible(_ENDS.sub("", clean(quote)))
    if len(wanted) < MIN_QUOTE and not (len(wanted) >= 4 and "=" in wanted):
        return None
    text, places = _visible(source)
    at = text.find(wanted)
    while at >= 0:
        end = at + len(wanted)
        cut = (text[at].isdigit() and at > 0 and places[at] - places[at - 1] == 1 and text[at - 1].isdigit()
               or text[end - 1].isdigit() and end < len(text) and places[end] - places[end - 1] == 1 and text[end].isdigit()
               or text[end - 1].isdigit() and re.match(r"[.,]\d", source[places[end - 1] + 1:]) is not None
               or text[at].isdigit() and re.search(r"\d[.,]$", source[:places[at]]) is not None)
        if not cut:  # "E = 20" is not a quote of "E = 200"
            return source[places[at]:places[end - 1] + 1]
        at = text.find(wanted, at + 1)
    return None


def nearest_passage(quote: str, source: str) -> str | None:
    """For a quote copied with a word or two changed (a table row, a line with symbols): the passage of the source it was copied from,
    in the source's words. Nearly every word and every number must be there, and what is returned is always the source itself."""
    words, wanted = clean(source).split(), clean(_ENDS.sub("", clean(quote))).split()
    if len(wanted) < 6 or len(words) < len(wanted):
        return None
    def form(word):
        return re.sub(r"\W+", "", fold(word)) or word
    page, asked = [form(w) for w in words], Counter(form(w) for w in wanted)
    numbers = Counter(re.findall(r"\d+(?:[.,]\d+)*", " ".join(wanted)))
    size, first, window = len(wanted), form(wanted[0]), Counter(page[:len(wanted)])
    shared = sum((asked & window).values())
    best, at = 0.0, 0
    for i in range(len(page) - size + 1):
        if i:  # the window moves by one word: one leaves, one comes in
            gone, new = page[i - 1], page[i + size - 1]
            shared -= window[gone] <= asked[gone]
            window[gone] -= 1
            window[new] += 1
            shared += window[new] <= asked[new]
        likely = shared + (0.5 if page[i] == first else 0)   # of two windows as good, the one that begins where the quote does
        if likely > best and not numbers - Counter(re.findall(r"\d+(?:[.,]\d+)*", " ".join(words[i:i + size]))):
            best, at = likely, i
    return " ".join(words[at:at + size]) if best >= 0.8 * size else None


# ------------------------------------------------------------------------------------------------------- a model's reply
# LaTeX commands that begin like a JSON escape. "\b" and "\f" are never meant as escapes; "\n", "\r", "\t" and "\u" usually are, so
# there a command is read only inside $...$.
_COMMANDS = frozenset("""rho right rightarrow rightharpoonup rangle rm rfloor rceil neg nexists nmid nu neq ne nabla not notin nsubseteq nleq ngeq
    text textbf textit textrm textsf texttt tau theta times tan tanh to top triangle tfrac tilde therefore underline underbrace uparrow
    upsilon uplus""".split())
_ESCAPE = re.compile(r"\\(?:(\\)|([a-zA-Z]+)(?![^\W\d_])|(.))", re.DOTALL)


def _escape(match: re.Match) -> str:
    whole, word, char = match.group(0), match.group(2), match.group(3)
    if match.group(1):
        return whole
    if word:
        if word[0] == "u" and re.match(r"u[0-9a-fA-F]{4}", match.string[match.start(2):match.start(2) + 5]):
            return whole        # a unicode escape such as \\u1ecf
        in_formula = match.string.count("$", 0, match.start()) % 2 == 1
        return "\\" + whole if word[0] not in "nrtu" or word in _COMMANDS and in_formula or word[0] == "u" else whole
    return whole if char in '"/bfnrtu' else "\\" + whole


def _broken(value) -> bool:
    if isinstance(value, str):
        return "\x08" in value or "\x0c" in value
    return any(map(_broken, value.values() if isinstance(value, dict) else value)) if isinstance(value, (dict, list)) else False


def model_json(text: str | None) -> dict | None:
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text or "")
    for form in (_ESCAPE.sub(_escape, text), text):
        try:
            value = json.loads(form)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict) and not _broken(value):
            return value
    return None


def rows(value) -> list[dict]:
    """A list of objects from what a model gave for one; `page_no` as a number even when it was written as "3" or "Trang 3"."""
    found = []
    for row in [value] if isinstance(value, dict) else value if isinstance(value, list) else []:
        if not isinstance(row, dict):
            continue
        page = row.get("page_no")
        if isinstance(page, str) and (m := re.fullmatch(r"\D{0,8}(\d{1,3})", page.strip())):
            page = int(m.group(1))
        if type(page) is int:
            found.append(row | {"page_no": page})
    return found


_LINK = re.compile(r"https?:|www\.|\.(?:com|net|org|vn|io)\b|[@\[\]]", re.IGNORECASE)


def suggestions(value) -> list[str]:
    """Up to three short questions to go on with; one that carries a link or a contact is dropped."""
    texts = [clean(q)[:160] for q in value if isinstance(q, str)] if isinstance(value, list) else []
    return [q for q in dict.fromkeys(texts) if q and not _LINK.search(Veil().mask(q))][:3]


# ------------------------------------------------------------------------------------------------------------- homework
# Written with diacritics and used in both forms: "tính hố móng", "thầy giải thấy" and "viết họ nghiệm" are not "tính hộ", "giải thay" and
# "viết hộ", which only a question typed without diacritics can leave open. The exercise itself has to be what is asked for: "viết giúp em
# tóm tắt bài 3" and "tính giúp em ví dụ ở bài 3" only say where to look.
_ME = r"(?:em|mình|tôi|tớ|tui|con|cháu)"
_EXAM = r"(?:đề (?:thi|kiểm tra)|bài (?:kiểm tra|thi))"
_WORK = rf"(?:(?:bài(?: tập)? (?:số )?\d+|bài tập|câu (?:số )?\d+|bt ?\d+|bài (?:nộp|lớn|luận)|{_EXAM})(?!\w)(?: này| trang \d+)?)"
_DO = r"(?<!\w)(?:làm|giải|viết|trả lời|tính|chứng minh)(?: (?:luôn|nhanh|hết|chi tiết))*"
_HELP = rf"(?:(?:hộ|giúp|giùm|dùm)(?: {_ME})?|thay {_ME})(?!\w)"
_RESULT = r"(?:đáp án|lời giải|đáp số)"
_GIVE_ME = rf"(?:(?:cho|gửi|đưa) (?:{_ME} xin|{_ME}|xin)|xin)"
_RULES = {
    "exercise": (rf"{_DO} {_HELP}(?: luôn)? {_WORK}|{_DO} {_WORK} (?:{_HELP}|cho {_ME} (?:với|nhé|nha|đi|luôn)(?!\w))"
                 rf"|(?<!\w)(?:{_GIVE_ME}(?: luôn)? (?:{_RESULT}|kết quả)|{_ME} (?:đang )?cần(?: luôn)? (?:đáp án|đáp số)) (?:của )?{_WORK}(?! (?:là|có|dùng|nằm|ở))"
                 rf"|(?<!\w){_RESULT} (?:của )?{_EXAM}(?! (?:có|gồm|nằm|ở))"),
    "result_only": (rf"(?<!\w)(?:(?:ghi|{_GIVE_ME})(?: mỗi)?|chỉ cần|cần mỗi) (?:{_RESULT}|kết quả|con số)(?: [^\s,.?!]+){{0,4}} (?:thôi|luôn|cuối cùng)(?!\w)"),
    "work": rf"(?<!\w){_WORK}",
    "to_hand_in": rf"{_DO} {_HELP}.*(?<!\w)(?:để(?: \w+){{0,3}} (?:chép|nộp)|chép vào)(?!\w)",
    "learning": (r"(?<!\w)(?:cách (?:làm|giải|tính)|hướng dẫn|gợi ý|gợi mở|hiểu|vì sao|tại sao|(?<!khỏi )(?<!không cần )giải thích|bắt đầu từ đâu|kiểm tra giúp|đúng chưa|đúng không"
                 r"|sai ở đâu|công thức nào|trang nào|ở đâu|từ đâu|nghĩa là|gạch đầu dòng|ý chính"
                 r"|có (?:ở |nằm )?trong (?:bài giảng|slide|tài liệu|học liệu)(?: \w+){0,2} không)(?!\w)"),
}
_MARKED, _BARE = ({name: re.compile(form(rule)) for name, rule in _RULES.items()} for form in (str, fold))


def asks_for_homework(question: str) -> bool:
    """The student wants an exercise done, not understood: "giải hộ em bài 3", "cho em đáp án câu 2", "làm giúp để em nộp". Asking how, why,
    where a solution stands, or whether one's own answer is right is learning. Only the plain cases are decided here, before a model is
    called; what is left open goes to the model, which has the same rule."""
    text = clean(question).casefold()
    is_ = {name: bool(rule.search(text)) for name, rule in (_BARE if text == fold(text) else _MARKED).items()}
    return is_["to_hand_in"] or (is_["exercise"] or is_["result_only"] and is_["work"]) and not is_["learning"]


# ---------------------------------------------------------------------------------------------------------------- pages
_PAGE_WORD = r"(?<!\w)(?:trang|slide|page|sl|tr\.)\s*"
_NUMBERS = re.compile(_PAGE_WORD + r"(?:so\s*)?(\d{1,3}(?:\s*(?:-|–|den|toi|,|va|;)\s*(?:trang\s*|slide\s*)?\d{1,3})*)(?![\w%])")
_WHERE = re.compile(_PAGE_WORD + r"(?:ngay\s*)?(truoc|sau|tiep theo|ke tiep|dau tien|dau|cuoi cung|cuoi)(?!\w)")
MAX_PAGES_ASKED = 6


def pages_named(text: str) -> list[int]:
    """The page numbers a text speaks of: "trang 4 đến 6" is 4, 5 and 6."""
    found = []
    for m in _NUMBERS.finditer(fold(text)):
        parts = re.split(r"(-|–|den|toi)", re.sub(r"trang|slide", "", m.group(1)))
        last = None
        for i in range(0, len(parts), 2):
            numbers = [int(n) for n in re.findall(r"\d+", parts[i])]
            if i and last is not None and numbers and last < numbers[0]:
                found += range(last + 1, min(numbers[0], last + MAX_PAGES_ASKED))
            found += numbers
            last = numbers[-1] if numbers else None
    return found


def pages_asked(question: str, current: int, count: int) -> list[int]:
    found = pages_named(question)
    for m in _WHERE.finditer(fold(question)):
        word = m.group(1)
        found.append(1 if word.startswith("dau") else count if word.startswith("cuoi") else current - 1 if word == "truoc" else current + 1)
    return [n for n in dict.fromkeys(found) if 1 <= n <= count][:MAX_PAGES_ASKED]


# ----------------------------------------------------------------------------------------------- the size of a request
CONTENT_CHUNK = 10_000   # the outbound policy takes at most 12,000 characters a message


def sent_bytes(value) -> int:
    """Bytes of `value` inside a request: a JSON text written into JSON, so quotes and backslashes are escaped twice."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return len(json.dumps(text, ensure_ascii=False).encode()) - 2


def messages(value) -> tuple[dict, ...]:
    content = json.dumps(value, ensure_ascii=False)
    return tuple({"role": "user", "content": content[i:i + CONTENT_CHUNK]} for i in range(0, len(content), CONTENT_CHUNK))
