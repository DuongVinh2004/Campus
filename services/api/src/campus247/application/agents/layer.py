"""The agent layer around one chat turn: AG3 (ask + do) and AG2 (rule check with the person's own values).

It wraps the existing graph run (`base`) instead of changing it: every answer still comes out of the verified RAG path and the
output guard. What the layer adds is server text (`DraftResponse.agent_blocks`), shown after the answer:
  - AG3: the procedure that matches the action part, with the values the person wrote (verbatim) and a link to the procedure
    page, where the person checks every value and presses "Gửi hồ sơ". The layer never starts, fills or submits a procedure.
  - AG2: the result of a published executable rule (`policy_rules`, pure code) for the values the person stated, or the
    values still needed, labelled as a reference result with a link to the rule simulator.
  - Timetable (plan §9 row 6): a question about the published timetable or the asker's own schedule is answered by code from
    the training tables (application/agents/timetable.py, my_schedule.py). A recognised question goes through the graph's
    safety steps only (`screen`); a crisis, a sensitive case or a handover then takes the full graph as always. The answer
    needs no retrieval, so it takes about a second instead of a whole RAG turn. A turn the graph itself routes to
    PERSONAL_SCHEDULE gets the asker's own schedule in place of the pointer to the page.
  - Own absences, marks and averages, and the size of a class (application/agents/my_records.py): the same way, whenever the
    class records are on. These figures never reach a model: not in this turn, not as history of a later one.
Mode per agent: off (nothing), shadow (log what would be added, change nothing), on (add it).
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import re

from campus247.agent.state import DraftResponse, Route, SafetySeverity, Terminal
from campus247.application.agents import planner as planning
from campus247.application.agents import rule_reader, schedule_reader
from campus247.application.agents.modes import mode as agent_mode
from campus247.application.agents.my_schedule import is_private
from campus247.application.agents.spans import span
from campus247.application.conversation.outgoing import for_model

_LOG = logging.getLogger("campus247.agents")
_COHORT = re.compile(r"\b[Kk]\s?(\d{2,3})\b|\bkh[oó]a\s+(\d{2})\b", re.IGNORECASE)
_RESULT_WORDS = {"SATISFIED": "có", "NOT_SATISFIED": "không"}


# One definition and one calibration for the chat card and this block (domain/policy_rules/match.py).
from campus247.domain.policy_rules.engine import IN_SCOPE  # noqa: E402
from campus247.domain.policy_rules.match import OFFER_MIN_PHRASES, VALUES_MIN_PHRASES  # noqa: E402
from campus247.domain.policy_rules.match import fold, phrase_pairs as _syllable_pairs  # noqa: E402


def _roles(identity) -> tuple[str, ...]:
    return tuple(str(r) for r in getattr(identity, "roles", ()) or ())


def labelled_values(question: str, fields) -> dict:
    """Numbers the person wrote next to a field's own name ("điểm học phần 3.5", "3.5 điểm học phần"), within its bounds.

    The name is the field label before any parenthesis; one number per field, and only when the name occurs once."""
    folded = planning._fold(question)
    out = {}
    for f in fields:
        if f.get("type") not in {"number", "integer"}:
            continue
        name = " ".join(re.findall(r"[a-z0-9]+", planning._fold(f.get("label", "").split("(")[0])))
        if len(name.split()) < 2 or folded.count(name) != 1:
            continue
        number = r"(\d+(?:[.,]\d+)?)"
        m = (re.search(re.escape(name) + r"\s*(?:la|=|:|duoc|dat|bang)?\s*" + number + r"(?![\d.,]*\s*%)", folded)
             or re.search(number + r"\s*(?:diem|tin chi|tiet|%)?\s*" + re.escape(name), folded))
        if not m:
            continue
        value = float(m.group(1).replace(",", "."))
        if f["type"] == "integer":
            if value != int(value):
                continue
            value = int(value)
        if (f.get("min") is not None and value < f["min"]) or (f.get("max") is not None and value > f["max"]):
            continue
        out[f["var"]] = value
    return out


def _cohort_of(question: str) -> int | None:
    cohort = next((a or b for a, b in _COHORT.findall(question)), None)
    return int(cohort) if cohort else None


# "Nợ bao nhiêu tín chỉ thì bị cảnh báo?", "Dưới 4,0 thì xếp loại gì?" ask for the limit itself, which the answer above gives; asking the person for seven figures of
# their own after it answers another question.
_ASKS_THE_LIMIT = re.compile(r"\b(?:bao nhieu|may)\s+(?:%|phan tram|tin(?: chi)?|tc|diem|lan|tiet|buoi|mon|hoc ky|ky)\b[^.?!]*\bthi\b"
                             r"|\b(?:duoi|tren|qua|vuot|hon)\s+\d[^?!]*\bthi\b")
# First words of a rule's conclusion that read as a statement about the person ("Bị cảnh báo", "Đủ điều kiện", "Thuộc diện").
_STATES = ("Bị ", "Đủ ", "Đạt ", "Được ", "Thuộc ", "Phải ")


def conclusion_text(label: str, outcome: str) -> str:
    """The conclusion as one plain statement. "Không thuộc diện «Không bị điểm F»" is a double negative and "thuộc diện «Thuộc diện
    ...»" says it twice, so a label that is itself a statement is stated, or denied."""
    holds = outcome == "SATISFIED"
    if label.startswith("Không "):
        rest = label[len("Không "):]
        return f"**không {rest}**" if holds else f"**{rest}**"
    if label.startswith(_STATES):
        said = label[0].lower() + label[1:]
        return f"**{said}**" if holds else f"**không {said}**"
    return f"**{'có' if holds else 'không'}** thuộc diện «{label}»"


