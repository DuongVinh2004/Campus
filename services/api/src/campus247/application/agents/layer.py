"""The agent layer around one chat turn: AG3 (ask + do) and AG2 (rule check with the person's own values).

It wraps the existing graph run (`base`) instead of changing it: every answer still comes out of the verified RAG path and the
output guard. What the layer adds is server text (`DraftResponse.agent_blocks`), shown after the answer:
  - AG3: the procedure that matches the action part, with the values the person wrote (verbatim) and a link to the procedure
    page, where the person checks every value and presses "Gửi hồ sơ". The layer never starts, fills or submits a procedure.
  - AG2: the result of a published executable rule (`policy_rules`, pure code) for the values the person stated, or the
    values still needed, labelled as a reference result with a link to the rule simulator.
  - Timetable (plan §9 row 6): a question about the published timetable (a section, a course's sections, a room, a
    lecturer, a registration round, the student's credit limits) is answered by code from the training tables
    (application/agents/timetable.py). The graph still runs first, so safety and handover decide before it; the answer
    replaces the graph's pointer or general answer only for a recognised question.
Mode per agent: off (nothing), shadow (log what would be added, change nothing), on (add it).
"""
from __future__ import annotations

import dataclasses
import logging
import re

from campus247.application.agents import planner as planning
from campus247.application.agents.modes import mode as agent_mode
from campus247.application.agents.spans import span

_LOG = logging.getLogger("campus247.agents")
_COHORT = re.compile(r"\b[Kk]\s?(\d{2,3})\b|\bkh[oó]a\s+(\d{2})\b", re.IGNORECASE)
_RESULT_WORDS = {"SATISFIED": "có", "NOT_SATISFIED": "không"}


# One definition and one calibration for the chat card and this block (domain/policy_rules/match.py).
from campus247.domain.policy_rules.match import OFFER_MIN_PHRASES, VALUES_MIN_PHRASES  # noqa: E402
from campus247.domain.policy_rules.match import phrase_pairs as _syllable_pairs  # noqa: E402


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


def with_blocks(state, blocks):
    """The state with server-written blocks after its answer; unchanged when there is no draft to attach them to."""
    if not blocks or state.draft is None:
        return state
    draft = dataclasses.replace(state.draft, agent_blocks=(*state.draft.agent_blocks, *blocks))
    return dataclasses.replace(state, draft=draft)


