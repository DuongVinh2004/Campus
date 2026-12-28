"""F5: procedure playbooks (data), field validation, verbatim check of model-extracted values, run state machine. Pure."""
from __future__ import annotations

import logging
import re
import tomllib
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

LOGGER = logging.getLogger("campus247.procedures")

STATES = ("STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED", "SUBMITTED", "CANCELLED", "EXPIRED")
TERMINAL = frozenset({"SUBMITTED", "CANCELLED", "EXPIRED"})
EDITABLE = frozenset({"STARTED", "COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED"})
TRANSITIONS = {
    "STARTED": {"COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "CANCELLED", "EXPIRED"},
    "COLLECTING": {"COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "CANCELLED", "EXPIRED"},
    "BLOCKED": {"COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "CANCELLED", "EXPIRED"},
    "READY_FOR_PREVIEW": {"COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED", "CANCELLED", "EXPIRED"},
    "PREVIEWED": {"COLLECTING", "BLOCKED", "READY_FOR_PREVIEW", "PREVIEWED", "SUBMITTED", "CANCELLED", "EXPIRED"},
    "SUBMITTED": set(), "CANCELLED": set(), "EXPIRED": set(),
}
FIELD_TYPES = frozenset({"string", "text", "integer", "enum", "date"})
OPS = {"in": lambda a, b: a in b, "=": lambda a, b: a == b, "!=": lambda a, b: a != b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}


class StateError(Exception):
    pass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str
    required: bool = False
    extract: bool = False
    pattern: str | None = None
    values: tuple[str, ...] = ()
    min: int | None = None
    max: int | None = None
    default: object = None
    # Deterministic extraction from the student's sentence (matched on the folded text, one capture group).
    extract_pattern: str | None = None
    hint: str | None = None  # an example of what to type, shown under the field and in a refusal
    only_if: dict | None = None  # {field, op, value}: asked, and sent, only when another answer calls for it
    value_labels: tuple[tuple[str, str], ...] = ()  # enum value -> words shown to people (the value itself stays the stored code)

    def shown(self, value) -> str:
        return dict(self.value_labels).get(str(value), str(value))


@dataclass(frozen=True)
class Check:
    id: str
    when: dict
    require: dict
    message: str
    source: dict


@dataclass(frozen=True)
class OtherSense:
    """The same words said of something else: "nghỉ học" of one missed session. True when one of `words` is there and none of `but_not`."""
    words: tuple[str, ...]
    but_not: tuple[str, ...]
    title: str  # where that is done instead
    href: str


@dataclass(frozen=True)
class Procedure:
    id: str
    version: int
    title: str
    service_kind: str
    description: str
    fields: tuple[Field, ...]
    checks: tuple[Check, ...] = ()
    sources: tuple[str, ...] = ()
    title_template: str = ""
    summary_fields: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()  # folded phrases that name this procedure (recognition)
    other_sense: "OtherSense | None" = None

    def field(self, key: str) -> Field | None:
        return next((f for f in self.fields if f.key == key), None)

    def catalog(self) -> dict:
        return {"id": self.id, "title": self.title, "description": self.description,
                "fields": [{"key": f.key, "label": f.label, "type": f.type, "required": f.required, "values": list(f.values), "min": f.min, "max": f.max,
                            "hint": f.hint, "value_labels": dict(f.value_labels), "only_if": f.only_if} for f in self.fields],
                "sources": list(self.sources)}


def load_procedures(directory: Path, *, service_kinds: set[str] | None = None, unit_text: Callable[[str], str | None] | None = None,
                    strict: bool = False) -> dict[str, Procedure]:
    """The playbooks to serve. A malformed file raises. A playbook whose citation does not match the index is left out and
    logged: a new release may reword a clause, which must not stop the API, and an unverifiable rule must not be served.
    `strict` raises for that too (tests, so that the file is corrected)."""
    out: dict[str, Procedure] = {}
    for path in sorted(Path(directory).glob("*.toml")):
        d = tomllib.loads(path.read_text(encoding="utf-8"))
        pid = d["id"]
        if pid in out:
            raise ValueError(f"duplicate procedure {pid}")
        if service_kinds is not None and d["service_kind"] not in service_kinds:
            raise ValueError(f"{pid}: unknown service_kind")
        fields = []
        for f in d.get("fields", []):
            if f["type"] not in FIELD_TYPES:
                raise ValueError(f"{pid}.{f['key']}: bad type")
            if f.get("pattern"):
                re.compile(f["pattern"])
            if f.get("extract_pattern") and re.compile(f["extract_pattern"]).groups != 1:
                raise ValueError(f"{pid}.{f['key']}: extract_pattern needs exactly one capture group")
            labels = f.get("value_labels", {})
            if set(labels) - set(f.get("values", ())):
                raise ValueError(f"{pid}.{f['key']}: value_labels name a value that is not in values")
            fields.append(Field(f["key"], f["label"], f["type"], f.get("required", False), f.get("extract", False), f.get("pattern"),
                tuple(f.get("values", ())), f.get("min"), f.get("max"), f.get("default"), f.get("extract_pattern"),
                f.get("hint"), f.get("only_if"), tuple(labels.items())))
        keys = [f.key for f in fields]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{pid}: duplicate field key")
        for only_if in (f.only_if for f in fields if f.only_if):
            if only_if["field"] not in keys or only_if["op"] not in OPS:
                raise ValueError(f"{pid}: only_if refers to an unknown field or operator")
        checks, stale = [], []
        for c in d.get("checks", []):
            if c["when"]["field"] not in keys or c["require"]["field"] not in keys or c["when"]["op"] not in OPS or c["require"]["op"] not in OPS:
                raise ValueError(f"{pid}.{c['id']}: check refers to an unknown field or operator")
            if unit_text is not None:
                text = unit_text(c["source"]["unit_id"])
                if text is None or " ".join(c["source"]["quote"].split()) not in " ".join(text.split()):
                    stale.append(f"{pid}.{c['id']}: quote is not verbatim in its unit {c['source']['unit_id']}")
            checks.append(Check(c["id"], c["when"], c["require"], c["message"], c["source"]))
        if unit_text is not None:
            for uid in d.get("sources", []):
                if unit_text(uid) is None:
                    stale.append(f"{pid}: unknown source unit {uid}")
        if stale:
            if strict:
                raise ValueError("; ".join(stale))
            LOGGER.error("procedure_disabled id=%s reason=%s", pid, "; ".join(stale))
            continue
        t, other = d.get("ticket", {}), d.get("other_sense")
        out[pid] = Procedure(pid, d["version"], d["title"], d["service_kind"], d.get("description", ""), tuple(fields), tuple(checks),
            tuple(d.get("sources", ())), t.get("title_template", d["title"]), tuple(t.get("summary_fields", keys)),
            tuple(_fold(k) for k in d.get("keywords", ())),
            OtherSense(tuple(_fold(w) for w in other["words"]), tuple(_fold(w) for w in other["but_not"]), other["title"], other["href"]) if other else None)
    return out


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").split())


def _fold_map(text: str) -> tuple[str, list[int]]:
    """_fold(text) plus, for each folded character, the index of the original character it came from."""
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        if ch.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                index.append(i)
            continue
        for c in unicodedata.normalize("NFD", ch.casefold()).replace("đ", "d"):
            if unicodedata.category(c) != "Mn":
                out.append(c)
                index.append(i)
    while out and out[-1] == " ":
        out.pop()
        index.pop()
    return "".join(out), index


def _has(folded: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", folded) is not None


def said_of_something_else(proc: "Procedure", text: str) -> bool:
    """The sentence has a phrase of this procedure, in its other sense."""
    folded, other = _fold(text), proc.other_sense
    return (other is not None and any(_has(folded, k) for k in proc.keywords) and any(_has(folded, w) for w in other.words)
            and not any(_has(folded, w) for w in other.but_not))


def recognise(procedures: dict[str, "Procedure"], text: str) -> list[tuple[int, "Procedure"]]:
    """Procedures named by the sentence, best first: (number of its keyword phrases found, procedure)."""
    folded = _fold(text)
    scored = [(sum(1 for k in p.keywords if _has(folded, k)), p) for p in procedures.values() if not said_of_something_else(p, text)]
    return sorted([(n, p) for n, p in scored if n], key=lambda t: (-t[0], t[1].id))


def extract_candidates(text: str, proc: "Procedure") -> dict[str, str]:
    """Values a playbook lets code take from the sentence, as written there. A field whose matches disagree is left out."""
    folded, index = _fold_map(text)
    found: dict[str, str] = {}
    for f in proc.fields:
        if not f.extract:
            continue
        values: set[str] = set()
        if f.type == "enum":
            values = {v for v in f.values if _fold(v) and _has(folded, _fold(v))}
        elif f.extract_pattern:
            for m in re.finditer(f.extract_pattern, folded):
                values.add(text[index[m.start(1)]:index[m.end(1) - 1] + 1])
        elif f.pattern:
            values = {m.group(0) for m in re.finditer(f.pattern.strip("^$").join(["(?<![A-Za-z0-9])", "(?![A-Za-z0-9])"]), text)}
        if len({_fold(v) for v in values}) == 1:
            found[f.key] = sorted(values)[0]
    return found


def validate_field(f: Field, raw) -> tuple[object, str | None]:
    """-> (clean value, error code or None)."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "REQUIRED" if f.required else None
    if f.type == "integer":
        if isinstance(raw, bool) or not isinstance(raw, (int, str)):
            return None, "TYPE_MISMATCH"
        try:
            v = int(raw)
        except ValueError:
            return None, "TYPE_MISMATCH"
        if (f.min is not None and v < f.min) or (f.max is not None and v > f.max):
            return None, "OUT_OF_RANGE"
        return v, None
    if not isinstance(raw, str):
        return None, "TYPE_MISMATCH"
    v = raw.strip()
    if f.type == "enum":
        return (v, None) if v in f.values else (None, "NOT_IN_VALUES")
    if f.type == "date":
        try:
            date.fromisoformat(v)
        except ValueError:
            return None, "BAD_DATE"
        return v, None
    if f.min is not None and len(v) < f.min:
        return None, "TOO_SHORT"
    if f.max is not None and len(v) > f.max:
        return None, "TOO_LONG"
    if f.pattern and not re.fullmatch(f.pattern, v):
        return None, "BAD_FORMAT"
    return v, None


def validate_fields(proc: Procedure, raw: dict) -> tuple[dict, list[dict]]:
    clean, errors = {}, []
    for key in raw:
        if proc.field(key) is None:
            errors.append({"field": key, "code": "UNKNOWN_FIELD"})
    for f in proc.fields:
        if f.key in raw:
            v, err = validate_field(f, raw[f.key])
            if err:
                errors.append({"field": f.key, "code": err})
            elif v is not None:
                clean[f.key] = v
    return clean, errors


def asked(f: Field, values: dict) -> bool:
    return f.only_if is None or (f.only_if["field"] in values and OPS[f.only_if["op"]](values[f.only_if["field"]], f.only_if["value"]))


def missing_required(proc: Procedure, values: dict) -> list[str]:
    return [f.key for f in proc.fields if f.required and asked(f, values) and f.key not in values and f.default is None]


def with_defaults(proc: Procedure, values: dict) -> dict:
    return {**{f.key: f.default for f in proc.fields if f.default is not None}, **values}


def run_checks(proc: Procedure, values: dict) -> list[dict]:
    """A check blocks only when its condition is known to hold and the requirement is known to fail; unknown means ask, never guess."""
    blocked = []
    for c in proc.checks:
        w, r = c.when, c.require
        if w["field"] not in values or r["field"] not in values or ((f := proc.field(r["field"])) is not None and not asked(f, values)):
            continue
        if OPS[w["op"]](values[w["field"]], w["value"]) and not OPS[r["op"]](values[r["field"]], r["value"]):
            blocked.append({"check": c.id, "message": c.message, "source": c.source})
    return blocked


def verbatim_extraction(text: str, proposed: dict, proc: Procedure) -> tuple[dict, list[dict]]:
    """Keep only extractable fields whose value appears verbatim (after folding) in the student's sentence; others are dropped."""
    folded = _fold(text)
    kept, dropped = {}, []
    for key, value in proposed.items():
        f = proc.field(key)
        if f is None or not f.extract:
            dropped.append({"field": key, "code": "NOT_EXTRACTABLE"})
            continue
        if not isinstance(value, str) or not value.strip() or _fold(value) not in folded:
            dropped.append({"field": key, "code": "NOT_IN_TEXT"})
            continue
        v, err = validate_field(f, value)
        if err:
            dropped.append({"field": key, "code": err})
        else:
            start = folded.find(_fold(value))
            kept[key] = {"value": v, "span": [start, start + len(_fold(value))]}
    return kept, dropped


def advance(state: str, target: str) -> str:
    if target not in TRANSITIONS.get(state, set()):
        raise StateError(f"{state} -> {target}")
    return target


def decide_state(proc: Procedure, values: dict) -> tuple[str, list[dict]]:
    """Where a run stands for the given field values: BLOCKED / COLLECTING / READY_FOR_PREVIEW."""
    blocked = run_checks(proc, values)
    if blocked:
        return "BLOCKED", blocked
    return ("COLLECTING" if missing_required(proc, with_defaults(proc, values)) else "READY_FOR_PREVIEW"), []


def render_ticket(proc: Procedure, values: dict) -> dict:
    vals = {k: v for k, v in with_defaults(proc, values).items() if (f := proc.field(k)) is None or asked(f, values)}
    # People read the title and summary: enum codes appear in words; `fields` keeps the stored values.
    safe = {k: (proc.field(k).shown(v) if proc.field(k) else str(v)) for k, v in vals.items()}
    title = proc.title_template.format_map(_Safe(safe))[:150]
    lines = [f"{proc.field(k).label}: {safe[k]}" for k in proc.summary_fields if k in vals and proc.field(k)]
    summary = "\n".join(lines) or proc.title
    if len(summary) < 10:
        summary = summary + " — " + proc.title
    return {"service_kind": proc.service_kind, "title": title, "summary": summary[:4000], "fields": {k: str(v)[:500] for k, v in vals.items()}}


class _Safe(dict):
    def __missing__(self, key):
        return ""