def conclusion_question(label: str) -> str:
    """The same label asked about: "có bị cảnh báo học tập không"."""
    if label.startswith("Không "):
        return f"có {label[len('Không '):]} không"
    if label.startswith(_STATES):
        return f"có {label[0].lower() + label[1:]} không"
    return f"có thuộc diện «{label}» không"


def deciding_lines(result: dict) -> list[dict]:
    """The conditions on the person's own figures that led to the outcome, at most three: [{"figure", "text", "source"}]."""
    found: list[dict] = []

    def walk(node):
        if node is None or len(found) >= 3:
            return
        if node["kind"] == "pred":
            # One figure compared with the same limit from both sides ("tối thiểu 4", "nhỏ hơn 4") is one reason.
            figure = node["text"].split(" — ")[0]
            if node["value"] != "U" and not any(f["figure"] == figure for f in found):
                found.append({"figure": figure, "source": node.get("source"),
                              "text": node["text"].replace(" — yêu cầu bằng ", "; quy định yêu cầu: ")
                              .replace(" — yêu cầu ", "; mốc của quy định: ").replace(" %", "%")})
            return
        children = node.get("children") or []
        # An "all" that fails fails on the parts that fail; an "any" that holds holds on the parts that hold.
        if node["kind"] in {"all", "any"} and (node["kind"] == "all") == (node["value"] == "F"):
            children = [c for c in children if c and c["value"] == node["value"]]
        for child in children:
            walk(child)
    walk(result.get("proof"))
    return found


def _asked_for(form_field: dict | None, key: str) -> str:
    """A figure the rule still needs, in words that fit inside a sentence."""
    if form_field is None:
        return "khóa học" if key == "student.cohort" else key
    label = form_field["label"].split(" (")[0]
    label = label[0].lower() + label[1:]
    return f"{label} (có hay không)" if form_field.get("type") == "boolean" else label


def _said(value) -> str:
    return ("có" if value else "không") if isinstance(value, bool) else str(value).replace(".", ",")


