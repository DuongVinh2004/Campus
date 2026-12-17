"""Strict Vietnamese text audit for every user-visible string of Campus 24/7.

Sources: web strings extracted by extract_ui_strings.mjs (JSON lines), Python string literals of the API
(services/api/src, docstrings excluded) and, optionally, rendered page text captured by the UI crawler.

Checks (each finding keeps file:line or page):
  * syllable spelling: every word carrying Vietnamese letters is decomposed into onset + rhyme + tone and checked
    against the closed set of Vietnamese rhymes and the c/k, g/gh, ng/ngh, q+u spelling rules; stop-final rhymes
    (p, t, c, ch) accept only the sac/nang tones; more than one tone mark is an error;
  * Unicode: text that is not NFC (decomposed marks render badly in some fonts);
  * tone placement style (hòa/hoà, thủy/thuỷ) mixed across the product;
  * punctuation spacing ("a ,b", "a,b"), "..." vs "…";
  * ASCII words that are not Vietnamese syllables (English or abbreviations left in the UI) with frequencies;
  * terminology variants for the same concept.

Usage: python vi_text_audit.py --web strings.jsonl --api-root services/api/src [--pages crawl.json ...] --out DIR
"""

from __future__ import annotations

import argparse
import ast
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

TONES = {"̀": "huyen", "́": "sac", "̉": "hoi", "̃": "nga", "̣": "nang"}
VI_LETTERS = "a-zA-ZàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđĐÀ-ỹ"
WORD_RE = re.compile(r"[A-Za-zÀ-ɏḀ-ỿ]+")
VI_MARK_RE = re.compile(r"[À-ÃÈ-ÊÌÍÒ-ÕÙÚÝà-ãè-êìíò-õùúýĂăĐđĨĩŨũƠơƯưẠ-ỹ]")

ONSETS = ["ngh", "ng", "nh", "ch", "gh", "gi", "kh", "ph", "th", "tr", "qu", "b", "c", "d", "đ", "g", "h", "k", "l", "m", "n", "p", "q", "r", "s", "t", "v", "x", ""]

RHYMES = set("""
a ai ao au ay am an ang anh ap at ac ach
ăm ăn ăng ăp ăt ăc
âm ân âng âp ât âc âu ây
e eo em en eng ep et ec
ê êu êm ên ênh êp êt êch
i ia iu im in inh ip it ich iêu iêm iên iêng iêp iêt iêc
o oi om on ong op ot oc oa oai oao oay oam oan oang oanh oap oat oac oach oăm oăn oăng oăt oăc oe oeo oen oet ooc oong
ô ôi ôm ôn ông ôp ôt ôc
ơ ơi ơm ơn ơp ơt
u ua uai uay uan uang uanh uat uac uach uăm uăn uăng uăt uăc uâ uân uâng uât uây uê uênh uêch ue ueo uen uet ui um un ung up ut uc
uy uya uyu uych uynh uyt uyên uyêt uyn uôi uôm uôn uông uôt uôc uơ uơn
ư ưa ưi ưu ưm ưn ưng ưt ưc ươ ươi ươu ươm ươn ương ươp ươt ươc
y yêu yêm yên yêt yêng
""".split())
STOP_FINAL = ("p", "t", "c", "ch")
FRONT = ("i", "e", "ê", "y")

# Loanwords and proper nouns accepted in the product (checked by hand when the list was built).
ACCEPTED_FOREIGN = set("""
email pdf huce sla ai faq otp url id ok wifi web app online offline chatbot oidc sso api csv json docx pptx xlsx png jpg jpeg
zalo google microsoft teams zoom moodle pwa http https www vn edu ctsv k66 k67 k68 k69 k70 cntt it
""".split())


def split_tone(word: str) -> tuple[str, list[tuple[str, int]]]:
    """Return the toneless lowercase word (with ă â ê ô ơ ư đ kept) and the tones with the vowel index they sit on."""
    decomposed = unicodedata.normalize("NFD", word.lower())
    base_chars: list[str] = []
    tones: list[tuple[str, int]] = []
    for ch in decomposed:
        if ch in TONES:
            tones.append((TONES[ch], len(base_chars) - 1))
        elif unicodedata.combining(ch):
            if base_chars:
                base_chars[-1] = unicodedata.normalize("NFC", base_chars[-1] + ch)
        else:
            base_chars.append(ch)
    return "".join(base_chars), tones


def valid_rhyme_for(onset: str, rhyme: str) -> bool:
    if rhyme not in RHYMES:
        return False
    first = rhyme[:1]
    if onset == "c" and first in FRONT:
        return False
    if onset == "k" and first not in FRONT:
        return False
    if onset in ("gh", "ngh") and first not in ("i", "e", "ê"):
        return False
    if onset in ("g", "ng") and first in ("i", "e", "ê"):
        return False
    if onset == "q" and first != "u":
        return False
    if onset == "qu" and first == "u":
        return False
    return True


