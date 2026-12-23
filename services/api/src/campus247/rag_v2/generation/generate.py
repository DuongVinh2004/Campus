"""Generate a bounded draft with references resolved to stable local unit IDs."""
from __future__ import annotations

import asyncio
import json
from hashlib import sha256
import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass

from campus247.ports.llm import LlmGateway, LlmRequest
from campus247.rag_v2.generation import packing
from campus247.rag_v2.generation.contacts import contact_map, redact, restore
from campus247.rag_v2.generation.json_output import readable_members, response_object
from campus247.rag_v2.generation.prompt import STATEMENTS_SCHEMA, instructions_for
from campus247.rag_v2.types import Statement, Understanding, Unit
from campus247.rag_v2.ingest.units import heading_text
from campus247.rag_v2.understanding.normalize import fold


DECISIONS = frozenset({"answer", "clarify", "no_source", "out_of_scope"})
SLOT_LABELS = {
    "cohort": "khóa tuyển sinh", "academic_year": "năm học",
    "program": "ngành hoặc chương trình đào tạo", "training_system": "hệ đào tạo",
    "document": "văn bản hoặc quyết định", "semester": "học kỳ", "audience": "đối tượng áp dụng",
}


@dataclass(frozen=True)
class Draft:
    """What the model proposed: how to treat the question, and statements bound to unit IDs."""
    statements: tuple[Statement, ...] = ()
    decision: str = "answer"
    clarify_question: str = ""
    missing_slots: tuple[str, ...] = ()
    malformed: bool = False      # the model output could not be parsed into the statement schema
    facets: tuple[tuple[str, str], ...] = ()   # (id, ask): the distinct things the question asks, in its own words
    statement_facets: tuple[str, ...] = ()     # facet id per statement ("" when unassigned)
    # Plan 6.4.3: at most one proposed conclusion for the asker's case (unchecked). Without unit ids when the model wrote it as
    # plain text: the service then binds it to the sources of the accepted statements.
    conclusions: tuple[Statement, ...] = ()


async def generate_statements(
    gateway: LlmGateway, question: str, understanding: Understanding, units: Sequence[Unit],
    *, deadline_ms: int, max_output_tokens: int,
) -> list[Statement]:
    return list((await generate_draft(gateway, question, understanding, units, deadline_ms=deadline_ms,
                                      max_output_tokens=max_output_tokens)).statements)


def clarification_question(slots) -> str:
    labels = [SLOT_LABELS[slot] for slot in slots if slot in SLOT_LABELS]
    return ("Bạn cho biết " + " và ".join(labels) + " để mình tra đúng nguồn nhé?" if labels
            else "Bạn có thể nói rõ hơn bạn đang hỏi về nội dung nào không?")


def debug_capture(name, metadata, *, content=None):
    """Operational capture has no display text; raw synthetic content is a separate opt-in."""
    directory = os.environ.get("CAMPUS247_RAG_V2_DEBUG_DIR")
    if not directory:
        return
    payload = dict(metadata)
    if content is not None and os.environ.get("CAMPUS247_RAG_V2_DEBUG_CONTENT") == "synthetic":
        payload["content"] = content
    try:
        import pathlib
        with (pathlib.Path(directory) / (name + ".jsonl")).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _facets(raw, question):
    """Facets are the user's own words: an ``ask`` that is not in the question is dropped, so the
    server can show it back safely. A single facet is the whole question and adds nothing."""
    if not isinstance(raw, list):
        return ()
    folded, seen, result = fold(question), set(), []
    for item in raw[:8]:
        if not isinstance(item, dict):
            continue
        facet_id, ask = item.get("id"), item.get("ask")
        if (isinstance(facet_id, str) and isinstance(ask, str) and facet_id and facet_id not in seen
                and 2 <= len(ask.strip()) <= 80 and fold(ask.strip()) in folded):
            seen.add(facet_id)
            result.append((facet_id, " ".join(ask.split())))
    return tuple(result) if len(result) >= 2 else ()


_LABEL_RUN = r"\[?\bU\d{1,2}\b\]?(?:(?:\s*,|\s+và)?\s*\[?\bU\d{1,2}\b\]?)*"
_LED_LABELS = re.compile(rf"(?<!\w)(nguồn|theo|tại|trong)\s+{_LABEL_RUN}", re.IGNORECASE)
_LABELS = re.compile(rf"\s*{_LABEL_RUN}")


def _without_labels(text: str, cited: Sequence[Unit]) -> str:
    """A sentence without the labels its sources carry in the request ("Theo nguồn [U1], …", "… theo quy định tại [U2]."): no source
    prints them, so the sentence was refused for a code that is not in its source. A code of that shape the source does print stays."""
    if any(re.search(r"(?<!\w)U\d{1,2}(?!\w)", unit.text) for unit in cited):
        return text
    return _LABELS.sub("", _LED_LABELS.sub(lambda m: m[1] + (" dẫn" if m[1].lower() == "nguồn" else " nguồn dẫn"), text)).strip()
