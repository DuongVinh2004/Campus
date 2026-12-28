"""Checks the Markdown sources: labels, citations, section and appendix numbers, typography. Usage, from docs/thesis: python -X utf8 tools/lint_src.py"""
import collections
import json
import re
from pathlib import Path

SRC = Path("src")
parts = json.loads((SRC / "meta.json").read_text(encoding="utf8"))["parts"]
ORDER = [name for group in ("summary", "front", "main", "appendix") for name in parts[group]]
TEXT = {name: (SRC / name).read_text(encoding="utf8") for name in ORDER}
ALL = "\n".join(TEXT.values())
PROSE = {name: re.sub(r"```.*?```", "", text, flags=re.S) for name, text in TEXT.items()}

LABEL = r"(?:tbl|fig|eq|lst|code):[\w-]+"
defined = re.findall(rf"\{{#({LABEL})", ALL)
used = re.findall(rf"@({LABEL})", ALL)
place = {d: ALL.index("{#" + d) for d in defined}
print("labels", len(defined), "twice", [k for k, v in collections.Counter(defined).items() if v > 1], "never mentioned", [d for d in defined if d not in used],
      "undefined", sorted(set(used) - set(defined)), "mentioned only after it appears", [d for d in defined if d in used and ALL.index("@" + d) > place[d]])

refs = json.loads((SRC / "refs.json").read_text(encoding="utf8"))
keys = set(refs) if isinstance(refs, dict) else {r["key"] for r in refs}
cited = {k.strip().lstrip("@") for group in re.findall(r"\[(@[^\]]+)\]", ALL) for k in group.split(";")}
print("references", len(keys), "not cited", sorted(keys - cited), "unknown", sorted(cited - keys))

heads = set(re.findall(r"^#+ (?:PHỤ LỤC |CHƯƠNG )?([0-9A-Z]+(?:\.[0-9]+)*)[ .]", ALL, flags=re.M))
for name, text in PROSE.items():
    for m in re.finditer(r"[Mm]ục ((?:\d+\.\d+(?:\.\d+)?)(?:(?:, | và | đến | tới mục |–)\d+\.\d+(?:\.\d+)?)*)|Phụ lục ([A-Z])\b", text):
        for number in re.findall(r"\d+\.\d+(?:\.\d+)?", m.group(1) or "") + ([m.group(2)] if m.group(2) else []):
            if number not in heads:
                print("no such section", name, number, repr(text[max(0, m.start() - 50):m.end() + 30]))
    for pattern, what in ((r"(?<=[^\s|])[^\S\n]{2,}(?=[^\s|])", "double space"), (r" [,.;:!?](?=\s)", "space before a mark"), (r"\(\s|\s\)", "space inside brackets"), (r"[“”]", "curly quote"),
                          (r"\d+\.\d+%", "decimal point"), (r"TODO|XXX|\?\?\?|@@", "left over")):
        for m in re.finditer(pattern, text):
            print(what, name, repr(text[max(0, m.start() - 30):m.end() + 30]))
