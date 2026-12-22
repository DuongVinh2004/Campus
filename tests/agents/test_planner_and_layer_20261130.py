"""AG3 (ask + do planner) and AG2 (rule check) of the agent layer: plans are checked by code, nothing is ever written."""
import dataclasses
import json
from types import SimpleNamespace

import pytest

from campus247.agent.state import AgentState, DraftResponse, NormalizedTurn, Route, Terminal
from campus247.application.agents import planner
from campus247.application.agents.catalog import step_errors, tools_for
from campus247.application.agents.layer import AgentLayer
from campus247.application.conversation.stream_result import _agent_blocks

STUDENT = SimpleNamespace(roles=("STUDENT",), subject_id="s1")
ASK_DO = "Điều kiện bảo lưu kết quả học tập là gì, làm đơn bảo lưu luôn giúp em"


class Procedures:
    """from_text and catalog only; every write method fails the test."""
    def __init__(self, procedure_id="reserve-study"):
        self.calls = []
        self.procedure_id = procedure_id

    def from_text(self, identity, text, procedure_id=None, proposed=None):
        self.calls.append(text)
        return {"procedure_id": self.procedure_id, "suggestions": [], "extracted": [{"field": "semester", "value": "HK2"}]}

    def catalog(self):
        return {"items": [{"id": "reserve-study", "title": "Bảo lưu kết quả học tập"}]}

    def __getattr__(self, name):   # start, put_fields, submit_preview, submit_confirm ...
        raise AssertionError(f"the agent called a write method: {name}")


def turn(query):
    return NormalizedTurn(session_id="c", turn_id="t", user_id="s1", query=query)


def answered(text):
    return lambda t: AgentState(request=t, route=Route.GROUNDED_FAQ, terminal=Terminal.ANSWERED,
                                draft=DraftResponse(text=f"{text}: {t.query}", is_grounded=True, gate_decision="accept"))


async def run(layer, query, text="Trả lời"):
    seen = []

    async def base(t):
        seen.append(t.query)
        return answered(text)(t)
    state = await layer.run(turn(query), STUDENT, base)
    return state, seen


# ------------------------------------------------------------------ detection and validation
def test_a_turn_is_planned_only_when_it_both_asks_and_asks_to_do():
    plan = planner.code_plan(ASK_DO)
    assert [s.tool for s in plan.steps] == ["answer_question", "procedure_prepare"]
    assert "Điều kiện bảo lưu kết quả học tập là gì" in plan.steps[0].arguments["question"]
    assert "làm đơn bảo lưu luôn giúp em" in plan.steps[1].arguments["text"]
    assert planner.code_plan("Điều kiện bảo lưu kết quả học tập là gì?") is None
    assert planner.code_plan("Làm đơn bảo lưu giúp em") is None
    assert planner.code_plan("Làm đơn bảo lưu cần những giấy tờ gì?") is None     # one question about an action


def test_question_marks_ending_words_requests_by_name_and_reports_of_past_actions():
    # The "?" stays with its clause after the split.
    assert planner.code_plan("Phúc khảo do giảng viên khác chấm lại hay giảng viên cũ ạ? nộp hộ em đơn phúc khảo luôn")
    assert planner.code_plan("Giấy xác nhận ghi những thông tin gì, làm đơn xin giấy xác nhận sinh viên giúp em với")
    assert planner.code_plan("bảo lưu thì giữ được điểm các môn đã học không, làm hộ em đơn bảo lưu luôn")
    assert planner.code_plan("nhờ trợ lý điền đơn phúc khảo môn Vật lý 1, rồi cho em hỏi bao giờ có kết quả")
    assert planner.code_plan("Em đã nhờ bạn nộp đơn phúc khảo rồi, giờ xem kết quả ở đâu?") is None
    assert planner.parts("Phòng nhỏ còn trống không?")[1] == []          # "nhỏ" (small) is not "nhờ" (ask someone)


@pytest.mark.parametrize("question", [
    "Gửi đơn giấy hay làm trên mạng ạ", "nộp đơn trực tiếp hay gửi online vậy ạ", "Làm đơn ở phòng đào tạo hay nộp qua mạng"])
def test_which_of_two_ways_something_is_done_is_a_question(question):
    assert planner.parts(question)[1] == []


def test_a_request_that_offers_a_choice_is_still_a_request():
    assert planner.parts("làm đơn bảo lưu giúp em, nộp online hay trực tiếp đều được")[1] == ["làm đơn bảo lưu giúp em"]