def syllable_ok(word: str) -> tuple[bool, str]:
    base, tones = split_tone(word)
    if len(tones) > 1:
        return False, "nhiều dấu thanh"
    tone = tones[0][0] if tones else "ngang"
    for onset in ONSETS:
        if not base.startswith(onset):
            continue
        rest = base[len(onset):]
        candidates = [rest]
        if onset == "gi":
            candidates.append("i" + rest)
        if onset == "qu":
            candidates.append("u" + rest)
        for rhyme in candidates:
            if rhyme and valid_rhyme_for(onset if not (onset == "qu" and rhyme.startswith("u")) else "q", rhyme):
                if rhyme.endswith(STOP_FINAL) and tone not in ("sac", "nang"):
                    return False, f"vần tắc '{rhyme}' chỉ nhận dấu sắc/nặng"
                return True, ""
    return False, "không phải âm tiết tiếng Việt hợp lệ"


def tone_style(word: str) -> str | None:
    """Old style (hòa, thủy) vs new style (hoà, thuỷ) for open oa/oe/uy rhymes."""
    base, tones = split_tone(word)
    if not tones:
        return None
    pos = tones[0][1]
    for pair in ("oa", "oe", "uy"):
        idx = base.find(pair)
        if idx >= 0 and idx + 2 == len(base) and not (pair == "uy" and base.startswith("qu")):
            return "old" if pos == idx else "new" if pos == idx + 1 else None
    return None


TERM_GROUPS = {
    "hồ sơ / yêu cầu / ticket": [r"\bhồ sơ\b", r"\bticket\b", r"\bphiếu yêu cầu\b"],
    "đăng nhập / login": [r"\bđăng nhập\b", r"\blogin\b", r"\bsign in\b"],
    "đăng xuất / logout": [r"\bđăng xuất\b", r"\blogout\b", r"\bthoát\b"],
    "email / e-mail / thư điện tử": [r"\bemail\b", r"\be-mail\b", r"\bthư điện tử\b"],
    "cán bộ / nhân viên": [r"\bcán bộ\b", r"\bnhân viên\b"],
    "giảng viên / giáo viên": [r"\bgiảng viên\b", r"\bgiáo viên\b"],
    "thời khóa biểu / lịch học": [r"\bthời khóa biểu\b", r"\bthời khoá biểu\b", r"\blịch học\b"],
    "trợ lý / chatbot / trợ lí": [r"\btrợ lý\b", r"\btrợ lí\b", r"\bchatbot\b"],
    "học liệu / tài liệu học tập": [r"\bhọc liệu\b", r"\btài liệu học tập\b"],
    "xưng hô: bạn / em / anh chị": [r"\bbạn\b", r"\bem\b", r"\banh/chị\b", r"\banh chị\b"],
    "kỳ / kì": [r"\bkỳ\b", r"\bkì\b"],
    "lý / lí": [r"\blý\b", r"\blí\b"],
    "quy / qui": [r"\bquy\b", r"\bqui\b"],
}


def iter_web(path: Path):
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        yield {"source": "web", "where": f"{row['file']}:{row['line']}", "kind": row["kind"], "attr": row.get("attr"), "text": row["text"]}


def iter_api(root: Path):
    for file in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    docstrings.add(id(first.value))
        rel = file.as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                if VI_MARK_RE.search(node.value):
                    yield {"source": "api", "where": f"{rel}:{node.lineno}", "kind": "literal", "attr": None, "text": node.value}


def iter_pages(paths: list[Path]):
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        role = path.stem
        # ui_strict_crawl.mjs writes {"username", "pages": [...]}, one record per page and mode; the Vietnamese
        # text is the same in every Vietnamese mode, so only desktop-light is read (desktop-en is not Vietnamese).
        pages = data["pages"] if isinstance(data, dict) else data
        for page in pages:
            if page.get("mode", "desktop-light") != "desktop-light" or page.get("status", 200) != 200:
                continue
            text = page.get("text") or ""
            for i, line in enumerate(text.splitlines()):
                if line.strip():
                    yield {"source": "page", "where": f"{role}{page.get('path')}#{i + 1}", "kind": "rendered", "attr": None, "text": line.strip()}
            for control in page.get("controls") or []:
                if control.get("name"):
                    yield {"source": "page", "where": f"{role}{page.get('path')}#control", "kind": "control", "attr": control.get("tag"), "text": control["name"]}


UI_ATTRS = {"aria-label", "title", "placeholder", "alt", "label", "description", "aria-description", "helperText", "emptyText"}