class AgentLayer:
    def __init__(self, *, policy_rules=None, procedures=None, gateway=None, mode=agent_mode, timetable=None):
        self.policy_rules = policy_rules
        self.procedures = procedures
        self.timetable = timetable  # TimetableAnswers over the training service, when the training office is wired
        self.gateway = gateway
        self.mode = mode

    # ------------------------------------------------------------------ the turn
    async def run(self, turn, identity, base):
        planner_mode = self.mode("planner")
        plan = None
        if planner_mode != "off" and self.procedures is not None and "STUDENT" in _roles(identity):
            with span("plan", "planner") as out:
                plan = await planning.plan(turn.query, _roles(identity), self.gateway)
                out["planned"] = plan is not None
                out["plan.source"] = plan.source if plan else "none"
        if plan is not None and planner_mode == "on":
            state = await self._execute(plan, turn, identity, base)
        else:
            state = await base(turn)
            if plan is not None:
                blocks = self._procedure_blocks(plan, identity, turn.query)
                _LOG.warning("agent_shadow agent=planner steps=%d blocks=%d", len(plan.steps), len(blocks))
        return self._timetable_answer(turn, identity, self._rule_check(turn, state))

    # ------------------------------------------------------------------ timetable
    def _timetable_answer(self, turn, identity, state):
        """The published-timetable answer for a recognised question, in place of the graph's answer; the state unchanged
        for anything else, and always after a safety handover or a crisis."""
        timetable_mode = self.mode("timetable")
        if timetable_mode == "off" or self.timetable is None:
            return state
        from campus247.agent.state import DraftResponse, Route, SafetySeverity, Terminal
        safety = getattr(state, "safety", None)
        if (state.terminal == Terminal.HANDED_OVER or state.route in {Route.SENSITIVE_CASE, Route.HUMAN_HANDOVER}
                or getattr(safety, "is_crisis", False)
                or getattr(safety, "severity", None) in {SafetySeverity.HIGH, SafetySeverity.CRITICAL}):
            return state
        with span("execute_tool", "timetable", **{"gen_ai.tool.name": "timetable_answer"}) as out:
            try:
                answer = self.timetable.answer(identity, turn.query)
            except Exception:  # noqa: BLE001 -- the graph's own answer is better than none
                _LOG.exception("timetable_answer_failed")
                answer = None
            out["matched"] = answer.kind if answer else "none"
        if answer is None:
            return state
        if timetable_mode == "shadow":
            _LOG.warning("agent_shadow agent=timetable kind=%s", answer.kind)
            return state
        draft = DraftResponse(text=answer.text, is_grounded=True, gate_decision="accept")
        return dataclasses.replace(state, route=Route.PERSONAL_SCHEDULE, terminal=Terminal.ANSWERED, draft=draft, errors=())

    async def _execute(self, plan, turn, identity, base):
        questions = [s.arguments["question"] for s in plan.steps if s.tool == "answer_question"]
        with span("execute_tool", "planner", **{"gen_ai.tool.name": "answer_question"}):
            state = await base(dataclasses.replace(turn, query="; ".join(questions)[:600]))
        return with_blocks(state, self._procedure_blocks(plan, identity, turn.query))

    def choose_procedure(self, identity, turn_text: str, action_text: str):
        """(from_text result, titles) for the procedure the turn means, or a result without procedure_id.

        The subject is often in the question part ("điều kiện nghỉ học tạm thời là gì, làm đơn luôn giúp em"), so the whole
        turn is matched. A choice counts only when two distinctive words of that procedure occur in the turn; when the
        recogniser picks none but exactly one procedure fits, that one is used.
        """
        items = {item["id"]: item for item in self.procedures.catalog()["items"]}
        titles = {pid: item["title"] for pid, item in items.items()}
        fits = [pid for pid, item in items.items()
                if planning.procedure_fits(turn_text, item["title"], item.get("description", ""))]
        found = dict(self.procedures.from_text(identity, turn_text[:1000]))
        chosen = found.get("procedure_id")
        if chosen not in fits:
            chosen = fits[0] if len(fits) == 1 else None
            found = dict(self.procedures.from_text(identity, turn_text[:1000], procedure_id=chosen)) if chosen else {
                **found, "procedure_id": None}
        found["suggestions"] = [s for s in found.get("suggestions") or [] if s["procedure_id"] in fits]
        return found, titles

    def _procedure_blocks(self, plan, identity, turn_text: str) -> list[str]:
        """Server text for the procedure part. Reads only: `from_text` recognises and extracts, it stores nothing."""
        texts = [s.arguments["text"] for s in plan.steps if s.tool == "procedure_prepare"]
        if not texts or self.procedures is None:
            return []
        try:
            with span("execute_tool", "planner", **{"gen_ai.tool.name": "procedure_prepare"}):
                found, titles = self.choose_procedure(identity, turn_text, " ".join(texts))
        except Exception:  # noqa: BLE001 -- no procedure part is better than a wrong one
            return []
        chosen = found.get("procedure_id")
        if chosen:
            lines = [f"**Việc bạn nhờ làm:** mình đã chuẩn bị thủ tục «{titles.get(chosen, chosen)}»."]
            values = [f"- {item['field']}: {item.get('value')}" for item in found.get("extracted", []) if item.get("value")]
            if values:
                lines += ["Thông tin lấy nguyên văn từ tin nhắn của bạn:", *values]
            lines.append(f"[Mở thủ tục để kiểm tra và gửi](/services/procedures?procedure={chosen}) — hồ sơ chỉ được gửi khi "
                         "bạn tự bấm “Gửi hồ sơ”.")
            return ["\n".join(lines)]
        suggestions = found.get("suggestions") or []
        if suggestions:
            items = "\n".join(f"- [{s['title']}](/services/procedures?procedure={s['procedure_id']})" for s in suggestions[:3])
            return ["**Việc bạn nhờ làm:** có thể là một trong các thủ tục sau, bạn chọn đúng thủ tục để làm tiếp:\n" + items]
        return [("**Việc bạn nhờ làm:** Campus 24/7 chưa có biểu mẫu cho việc này nên mình chưa làm giúp được; bạn làm theo hướng "
                 "dẫn của trường, hoặc gửi yêu cầu hỗ trợ ở [Dịch vụ](/services).")]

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
        """Server text for a published rule that matches the question, or None (no rule, no values, or not decidable)."""
        if self.policy_rules is None:
            return None
        try:
            found = self.policy_rules.match(question)
            topic = found.get("topic") or self.topic_by_phrase(question)
            if not topic:
                return None
            cohort = next((a or b for a, b in _COHORT.findall(question)), None)
            cohort = int(cohort) if cohort else None
            form = self.policy_rules.form(topic, cohort=cohort)
            values = found.get("values") if found.get("topic") == topic else None
            if values is None:
                from campus247.domain.policy_rules.match import extract_values
                values, _ = extract_values(question, form["fields"])
            values = {**labelled_values(question, form["fields"]), **(values or {})}
            found = {**found, "topic": topic, "values": values}
            result = self.policy_rules.evaluate(topic, values or {}, cohort=cohort)
            shared = self._shared_pairs(question, topic)
        except Exception:  # noqa: BLE001 -- input errors, missing topic: no rule block
            return None
        label = form.get("conclusion") or found.get("label") or topic
        link = "[Kiểm tra với số liệu khác](/policy/simulator)"
        # The word matcher above accepts two shared words, so "tổng bao nhiêu tín chỉ" met the honours rule. A block is
        # added only when the question is about the rule: its own figures plus at least one phrase of the rule, or, to
        # invite figures it did not give, three phrases (2026-12-14 cloud check: 0 of 35 unrelated questions reach 3).
        if result.get("outcome") in _RESULT_WORDS and found.get("values") and shared >= VALUES_MIN_PHRASES:
            labels = {f["var"]: f["label"] for f in form.get("fields", [])}
            used = ", ".join(f"{labels.get(k, k)} = {v}" for k, v in (result.get("inputs_used") or {}).items())
            return (f"**Kiểm theo quy tắc đã duyệt:** với số liệu bạn nêu ({used}), trường hợp này "
                    f"**{_RESULT_WORDS[result['outcome']]}** thuộc diện «{label}». Đây là kết quả tham khảo từ quy tắc, "
                    f"không thay quyết định của trường. {link}")
        if (result.get("outcome") == "UNDETERMINED" and result.get("reason") == "MISSING_INPUT" and result.get("missing")
                and shared >= OFFER_MIN_PHRASES):
            labels = {f["var"]: f["label"] for f in form.get("fields", [])}
            needed = ", ".join(dict.fromkeys(labels.get(k, "khóa học" if k == "student.cohort" else k)
                                             for k in result["missing"]))
            return (f"**Muốn biết trường hợp của bạn có thuộc diện «{label}» không?** Quy tắc đã duyệt cần thêm: {needed}. "
                    f"{link}")
        return None

    def _rule_check(self, turn, state):
        rules_mode = self.mode("rules")
        # A turn that asks the student what they mean has no answer for an offer to follow ("Câu hỏi chưa rõ … Muốn biết
        # trường hợp của bạn có thuộc diện … không?" asked two things at once).
        if rules_mode == "off" or state.draft is None or "AI_CLARIFICATION_REQUIRED" in state.errors:
            return state
        with span("execute_tool", "rules", **{"gen_ai.tool.name": "rule_check"}) as out:
            block = self.rule_result(turn.query)
            out["matched"] = block is not None
        if block is None:
            return state
        if rules_mode == "shadow":
            _LOG.warning("agent_shadow agent=rules blocks=1")
            return state
        return with_blocks(state, [block])