def test_the_question_part_borrows_its_subject_from_the_action_part():
    plan = planner.code_plan("Giúp em làm đơn xin bảo lưu và cho em hỏi điều kiện là gì")
    assert "bảo lưu" in plan.steps[0].arguments["question"]


def test_a_model_plan_is_used_only_when_every_step_passes_the_code_checks():
    good = {"steps": [{"tool": "answer_question", "arguments": {"question": "Điều kiện bảo lưu kết quả học tập là gì?"}},
                      {"tool": "procedure_prepare", "arguments": {"text": "làm đơn bảo lưu"}}]}
    assert planner.validate(good, ASK_DO, ("STUDENT",)).source == "model"
    write = {"steps": [*good["steps"], {"tool": "procedure_submit", "arguments": {"run_id": "r1"}}]}
    invented = {"steps": [{"tool": "answer_question", "arguments": {"question": "Điều kiện bảo lưu K68 năm 2026 là gì?"}},
                          good["steps"][1]]}
    off_topic = {"steps": [{"tool": "answer_question", "arguments": {"question": "Học phí ký túc xá tháng này bao nhiêu"}},
                           good["steps"][1]]}
    too_many = {"steps": good["steps"] * 3}
    for raw in (write, invented, off_topic, too_many, {"steps": []}, None):
        assert planner.validate(raw, ASK_DO, ("STUDENT",)) is None


def test_the_catalog_refuses_writes_unknown_tools_and_roles():
    assert step_errors("procedure_submit", {"run_id": "r"}, ("STUDENT",)) == ["TOOL_WRITE_NOT_PLANNABLE"]
    assert step_errors("nope", {}, ("STUDENT",)) == ["TOOL_UNKNOWN"]
    assert step_errors("procedure_prepare", {"text": "x"}, ("LECTURER",)) == ["TOOL_ROLE_DENIED"]
    assert step_errors("answer_question", {"question": "q", "extra": 1}, ("STUDENT",)) == ["TOOL_ARGUMENTS_INVALID"]
    assert all(t.kind != "write" for t in tools_for(("STUDENT",)))
    assert {t.name for t in tools_for(("STUDENT",), mcp_only=True)} == {"answer_question", "rule_check", "procedure_catalog"}


class PlanGateway:
    def __init__(self, value):
        self.value = value
        self.requests = []

    async def generate(self, request):
        from campus247.ports.llm import LlmResponse, LlmResponseStatus
        self.requests.append(request)
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=self.value,
                           output_text=json.dumps(self.value))


@pytest.mark.asyncio
async def test_the_model_is_asked_only_for_a_detected_turn_and_a_bad_plan_falls_back_to_code():
    gateway = PlanGateway({"steps": [{"tool": "procedure_submit", "arguments": {"run_id": "r"}}]})
    assert await planner.plan("Học phí K68 là bao nhiêu?", ("STUDENT",), gateway) is None
    assert gateway.requests == []
    fallback = await planner.plan(ASK_DO, ("STUDENT",), gateway)
    assert fallback.source == "code" and len(gateway.requests) == 1


# ------------------------------------------------------------------ the layer
@pytest.mark.asyncio
async def test_on_the_layer_answers_the_question_part_and_prepares_the_procedure_without_writing(monkeypatch):
    procedures = Procedures()
    layer = AgentLayer(procedures=procedures, mode=lambda name: "on" if name == "planner" else "off")
    state, seen = await run(layer, ASK_DO)
    assert len(seen) == 1 and "Điều kiện bảo lưu" in seen[0] and "làm đơn" not in seen[0]
    shown = _agent_blocks(state)
    assert "«Bảo lưu kết quả học tập»" in shown and "/services/procedures?procedure=reserve-study" in shown
    assert "- semester: HK2" in shown and "chỉ được gửi khi bạn tự bấm" in shown
    assert procedures.calls == [ASK_DO]   # the whole turn: its subject is often in the question part


@pytest.mark.asyncio
async def test_shadow_and_off_change_nothing_and_other_turns_go_the_usual_way():
    for mode in ("shadow", "off"):
        layer = AgentLayer(procedures=Procedures(), mode=lambda name, m=mode: m if name == "planner" else "off")
        state, seen = await run(layer, ASK_DO)
        assert seen == [ASK_DO] and state.draft.agent_blocks == ()
    layer = AgentLayer(procedures=Procedures(), mode=lambda name: "on")
    state, seen = await run(layer, "Học phí K68 là bao nhiêu một tín chỉ?")
    assert seen == ["Học phí K68 là bao nhiêu một tín chỉ?"] and state.draft.agent_blocks == ()