def is_user_text(item) -> bool:
    text = item["text"]
    if item["source"] == "page":
        return True
    if VI_MARK_RE.search(text):
        return True
    if item["kind"] == "jsx" and re.search(r"[A-Za-z]{3,}", text):
        return True
    if item["kind"] == "attr" and item["attr"] in UI_ATTRS and re.search(r"[A-Za-z]{2,}", text):
        return True
    return False


def audit(items):
    findings = collections.defaultdict(list)
    foreign = collections.Counter()
    foreign_where = collections.defaultdict(list)
    styles = collections.defaultdict(lambda: collections.defaultdict(list))
    terms = {group: collections.Counter() for group in TERM_GROUPS}
    term_where = collections.defaultdict(list)
    total_words = 0
    checked = 0
    seen = set()
    for item in items:
        if not is_user_text(item):
            continue
        text = item["text"]
        key = (item["source"], item["where"], text)
        if key in seen:
            continue
        seen.add(key)
        checked += 1
        if unicodedata.normalize("NFC", text) != text:
            findings["unicode_not_nfc"].append({**item})
        is_code_like = bool(re.fullmatch(r"[\w./:#?=&%-]+", text)) and not VI_MARK_RE.search(text)
        if is_code_like and item["source"] != "page":
            continue
        clean = re.sub(r"https?://\S+|\{…\}|\{[^}]*\}|`[^`]*`|\b[\w.-]+@[\w.-]+\b|/[\w/.-]+", " ", text)
        for match in WORD_RE.finditer(clean):
            word = match.group(0)
            total_words += 1
            has_vi = bool(VI_MARK_RE.search(word))
            lower = word.lower()
            if has_vi and (len(word) == 1 or (word.isupper() and len(word) <= 6)):
                continue  # currency sign "đ" and abbreviations such as VNĐ, QĐ, ĐHQG
            if has_vi:
                ok, why = syllable_ok(word)
                if not ok:
                    findings["spelling"].append({**item, "word": word, "why": why})
                style = tone_style(word)
                if style:
                    styles[split_tone(word)[0]][style].append(item["where"])
            else:
                if len(word) == 1:
                    continue
                ok, _ = syllable_ok(word)
                if not ok and lower not in ACCEPTED_FOREIGN and not word.isupper():
                    foreign[lower] += 1
                    if len(foreign_where[lower]) < 4:
                        foreign_where[lower].append(f"{item['where']} «{text[:70]}»")
        if re.search(r"\s[,.;:!?](\s|$)", text) and item["source"] != "api":
            findings["space_before_punct"].append({**item})
        if re.search(r"[" + VI_LETTERS + r"][,;:][" + VI_LETTERS + r"]", text) and not re.search(r"https?:|\d[,.:]\d", text):
            findings["missing_space_after_punct"].append({**item})
        if "..." in text:
            findings["three_dots"].append({**item})
        if re.search(r"\s{2,}", item["text"]) and item["source"] == "api":
            findings["double_space"].append({**item})
        lowered = text.lower()
        for group, patterns in TERM_GROUPS.items():
            for pattern in patterns:
                hits = len(re.findall(pattern, lowered))
                if hits:
                    terms[group][pattern.replace("\\b", "")] += hits
                    if len(term_where[(group, pattern)]) < 3:
                        term_where[(group, pattern)].append(item["where"])
    mixed_styles = {w: {k: len(v) for k, v in s.items()} for w, s in styles.items() if len(s) > 1}
    style_totals = collections.Counter()
    for s in styles.values():
        for k, v in s.items():
            style_totals[k] += len(v)
    return {
        "strings_checked": checked,
        "words_checked": total_words,
        "findings": {k: v for k, v in findings.items()},
        "foreign_words": [{"word": w, "count": c, "examples": foreign_where[w]} for w, c in foreign.most_common()],
        "tone_style_totals": dict(style_totals),
        "tone_style_mixed_words": mixed_styles,
        "tone_style_examples": {w: {k: v[:3] for k, v in s.items()} for w, s in styles.items() if len(s) > 1},
        "terms": {g: dict(c) for g, c in terms.items() if c},
        "term_examples": {f"{g} :: {p}": w for (g, p), w in term_where.items()},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", type=Path)
    parser.add_argument("--api-root", type=Path)
    parser.add_argument("--pages", type=Path, nargs="*", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    items = []
    if args.web:
        items.extend(iter_web(args.web))
    if args.api_root:
        items.extend(iter_api(args.api_root))
    if args.pages:
        items.extend(iter_pages(args.pages))
    report = audit(items)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "vi_text_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {
        "strings_checked": report["strings_checked"],
        "words_checked": report["words_checked"],
        **{k: len(v) for k, v in report["findings"].items()},
        "foreign_distinct": len(report["foreign_words"]),
        "tone_style_totals": report["tone_style_totals"],
        "tone_style_mixed_words": len(report["tone_style_mixed_words"]),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
