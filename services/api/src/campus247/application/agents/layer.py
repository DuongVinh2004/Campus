"""The agent layer around one chat turn: AG3 (ask + do) and AG2 (rule check with the person's own values).

It wraps the existing graph run (`base`) instead of changing it: every answer still comes out of the verified RAG path and the
output guard. What the layer adds is server text (`DraftResponse.agent_blocks`), shown after the answer:
  - AG3: the procedure that matches the action part, with the values the person wrote (verbatim) and a link to the procedure
    page, where the person checks every value and presses "Gửi hồ sơ". The layer never starts, fills or submits a procedure.
  - AG2: the result of a published executable rule (`policy_rules`, pure code) for the values the person stated, or the
    values still needed, labelled as a reference result with a link to the rule simulator.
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


def _roles(identity) -> tuple[str, ...]:
    return tuple(str(r) for r in getattr(identity, "roles", ()) or ())


def with_blocks(state, blocks):
    """The state with server-written blocks after its answer; unchanged when there is no draft to attach them to."""
    if not blocks or state.draft is None:
        return state
    draft = dataclasses.replace(state.draft, agent_blocks=(*state.draft.agent_blocks, *blocks))
    return dataclasses.replace(state, draft=draft)


class AgentLayer:
    def __init__(self, *, policy_rules=None, procedures=None, gateway=None, mode=agent_mode):
        self.policy_rules = policy_rules
        self.procedures = procedures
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
        return self._rule_check(turn, state)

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
        return ["**Việc bạn nhờ làm:** chưa có thủ tục trực tuyến cho việc này; bạn có thể gửi yêu cầu hỗ trợ ở "
                "[Dịch vụ](/services)."]

    # ------------------------------------------------------------------ AG2
    def rule_result(self, question: str) -> str | None:
        """Server text for a published rule that matches the question, or None (no rule, no values, or not decidable)."""
        if self.policy_rules is None:
            return None
        try:
            found = self.policy_rules.match(question)
            topic = found.get("topic")
            if not topic:
                return None
            cohort = next((a or b for a, b in _COHORT.findall(question)), None)
            cohort = int(cohort) if cohort else None
            form = self.policy_rules.form(topic, cohort=cohort)
            result = self.policy_rules.evaluate(topic, found.get("values") or {}, cohort=cohort)
        except Exception:  # noqa: BLE001 -- input errors, missing topic: no rule block
            return None
        label = form.get("conclusion") or found.get("label") or topic
        link = "[Kiểm tra với số liệu khác](/policy/simulator)"
        if result.get("outcome") in _RESULT_WORDS and found.get("values"):
            labels = {f["var"]: f["label"] for f in form.get("fields", [])}
            used = ", ".join(f"{labels.get(k, k)} = {v}" for k, v in (result.get("inputs_used") or {}).items())
            return (f"**Kiểm theo quy tắc đã duyệt:** với số liệu bạn nêu ({used}), trường hợp này "
                    f"**{_RESULT_WORDS[result['outcome']]}** thuộc diện «{label}». Đây là kết quả tham khảo từ quy tắc, "
                    f"không thay quyết định của trường. {link}")
        if result.get("outcome") == "UNDETERMINED" and result.get("reason") == "MISSING_INPUT" and result.get("missing"):
            labels = {f["var"]: f["label"] for f in form.get("fields", [])}
            needed = ", ".join(dict.fromkeys(labels.get(k, "khóa học" if k == "student.cohort" else k)
                                             for k in result["missing"]))
            return (f"**Muốn biết trường hợp của bạn có thuộc diện «{label}» không?** Quy tắc đã duyệt cần thêm: {needed}. "
                    f"{link}")
        return None

    def _rule_check(self, turn, state):
        rules_mode = self.mode("rules")
        if rules_mode == "off" or state.draft is None:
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