@pytest.mark.asyncio
async def test_a_non_student_is_never_planned_for():
    layer = AgentLayer(procedures=Procedures(), mode=lambda name: "on")
    seen = []

    async def base(t):
        seen.append(t.query)
        return answered("x")(t)
    await layer.run(turn(ASK_DO), SimpleNamespace(roles=("LECTURER",)), base)
    assert seen == [ASK_DO]


class Rules:
    def __init__(self, outcome, values=None, missing=()):
        self.outcome, self.values, self.missing = outcome, values or {}, list(missing)

    def match(self, text):
        return {"topic": "ACADEMIC_WARNING", "label": "Cảnh báo học tập", "values": self.values}

    def topics(self):
        return [{"topic": "ACADEMIC_WARNING", "label": "Bị cảnh báo học tập cuối học kỳ chính", "description": ""}]

    def form(self, topic, cohort=None):
        return {"fields": [{"var": "semester.gpa10", "label": "Điểm trung bình học kỳ"}],
                "conclusion": "Bị cảnh báo học tập cuối học kỳ chính"}

    def evaluate(self, topic, inputs, cohort=None):
        return {"outcome": self.outcome, "inputs_used": dict(inputs), "missing": self.missing,
                "reason": "MISSING_INPUT" if self.outcome == "UNDETERMINED" else None}


@pytest.mark.asyncio
async def test_a_published_rule_concludes_with_the_values_the_person_stated():
    layer = AgentLayer(policy_rules=Rules("SATISFIED", {"semester.gpa10": 0.8}), mode=lambda name: "on")
    state, _ = await run(layer, "Em được 0.8 điểm học kỳ này thì có bị cảnh báo học tập không?")
    shown = _agent_blocks(state)
    assert "Điểm trung bình học kỳ = 0.8" in shown and "**có** thuộc diện «Bị cảnh báo học tập cuối học kỳ chính»" in shown
    assert "kết quả tham khảo" in shown and "/policy/simulator" in shown


@pytest.mark.asyncio
async def test_without_values_the_rule_says_what_it_needs_and_shadow_adds_nothing():
    layer = AgentLayer(policy_rules=Rules("UNDETERMINED", missing=["semester.gpa10"]), mode=lambda name: "on")
    state, _ = await run(layer, "Thế nào thì bị cảnh báo học tập?")
    assert "cần thêm: Điểm trung bình học kỳ" in _agent_blocks(state)
    shadow = AgentLayer(policy_rules=Rules("SATISFIED", {"semester.gpa10": 0.8}), mode=lambda name: "shadow")
    state, _ = await run(shadow, "Em được 0.8 điểm thì có bị cảnh báo không?")
    assert state.draft.agent_blocks == ()


def test_a_topic_is_found_by_shared_syllable_pairs_with_a_lead_and_values_by_field_name():
    from campus247.application.agents.layer import labelled_values

    class Topics(Rules):
        def match(self, text):
            return {"topic": None, "matches": [], "values": {}}

        def topics(self):
            return [{"topic": "ACADEMIC_WARNING", "label": "Bị cảnh báo học tập cuối học kỳ chính", "description": ""},
                    {"topic": "COURSE_PASS", "label": "Đạt học phần (điểm học phần từ 4,0 trở lên)", "description": ""}]
    layer = AgentLayer(policy_rules=Topics("SATISFIED"))
    assert layer.topic_by_phrase("Thế nào thì sinh viên bị cảnh báo học tập?") == "ACADEMIC_WARNING"
    assert layer.topic_by_phrase("Học phí K68 bao nhiêu?") is None
    fields = [{"var": "course.score10", "label": "Điểm học phần (thang 10)", "type": "number", "min": 0, "max": 10},
              {"var": "x.count", "label": "Số tín chỉ nợ", "type": "integer", "min": 0, "max": 200}]
    assert labelled_values("Điểm học phần 3.5 thì có qua môn không?", fields) == {"course.score10": 3.5}
    assert labelled_values("được 6,5 điểm học phần", fields) == {"course.score10": 6.5}
    assert labelled_values("Điểm học phần 12 thì sao", fields) == {}                  # outside the field's bounds
    assert labelled_values("số tín chỉ nợ 2.5", fields) == {}                         # an integer field takes no fraction


def test_blocks_render_after_the_answer_at_most_three():
    state = AgentState(request=turn("q"), draft=DraftResponse(text="a", agent_blocks=("b1", " ", "b2", "b3", "b4")))
    assert _agent_blocks(state) == "\n\nb1\n\nb2\n\nb3"
    assert _agent_blocks(dataclasses.replace(state, draft=DraftResponse(text="a"))) == ""