def with_blocks(state, blocks):
    """The state with server-written blocks after its answer; unchanged when there is no draft to attach them to."""
    if not blocks or state.draft is None:
        return state
    draft = dataclasses.replace(state.draft, agent_blocks=(*state.draft.agent_blocks, *blocks))
    return dataclasses.replace(state, draft=draft)


# Something asked for that is not an online procedure but has a page of its own.
_PAGES = (
    (r"(?<![a-z])(?:dat|muon|giu)(?: \w+){0,3} phong(?![a-z])", "bạn tìm phòng trống và đặt ở trang [Phòng học](/rooms)."),
    (r"(?<![a-z])(?:dang ky|rut|huy)(?: \w+){0,3} (?:hoc phan|mon|lop|tin chi)(?![a-z])",
     "bạn đăng ký hoặc rút học phần ở trang [Đăng ký học phần](/registration) khi đợt đang mở."),
)


def _crisis(state) -> bool:
    safety = getattr(state, "safety", None)
    return bool(getattr(safety, "is_crisis", False)) or getattr(safety, "severity", None) == SafetySeverity.CRITICAL


def _reserved(state) -> bool:
    """A crisis, a sensitive case or a handover: those answers are never replaced."""
    safety = getattr(state, "safety", None)
    return (state.terminal == Terminal.HANDED_OVER or state.route in {Route.SENSITIVE_CASE, Route.HUMAN_HANDOVER}
            or getattr(safety, "is_crisis", False)
            or getattr(safety, "severity", None) in {SafetySeverity.HIGH, SafetySeverity.CRITICAL})


def _answered(state, answer):
    draft = DraftResponse(text=answer.text, is_grounded=True, gate_decision="accept")
    return dataclasses.replace(state, route=Route.PERSONAL_SCHEDULE, terminal=Terminal.ANSWERED, draft=draft, errors=())


def _without_private_turns(turn):
    """The turn without earlier answers that listed the person's own timetable: code reads those for follow-ups, a model
    never needs them."""
    history = turn.history
    if history is None or not any(t.role == "assistant" and is_private(t.content) for t in history.turns):
        return turn
    kept = tuple(t for t in history.turns if not (t.role == "assistant" and is_private(t.content)))
    return dataclasses.replace(turn, history=dataclasses.replace(history, turns=kept))