PROVIDER_INPUT_BUDGET_BYTES = 27_800   # the gateway's bound is 28,000
# What it counts beside the instructions and the content: the model settings and its own allowance of 512 bytes. The output schema is not
# sent (the instructions describe the reply); counting it, and a guess for the escapes, left 2,000 bytes of every request unused.
_FIXED_REQUEST_BYTES = 512 + 300
_CONTENT_CHUNK = 10_000


def _sent_bytes(content: str) -> int:
    """The size of the content inside the request: it is a JSON text written into JSON, so quotes and line breaks are escaped twice."""
    return _text_bytes(content) + 40 * (len(content) // _CONTENT_CHUNK + 1)


def _text_bytes(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False).encode())


def _scope(unit: Unit) -> dict:
    """The scope a source states; nothing for one that states none."""
    stated = {"cohorts": unit.scope.cohorts, "programs": unit.scope.programs, "academic_years": unit.scope.academic_years}
    stated = {name: values for name, values in stated.items() if values}
    return {"scope": stated} if stated else {}


def _drop_index(selected: Sequence[Unit], scope_names: Sequence[str]) -> int:
    """Which source to leave out when the request is too large: the lowest-ranked one, but not before the lowest-ranked one that does
    not carry a name the question uses (a major, a programme). A source that names it is the one the answer is about, even when
    general documents rank above it (a K71 curriculum table behind two general handbook pages)."""
    names = [fold(name) for name in scope_names if name]
    if names:
        for index in range(len(selected) - 1, 0, -1):
            text = fold(selected[index].text + " " + selected[index].doc_title)
            if not any(name in text for name in names):
                return index
    return len(selected) - 1