class AgentLayer:
    def __init__(self, *, policy_rules=None, procedures=None, gateway=None, mode=agent_mode, timetable=None, records=None):
        self.policy_rules = policy_rules
        self.procedures = procedures
        self.timetable = timetable  # TimetableAnswers over the training service, when the training office is wired
        self.records = records  # MyRecords over the class records, when they are wired
        self.gateway = gateway
        self.mode = mode

    # ------------------------------------------------------------------ the turn
    async def run(self, turn, identity, base, screen=None):
        answer = await self._records(turn, identity) or await self._timetable(turn, identity)
        turn = for_model(_without_private_turns(turn), identity)  # only code reads those and the words as typed, and it has
        if answer is not None:
            screened = await (screen or base)(turn)
            # Asking for another student's timetable is often read as a sensitive case; the plain refusal says more than a
            # handover does. Only a crisis comes before it.
            if not _reserved(screened) or answer.kind == "OTHER_STUDENT" and not _crisis(screened):
                return _answered(screened, answer)
            return screened if screen is None else await base(turn)
        planner_mode = self.mode("planner")
        plan = None
        reading = asyncio.ensure_future(self._read_rule(turn.query)) if self.mode("rules") != "off" else None
        try:
            return await self._run(turn, identity, base, planner_mode, plan, reading)
        finally:
            if reading is not None and not reading.done():
                reading.cancel()

    async def _run(self, turn, identity, base, planner_mode, plan, reading):
        if planner_mode != "off" and self.procedures is not None and "STUDENT" in _roles(identity):
            with span("plan", "planner") as out:
                plan = await planning.plan(turn.query, _roles(identity), self.gateway, procedures=self.procedures.catalog()["items"], outcome=out)
                out["planned"] = plan is not None
        if plan is not None and planner_mode == "on":
            state = await self._execute(plan, turn, identity, base)
        else:
            state = await base(turn)
            if plan is not None:
                blocks = self._procedure_blocks(plan, identity, turn.query)
                _LOG.warning("agent_shadow agent=planner steps=%d blocks=%d", len(plan.steps), len(blocks))
        return await self._own_schedule(turn, identity, await self._rule_check(turn, state, reading))

    # ------------------------------------------------------------------ own records, timetable
    async def _records(self, turn, identity):
        """The code answer to a question about the asker's own absences or marks, or None."""
        if self.records is None:
            return None
        with span("execute_tool", "records", **{"gen_ai.tool.name": "records_answer"}) as out:
            try:
                answer = await asyncio.to_thread(self.records.answer, identity, turn.query, tuple(turn.history.turns) if turn.history else ())
            except Exception:  # noqa: BLE001 -- the graph's own answer is better than none
                _LOG.exception("records_answer_failed")
                answer = None
            out["matched"] = answer.kind if answer else "none"
        return answer

    async def _timetable(self, turn, identity):
        """The code answer to a recognised timetable question, or None (also in shadow mode, which only logs it)."""
        timetable_mode = self.mode("timetable")
        if timetable_mode == "off" or self.timetable is None:
            return None
        with span("execute_tool", "timetable", **{"gen_ai.tool.name": "timetable_answer"}) as out:
            try:
                # SQLite reads: off the event loop, which other turns share.
                answer = await asyncio.to_thread(self.timetable.answer, identity, turn.query,
                                                 tuple(turn.history.turns) if turn.history else ())
            except Exception:  # noqa: BLE001 -- the graph's own answer is better than none
                _LOG.exception("timetable_answer_failed")
                answer = None
            out["source"] = "gate"
            if answer is None and self.gateway is not None and schedule_reader.worth_reading(turn.query):
                answer, out["source"] = await self._read_schedule(for_model(turn, identity), identity)
            out["matched"] = answer.kind if answer else "none"
        if answer is not None and timetable_mode == "shadow":
            _LOG.warning("agent_shadow agent=timetable kind=%s", answer.kind)
            return None
        return answer

    async def _read_schedule(self, turn, identity):
        """(answer, source) for words code does not know: a model says whose timetable is asked for, code reads it."""
        asks = await schedule_reader.read(turn.query, self.gateway)
        if asks is None:
            return None, "code"
        if asks == schedule_reader.NONE:
            return None, "model"
        try:
            return await asyncio.to_thread(self.timetable.own_schedule, identity, turn.query, asks), "model"
        except Exception:  # noqa: BLE001 -- the usual path answers
            _LOG.exception("own_schedule_failed")
            return None, "code"

    async def _own_schedule(self, turn, identity, state):
        """The model's router called this a personal-schedule request that code had not recognised: code still decides whose
        schedule and which rows, and answers instead of only pointing at the page."""
        if (self.mode("timetable") != "on" or self.timetable is None or _reserved(state)
                or state.route != Route.PERSONAL_SCHEDULE or "OPERATIONAL_CAPABILITY_UNAVAILABLE" not in state.errors):
            return state
        with span("execute_tool", "timetable", **{"gen_ai.tool.name": "own_schedule"}) as out:
            try:
                answer = await asyncio.to_thread(self.timetable.own_schedule, identity, turn.query)
            except Exception:  # noqa: BLE001 -- the pointer to the page stays
                _LOG.exception("own_schedule_failed")
                answer = None
            out["matched"] = answer.kind if answer else "none"
        return state if answer is None else _answered(state, answer)

    async def _execute(self, plan, turn, identity, base):
        questions = [s.arguments["question"] for s in plan.steps if s.tool == "answer_question"]
        if questions and plan.procedure:
            # "Lệ phí bao nhiêu" left its subject in the request part: retrieval needs it.
            item = next(p for p in self.procedures.catalog()["items"] if p["id"] == plan.procedure)
            if not planning.procedure_fits(questions[0], item["title"], item.get("description", ""), least=1):
                questions[0] = f"{questions[0].rstrip(' ?.')} ({item['title']})"
        asked = dataclasses.replace(turn, query="; ".join(questions)[:600]) if questions else turn
        with span("execute_tool", "planner", **{"gen_ai.tool.name": "answer_question"}):
            state = await base(asked)
        blocks = self._procedure_blocks(plan, identity, turn.query)
        if blocks and not questions and "OPERATIONAL_CAPABILITY_UNAVAILABLE" in state.errors and not _reserved(state):
            # Only a request: "the assistant cannot prepare papers for you" above the prepared procedure says two opposite things.
            return dataclasses.replace(state, terminal=Terminal.ANSWERED, errors=(),
                                       draft=DraftResponse(text="\n\n".join(blocks), is_grounded=True, gate_decision="accept"))
        if _reserved(state):
            return state
        if blocks and "AI_CLARIFICATION_REQUIRED" in state.errors and state.draft is not None:
            # The request was understood; a menu of unrelated subjects above it would say the whole message was not.
            text = "Phần bạn hỏi thêm mình chưa rõ ý, bạn hỏi lại thành một câu riêng giúp mình nhé."
            state = dataclasses.replace(state, draft=dataclasses.replace(state.draft, text=text, guidance=()))
        return with_blocks(state, blocks)

    def choose_procedure(self, identity, turn_text: str, action_text: str):
        """(from_text result, catalog by id) for the procedure the turn means, or a result without procedure_id.

        The subject is often in the question part ("điều kiện nghỉ học tạm thời là gì, làm đơn luôn giúp em"), so the whole
        turn is matched. A choice counts only when two distinctive words of that procedure occur in the turn; when the
        recogniser picks none but exactly one procedure fits, that one is used.
        """
        items = {item["id"]: item for item in self.procedures.catalog()["items"]}
        fits = [pid for pid, item in items.items()
                if planning.procedure_fits(turn_text, item["title"], item.get("description", ""))]
        found = dict(self.procedures.from_text(identity, turn_text[:1000]))
        chosen, other = found.get("procedure_id"), found.get("elsewhere") or {}
        fits = [pid for pid in fits if pid != other.get("procedure_id")]
        if chosen not in fits:
            chosen = fits[0] if len(fits) == 1 else None
            found = dict(self.procedures.from_text(identity, turn_text[:1000], procedure_id=chosen)) if chosen else {
                **found, "procedure_id": None}
        found["suggestions"] = [s for s in found.get("suggestions") or [] if s["procedure_id"] in fits]
        return found, items

    def _procedure_blocks(self, plan, identity, turn_text: str) -> list[str]:
        """Server text for the procedure part. Reads only: `from_text` recognises and extracts, it stores nothing."""
        texts = [s.arguments["text"] for s in plan.steps if s.tool == "procedure_prepare"]
        if not texts or self.procedures is None:
            return []
        try:
            with span("execute_tool", "planner", **{"gen_ai.tool.name": "procedure_prepare"}):
                if plan.source == "model":
                    found, items = self._planned_procedure(identity, turn_text, plan)
                else:
                    found, items = self.choose_procedure(identity, turn_text, " ".join(texts))
        except Exception:  # noqa: BLE001 -- no procedure part is better than a wrong one
            return []
        chosen = found.get("procedure_id")
        if chosen:
            fields = {f["key"]: f for f in items[chosen].get("fields", [])}
            values = {e["field"]: e.get("value") for e in found.get("extracted", []) if e.get("value") not in (None, "")}
            lines = [f"**Việc bạn nhờ làm:** mình đã chuẩn bị thủ tục «{items[chosen]['title']}»."]
            if values:
                lines.append("Bạn đã nêu (kiểm tra lại khi điền):")
                lines += [f"- {fields.get(k, {}).get('label', k)}: {(fields.get(k, {}).get('value_labels') or {}).get(v, v)}" for k, v in values.items()]
            missing = [f["label"] for k, f in fields.items() if f.get("required") and k not in values]
            if missing:
                lines.append("Còn cần bạn điền: " + "; ".join(missing) + ".")
            lines.append(f"[Mở thủ tục để kiểm tra và gửi](/services/procedures?procedure={chosen}) — hồ sơ chỉ được gửi khi "
                         "bạn tự bấm “Gửi hồ sơ”.")
            return ["\n".join(lines)]
        suggestions = found.get("suggestions") or []
        if suggestions:
            listed = "\n".join(f"- [{s['title']}](/services/procedures?procedure={s['procedure_id']})" for s in suggestions[:3])
            return ["**Việc bạn nhờ làm:** có thể là một trong các thủ tục sau, bạn chọn đúng thủ tục để làm tiếp:\n" + listed]
        if found.get("elsewhere"):
            return [f"**Việc bạn nhờ làm:** [{found['elsewhere']['title']}]({found['elsewhere']['href']})."]
        folded = planning._fold(turn_text)
        for pattern, text in _PAGES:
            if re.search(pattern, folded):
                return ["**Việc bạn nhờ làm:** " + text]
        return [("**Việc bạn nhờ làm:** Campus 24/7 chưa có biểu mẫu cho việc này nên mình chưa làm giúp được; bạn làm theo hướng "
                 "dẫn của trường, hoặc gửi yêu cầu hỗ trợ ở [Dịch vụ](/services).")]

    def _planned_procedure(self, identity, turn_text: str, plan):
        """The procedure the model chose, kept when the turn has at least one word that sets that procedure apart."""
        items = {item["id"]: item for item in self.procedures.catalog()["items"]}
        chosen = plan.procedure
        if chosen is None:
            return {"procedure_id": None, "suggestions": []}, items
        elsewhere = dict(self.procedures.from_text(identity, turn_text[:1000])).get("elsewhere") or {}
        if elsewhere.get("procedure_id") == chosen:  # the words mean something else than the procedure they usually name
            return {"procedure_id": None, "suggestions": [], "elsewhere": elsewhere}, items
        found = dict(self.procedures.from_text(identity, turn_text[:1000], procedure_id=chosen))
        read = {e["field"] for e in found.get("extracted") or []}  # what code read itself stays
        proposed, left = {}, []
        fields = [f for f in items[chosen].get("fields", []) if f["key"] not in read]
        for f in fields:
            said = plan.values.get(f["key"])
            if not said:
                continue
            if f.get("values"):
                value = next((v for v in f["values"] if planning._fold(v) in planning._fold(said)), None)
                if value is None:
                    left.append(said)   # words for a list that does not have them: the description field can hold them
                    continue
            elif f["type"] == "integer":
                figures = re.findall(r"\d+", said)
                value = figures[0] if len(figures) == 1 else None
            else:
                value = said
            if value:
                proposed[f["key"]] = value
        free = next((f for f in fields if f["type"] == "text" and f.get("required") and f["key"] not in proposed), None)
        if left and free:
            # "chữa bệnh" alone is shorter than the form takes: the clause it stands in, still the person's own words.
            proposed[free["key"]] = left[0] if len(left[0]) >= (free.get("min") or 0) else planning.clause_with(left[0], turn_text)
        if proposed:
            found = dict(self.procedures.from_text(identity, turn_text[:1000], procedure_id=chosen, proposed=proposed))
        named = any(s["procedure_id"] == chosen for s in found.get("suggestions") or [])
        if not named and not planning.procedure_fits(turn_text, items[chosen]["title"], items[chosen].get("description", ""), least=1):
            return {"procedure_id": None, "suggestions": [{"procedure_id": chosen, "title": items[chosen]["title"]}]}, items
        return found, items

    # ------------------------------------------------------------------ AG2
    def topic_by_phrase(self, question: str) -> str | None:
        """The published topic whose label or description shares the most two-syllable phrases with the question.

        Vietnamese words are mostly one short syllable ("cảnh báo học tập"), so single long words rarely match; pairs of
        consecutive syllables do. At least two shared pairs and a lead over the second topic are required."""
        asked = _syllable_pairs(question)
        scored = sorted(((len(asked & _syllable_pairs(t.get("label", "") + " . " + t.get("description", ""))), t["topic"])
                         for t in self.policy_rules.topics()), reverse=True)
        if not scored or scored[0][0] < 2 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
            return None
        return scored[0][1]

    def _shared_pairs(self, question: str, topic: str) -> int:
        """How many two-syllable phrases the question shares with the topic's conclusion label and description."""
        found = next((t for t in self.policy_rules.topics() if t["topic"] == topic), None)
        if found is None:
            return 0
        return len(_syllable_pairs(question) & _syllable_pairs(found.get("label", "") + " . " + found.get("description", "")))

    def rule_result(self, question: str) -> str | None:
        """Server text for a published rule that matches the question by code alone, or None (no rule, no figures, or not
        decidable). `rule_answer` reads the question better when a model is available."""
        if self.policy_rules is None:
            return None
        try:
            found = self.policy_rules.match(question)
            topic = found.get("topic") or self.topic_by_phrase(question)
            if not topic:
                return None
            cohort = _cohort_of(question)
            form = self.policy_rules.form(topic)
            values = found.get("values") if found.get("topic") == topic else None
            if values is None:
                from campus247.domain.policy_rules.match import extract_values
                values, _ = extract_values(question, form["fields"])
            values = {**labelled_values(question, form["fields"]), **(values or {})}
            shared = self._shared_pairs(question, topic)
            # The word matcher accepts two shared words, so "tổng bao nhiêu tín chỉ" met the honours rule. A block is added
            # only when the question is about the rule: its own figures plus at least one phrase of the rule, or, to invite
            # figures it did not give, three phrases (2026-12-14 cloud check: 0 of 35 unrelated questions reach 3).
            return self._rule_text(topic, values if shared >= VALUES_MIN_PHRASES else {}, form, cohort,
                                   invite=shared >= OFFER_MIN_PHRASES and (bool(values) or not _ASKS_THE_LIMIT.search(fold(question))))
        except Exception:  # noqa: BLE001 -- input errors, missing topic: no rule block
            return None

    async def rule_answer(self, question: str) -> str | None:
        """`rule_result`, with the figures of the question read by a model and checked by code (rule_reader)."""
        return (await self._read_rule(question))[0]

    async def _read_rule(self, question: str) -> tuple[str | None, str]:
        """(block, who read the question): "gate" (no figure in sight, no model asked), "model", or "code" (a model was wanted
        and gave nothing usable)."""
        if self.policy_rules is None:
            return None, "gate"
        source = "gate"
        if self.gateway is not None:
            try:
                rules, variables = self.policy_rules.reading_catalog()
                asks = rule_reader.worth_reading(question, rules)
                source = "code" if asks else "gate"
                reading = await rule_reader.read(question, rules, variables, self.gateway) if asks else None
                if reading is not None:
                    _LOG.warning("agent_rule_reading topic=%s values=%d refused=%s", reading.topic, len(reading.values),
                                 ",".join(reading.refused) or "none")
                    source = "model"
                    if reading.topic is None:
                        return None, source
                    if reading.values:
                        cohort = _cohort_of(question)
                        form = self.policy_rules.form(reading.topic)
                        return self._rule_text(reading.topic, reading.values, form, cohort, invite=True), source
            except Exception:  # noqa: BLE001 -- the deterministic matcher answers
                _LOG.exception("rule_reading_failed")
        return self.rule_result(question), source

    def _rule_text(self, topic: str, values: dict, form: dict, cohort, *, invite: bool) -> str | None:
        """What the published rule gives for these figures, with the condition that decided it and its clause; or, when they do
        not decide it, which figures are still needed (`invite`). A question that names no cohort is answered for the cohorts of the
        rule, and the answer says which; one about another cohort gets no conclusion."""
        cohorts = form.get("cohorts")
        result = self.policy_rules.evaluate(topic, values, cohort=IN_SCOPE if cohort is None and cohorts else cohort)
        label = form.get("conclusion") or topic
        if result.get("reason") == "NO_APPLICABLE_RULE" and cohort is not None and cohorts and (values or invite):
            return f"**Chưa kết luận được cho khóa {cohort}:** quy tắc đã duyệt «{label}» chỉ áp dụng cho {cohorts}. Hãy hỏi Phòng Đào tạo quy định của khóa bạn."
        limited = f"Quy tắc này áp dụng cho {cohorts}. " if cohorts and cohort is None else ""
        link = "[Kiểm tra với số liệu khác](/policy/simulator)"
        if result.get("outcome") in _RESULT_WORDS and values:
            reasons = deciding_lines(result)
            where = "; ".join(dict.fromkeys(r["source"]["path"].replace(" > ", ", ") for r in reasons
                                            if r["source"] and r["source"].get("path")))
            lines = [f"**Kiểm theo quy tắc đã duyệt:** với số liệu bạn nêu, trường hợp này {conclusion_text(label, result['outcome'])}."]
            lines += [f"- {r['text']}" for r in reasons]
            lines.append(("Căn cứ: " + where + ". " if where else "") + limited
                         + f"Đây là kết quả tham khảo từ quy tắc, không thay quyết định của trường. {link}")
            return "\n".join(lines)
        if result.get("outcome") == "UNDETERMINED" and result.get("reason") == "MISSING_INPUT" and result.get("missing") and invite:
            fields = {f["var"]: f for f in form.get("fields", [])}
            needed = "; ".join(dict.fromkeys(_asked_for(fields.get(k), k) for k in result["missing"]))
            if values:
                known = "; ".join(f"{label_} {_said(v)}" for label_, v in self._named(values))
                return (f"**Kiểm theo quy tắc đã duyệt «{label}»:** số liệu bạn nêu ({known}) chưa đủ để kết luận, cần thêm: {needed}. {link}")
            return (f"**Muốn biết trường hợp của bạn {conclusion_question(label)}?** Quy tắc đã duyệt cần thêm: {needed}. "
                    f"{link}")
        return None

    def _named(self, values: dict) -> list[tuple[str, object]]:
        _, variables = self.policy_rules.reading_catalog()
        known = {v["var"]: v for v in variables}
        return [(known[k]["label"].split(" (")[0].lower() + ":", (known[k].get("value_labels") or {}).get(v, v) if isinstance(v, str) else v)
                for k, v in values.items() if k in known]

    async def _rule_check(self, turn, state, reading):
        """`reading` is the _read_rule() task started beside the graph run."""
        # A turn that asks the student what they mean has no answer for an offer to follow ("Câu hỏi chưa rõ … Muốn biết
        # trường hợp của bạn có thuộc diện … không?" asked two things at once).
        if reading is None or state.draft is None or "AI_CLARIFICATION_REQUIRED" in state.errors:
            return state
        with span("execute_tool", "rules", **{"gen_ai.tool.name": "rule_check"}) as out:
            block, out["source"] = await reading
            out["matched"] = block is not None
        if block is None:
            return state
        if self.mode("rules") == "shadow":
            _LOG.warning("agent_shadow agent=rules blocks=1")
            return state
        return with_blocks(state, [block])