async def generate_draft(
    gateway: LlmGateway, question: str, understanding: Understanding, units: Sequence[Unit],
    *, deadline_ms: int, max_output_tokens: int, focus: Sequence[str] = (), relaxed: bool = False,
    repair: bool = False, scope_names: Sequence[str] = (), subject_named: bool = False,
    entity_terms: Sequence[str] = (), allow_conclusion: bool = False, typed: str | None = None,
) -> Draft:
    selected = list(units[:packing.MAX_SOURCES])
    if not selected:
        return Draft()
    while True:
        markers = contact_map(selected)
        labels = {f"U{i}": unit for i, unit in enumerate(selected, 1)}
        evidence = [{"label": f"[{label}]", "text": redact(unit.text, markers),
                     **({"heading": redact(heading, markers)} if (heading := heading_text(unit)) else {}), **_scope(unit)}
                    for label, unit in labels.items()]
        body = {"question": question, **({"as_typed": typed} if typed else {}), "question_type": understanding.question_type,
                "sources": evidence}
        if relaxed:
            # No source applies to the exact year or cohort asked; these are the nearest ones. The server states the
            # difference itself, so the model only has to keep each source's own scope in its statements.
            body["scope_relaxed"] = True
        if scope_names:
            # Names the question uses as a qualifier (a major, a programme). Data, not instructions: the prompt says what to do when
            # a source is not written along that name.
            body["scope_names"] = list(scope_names)
        if subject_named:
            # The previous reply asked back without naming a missing part, but the question names its subject.
            body["subject_named"] = True
        if entity_terms:
            # The previous reply said no source, but these words of the question (few documents use them) are in the sources.
            body["named_in_sources"] = list(entity_terms)
        if allow_conclusion:
            # Plan 6.4.3: the server will check a proposed conclusion separately before showing it.
            body["allow_conclusion"] = True
        if repair:
            # The previous reply was cut off or had no statement list; the same call would repeat it.
            body["format_reminder"] = True
        if focus:
            # Parts of the question (its own words) that an earlier answer left uncovered; data, not instructions.
            body["missing_parts"] = list(focus)
        content = json.dumps(body, ensure_ascii=False)
        # Known source contacts are minimized everywhere in the model view. Other
        # user identifiers remain subject to the unmodified outbound policy.
        content = redact(content, markers)
        instructions = instructions_for(body)
        # The provider gateway refuses a request above 28,000 input bytes, which failed the whole turn for questions
        # whose twelve sources are large tables. Leave out the lowest-ranked sources until the request fits.
        size = _sent_bytes(content) + _text_bytes(instructions) + _FIXED_REQUEST_BYTES
        if size <= PROVIDER_INPUT_BUDGET_BYTES or len(selected) <= 1:
            break
        del selected[_drop_index(selected, scope_names)]
    if len(content) > 90_000:
        raise ValueError("rag_v2 prompt exceeds bound")
    request = LlmRequest(
        request_id="rag_v2_generation", route_id="grounded_faq", model_profile="grounded_faq",
        system_instructions=instructions,
        input_items=tuple({"role": "user", "content": content[i:i + _CONTENT_CHUNK]}
                          for i in range(0, len(content), _CONTENT_CHUNK)),
        output_schema=STATEMENTS_SCHEMA, deadline_ms=deadline_ms,
        max_output_tokens=max_output_tokens,
    )
    async with asyncio.timeout(deadline_ms / 1000):
        response = await gateway.generate(request)
    value = response_object(response)
    if not value or not {"decision", "statements"} & value.keys():   # no object, or one from inside a broken reply
        members, broken = readable_members(response)
        if isinstance(members.get("statements"), list) and broken != "statements":
            value = members
            logging.getLogger("campus247.rag_v2").warning("rag_v2_gen salvaged broken=%s", broken if broken == "conclusions" else "other")
    output = json.dumps(value, ensure_ascii=False)
    debug_capture("generation", {"request_id": "rag_v2_generation",
        "question_sha": sha256(question.encode()).hexdigest(), "question_length": len(question),
        "source_count": len(selected), "content_sha": sha256(content.encode()).hexdigest(),
        "content_length": len(content), "output_sha": sha256(output.encode()).hexdigest(),
        "output_length": len(output)}, content={"input": content, "output": output})
    decision = value.get("decision") if value else None
    if decision not in DECISIONS:
        decision = "answer"      # older or malformed output: the statements are verified exactly as before
    if decision != "answer":
        logging.getLogger("campus247.rag_v2").warning("rag_v2_gen decision=%s", decision)
        proposed = value.get("missing_slots")
        slots = tuple(dict.fromkeys(s for s in proposed if isinstance(s, str) and s in SLOT_LABELS)) if isinstance(proposed, list) else ()
        return Draft((), decision, clarification_question(slots), slots)
    rows = value.get("statements") if value else None
    drops = {"parsed": value is not None, "status": str(getattr(response, "status", "?")),
             "finish": str(getattr(response, "finish_reason", "?")), "rows": 0,
             "shape": 0, "ref": 0, "contact": 0}
    if not isinstance(rows, list):
        logging.getLogger("campus247.rag_v2").warning("rag_v2_gen %s", json.dumps(drops))
        return Draft(malformed=True)
    drops["rows"] = len(rows)
    facets = _facets(value.get("facets"), question)
    facet_ids = {facet_id for facet_id, _ in facets}
    result, assigned = [], []
    for row in rows[:32]:
        if not isinstance(row, dict):
            drops["shape"] += 1
            continue
        text, refs = row.get("text"), row.get("unit_ids")
        if (not isinstance(text, str) or not text.strip() or len(text) > 8_000
                or not isinstance(refs, list) or not 1 <= len(refs) <= 12):
            drops["shape"] += 1
            continue
        if any(not isinstance(ref, str) or ref not in labels for ref in refs):
            drops["ref"] += 1
            continue
        cited = [labels[ref] for ref in refs]
        text = _without_labels(text, cited)
        # Unknown or cross-source contact labels cannot become display text.
        if restore(text, cited) is None:
            drops["contact"] += 1
            continue
        result.append(Statement(text, tuple(dict.fromkeys(unit.unit_id for unit in cited))))
        facet = row.get("facet")
        assigned.append(facet if isinstance(facet, str) and facet in facet_ids else "")
    conclusions = []
    for row in (value.get("conclusions") or [])[:1] if allow_conclusion and isinstance(value.get("conclusions"), list) else []:
        text, refs = (row.get("text"), row.get("unit_ids")) if isinstance(row, dict) else (row, None)
        if not isinstance(text, str) or not text.strip() or len(text) > 400:
            continue
        if isinstance(row, str):
            text = _without_labels(text, selected)
            if restore(text, selected) is not None:
                conclusions.append(Statement(text, ()))
        elif isinstance(refs, list) and 1 <= len(refs) <= 4 and all(isinstance(ref, str) and ref in labels for ref in refs):
            cited = [labels[ref] for ref in refs]
            text = _without_labels(text, cited)
            if restore(text, cited) is not None:
                conclusions.append(Statement(text, tuple(dict.fromkeys(unit.unit_id for unit in cited))))
    logging.getLogger("campus247.rag_v2").warning("rag_v2_gen %s kept=%d", json.dumps(drops), len(result))
    return Draft(tuple(result), facets=facets, statement_facets=tuple(assigned), conclusions=tuple(conclusions))
