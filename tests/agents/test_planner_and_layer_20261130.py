"""AG3 (ask + do planner) and AG2 (rule check) of the agent layer: plans are checked by code, nothing is ever written."""
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from campus247.agent.state import AgentState, DraftResponse, NormalizedTurn, Route, Terminal
from campus247.application.agents import planner, rule_reader
from campus247.application.agents.catalog import step_errors, tools_for
from campus247.application.agents.layer import AgentLayer, conclusion_question, conclusion_text
from campus247.application.conversation.stream_result import _agent_blocks
from campus247.application.policy_rules.service import PolicyRulesService
from campus247.domain.policy_rules.variables import load_vocabulary

ROOT = Path(__file__).resolve().parents[2]
STUDENT = SimpleNamespace(roles=("STUDENT",), subject_id="s1")
ASK_DO = "Điều kiện bảo lưu kết quả học tập là gì, làm đơn bảo lưu luôn giúp em"


class Procedures:
    """from_text and catalog only; every write method fails the test."""
    def __init__(self, procedure_id="reserve-study"):
        self.calls = []
        self.procedure_id = procedure_id

    def from_text(self, identity, text, procedure_id=None, proposed=None):
        self.calls.append(text)
        if self.procedure_id is None and procedure_id is None:
            return {"procedure_id": None, "suggestions": [], "extracted": []}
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


def reading(**changes):
    return {"request": True, "action_quote": "làm đơn bảo lưu luôn giúp em", "procedure_id": "reserve-study",
            "question": "Điều kiện bảo lưu kết quả học tập là gì?", "values": [], **changes}


def test_a_model_reading_is_used_only_when_code_finds_it_in_the_turn():
    usable, plan = planner.checked_reading(reading(), ASK_DO, {"reserve-study"})
    assert usable and plan.source == "model" and plan.procedure == "reserve-study"
    assert [s.tool for s in plan.steps] == ["answer_question", "procedure_prepare"]
    assert planner.checked_reading(reading(request=False), ASK_DO, {"reserve-study"}) == (True, None)    # read, and nothing is asked for
    for raw in (reading(procedure_id="submit-everything"),            # not in the catalog
                reading(action_quote="gửi đơn thôi học giúp em"),     # not in the turn
                {"steps": []}, {"request": "yes"}, None):
        assert planner.checked_reading(raw, ASK_DO, {"reserve-study"}) == (False, None)
    # A question with a figure or a subject the person did not write is replaced by their own words.
    for invented in ("Điều kiện bảo lưu K68 năm 2026 là gì?", "Học phí ký túc xá tháng này bao nhiêu"):
        _, plan = planner.checked_reading(reading(question=invented), ASK_DO, {"reserve-study"})
        assert "Điều kiện bảo lưu kết quả học tập là gì" in plan.steps[0].arguments["question"]
    _, plan = planner.checked_reading(reading(values=[{"field": "semester", "quote": "học kỳ 2"}, {"field": "x", "quote": "bảo lưu"}]), ASK_DO,
                                      {"reserve-study"})
    assert plan.values == {"x": "bảo lưu"}                            # a value that is not verbatim is dropped


@pytest.mark.parametrize("turn_text, quote, asked", [
    ("Viết giúp em đơn xin chuyển lớp", "Viết giúp em đơn xin chuyển lớp", True),
    ("viet ho em don phuc khao voi", "viet ho em don phuc khao", True),
    ("Không cần viết đơn giúp em, chỉ hỏi lệ phí thôi", "viết đơn giúp em", False),
    ("Em chưa muốn làm đơn bảo lưu", "làm đơn bảo lưu", False),
    ("Bạn em nhờ viết giúp đơn bảo lưu có được không?", "viết giúp đơn bảo lưu", False),
    ("Em đã nộp đơn phúc khảo rồi, bao giờ có kết quả?", "nộp đơn phúc khảo", False),
    ("Làm đơn bảo lưu có cần chữ ký phụ huynh không?", "Làm đơn bảo lưu", False),
])
def test_a_request_is_not_a_refusal_a_report_somebody_elses_or_a_question(turn_text, quote, asked):
    assert planner.is_request(quote, turn_text) is asked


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
async def test_the_model_is_asked_only_for_a_turn_with_a_request_in_sight_and_a_bad_reading_falls_back_to_code():
    catalog = Procedures().catalog()["items"]
    gateway, seen = PlanGateway({"steps": [{"tool": "procedure_submit", "arguments": {"run_id": "r"}}]}), {}
    assert await planner.plan("Học phí K68 là bao nhiêu?", ("STUDENT",), gateway, procedures=catalog, outcome=seen) is None
    assert gateway.requests == [] and seen == {"source": "gate"}
    fallback = await planner.plan(ASK_DO, ("STUDENT",), gateway, procedures=catalog, outcome=seen)
    assert fallback.source == "code" and len(gateway.requests) == 1 and seen == {"source": "code"}
    read = await planner.plan(ASK_DO, ("STUDENT",), PlanGateway(reading()), procedures=catalog, outcome=seen)
    assert read.source == "model" and seen == {"source": "model"}


@pytest.mark.parametrize("turn, asks", [
    ("Cho em làm đơn tạm dừng học từ kỳ sau, lý do đi nghĩa vụ quân sự", True), ("lam don tam dung hoc giup em", True), ("Em muốn dừng học một kỳ, làm đơn giúp em", True),
    ("Đừng làm đơn giúp em", False), ("dung lam don giup em", False), ("Khoan, đừng nộp đơn hộ em", False)])
def test_stopping_ones_studies_is_not_refusing_help(turn, asks):
    quote = turn.split(", ")[-1] if "giúp em" in turn.split(", ")[-1] else turn.split(", ")[0]
    assert planner.is_request(quote, turn) is asks


@pytest.mark.asyncio
async def test_a_model_that_sees_no_request_does_not_overrule_a_plain_one():
    asks = "Phí phúc khảo bao nhiêu ạ, nếu rẻ thì viết đơn hộ em luôn"
    plan = await planner.plan(asks, ("STUDENT",), PlanGateway(reading(request=False)), procedures=[])
    assert plan.source == "code" and [s.tool for s in plan.steps] == ["answer_question", "procedure_prepare"]
    for asked in ("Cần bảng điểm gấp để nộp hồ sơ xin việc, quy trình xin ở phòng đào tạo ra sao?", "Đừng làm đơn vội, cho em hỏi bảo lưu có mất học bổng không",
                  "Bạn em nhờ người khác viết đơn bảo lưu giúp, có được không?"):
        assert not planner.plain_request(asked), asked


def test_a_reason_too_short_for_the_form_goes_in_with_its_clause():
    turn = "Em muốn dừng học một kỳ để chữa bệnh, bạn lập hồ sơ giúp em với"
    assert planner.clause_with("chữa bệnh", turn) == "Em muốn dừng học một kỳ để chữa bệnh" and planner.clause_with("không có", turn) == "không có"


def test_a_paper_to_be_issued_opens_the_gate():
    assert planner.worth_planning("cap ho em giay xac nhan sinh vien, co mat phi khong") and not planner.worth_planning("ai cấp bằng tốt nghiệp")


@pytest.mark.parametrize("turn, planned", [
    ("Viết giúp em bài luận về Triết học Mác", False), ("giai ho em bai tap giai tich", False), ("Làm giúp mình slide thuyết trình môn Kết cấu", False),
    ("Hủy giúp em lớp học phần Kết cấu thép", True), ("Viết giúp em đơn xin hoãn nộp đồ án", True), ("Bạn đặt phòng họp nhóm giúp mình", True)])
def test_work_of_a_course_is_no_matter_for_a_form(turn, planned):
    usable, plan = planner.checked_reading({"request": True, "action_quote": turn, "procedure_id": planner.NONE, "question": "", "values": []}, turn, set())
    assert usable and (plan is not None) is planned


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
async def test_a_turn_that_only_asks_for_the_work_gets_the_prepared_procedure_instead_of_a_refusal():
    def pointer(t):
        return AgentState(request=t, terminal=Terminal.SAFE_FAILURE, errors=("OPERATIONAL_CAPABILITY_UNAVAILABLE",),
                          draft=DraftResponse(text="Trợ lý không làm được việc này."))

    async def base(t):
        return pointer(t)
    ask = "Làm đơn bảo lưu giúp em"
    gateway = PlanGateway(reading(action_quote=ask, question=""))
    layer = AgentLayer(procedures=Procedures(), gateway=gateway, mode=lambda name: "on" if name == "planner" else "off")
    state = await layer.run(turn(ask), STUDENT, base)
    assert "«Bảo lưu kết quả học tập»" in state.draft.text and "không làm được" not in state.draft.text
    assert state.terminal is Terminal.ANSWERED and state.errors == ()


@pytest.mark.asyncio
async def test_a_missed_session_is_not_prepared_as_a_leave_of_absence():
    procedures = Procedures(None)
    procedures.catalog = lambda: {"items": [{"id": "leave-of-absence", "title": "Nghỉ học tạm thời", "description": "Xin nghỉ học tạm thời."}]}
    procedures.from_text = lambda identity, text, procedure_id=None, proposed=None: {"procedure_id": procedure_id, "suggestions": [], "extracted": [],
        "elsewhere": None if procedure_id else {"procedure_id": "leave-of-absence", "title": "Xin nghỉ một buổi học ở trang của lớp", "href": "/classes"}}
    ask = "Làm đơn xin nghỉ học hôm nay giúp em"
    for gateway in (None, PlanGateway(reading(action_quote=ask, question="", procedure_id="leave-of-absence"))):
        layer = AgentLayer(procedures=procedures, gateway=gateway, mode=lambda name: "on" if name == "planner" else "off")
        state, _ = await run(layer, ask)
        assert "procedure=" not in _agent_blocks(state), gateway
    assert "[Xin nghỉ một buổi học ở trang của lớp](/classes)" in _agent_blocks(state)


@pytest.mark.asyncio
async def test_work_with_no_online_procedure_points_to_the_page_that_does_it():
    ask = "Đặt giúp em một phòng học nhóm chiều thứ sáu"
    layer = AgentLayer(procedures=Procedures(None), mode=lambda name: "on" if name == "planner" else "off",
                       gateway=PlanGateway(reading(action_quote=ask, question="", procedure_id="NONE")))
    state, _ = await run(layer, ask)
    assert "[Phòng học](/rooms)" in _agent_blocks(state) and "procedure=" not in _agent_blocks(state)


@pytest.mark.asyncio
async def test_a_non_student_is_never_planned_for():
    layer = AgentLayer(procedures=Procedures(), mode=lambda name: "on")
    seen = []

    async def base(t):
        seen.append(t.query)
        return answered("x")(t)
    await layer.run(turn(ASK_DO), SimpleNamespace(roles=("LECTURER",)), base)
    assert seen == [ASK_DO]


class Published:
    """The rules of config/policy as published records (no database)."""
    def current_records(self):
        bodies = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "config/policy/rules").glob("*.json"))]
        return [{"body": b.get("body", b), "version": 1, "status": "PUBLISHED", "content_sha256": "0" * 64, "release_id": "r",
                 "graph_version": "g"} for b in bodies]

    def bump(self, *_):
        pass


def rules():
    return PolicyRulesService(Published(), load_vocabulary(ROOT / "config/policy/variables.toml"), lambda unit: None)


def read_as(topic, *values):
    return PlanGateway({"topic": topic, "values": [{"var": v, "value": x, "quote": q} for v, x, q in values]})


@pytest.mark.asyncio
async def test_a_published_rule_concludes_with_the_figures_the_person_stated():
    question = "Kỳ này em rớt 60% số tín chỉ đăng ký, em có bị cảnh báo học tập không?"
    gateway = read_as("ACADEMIC_WARNING", ("semester.failed_credit_ratio", 60, "rớt 60% số tín chỉ"))
    layer = AgentLayer(policy_rules=rules(), gateway=gateway, mode=lambda name: "on" if name == "rules" else "off")
    state, _ = await run(layer, question)
    shown = _agent_blocks(state)
    assert "**bị cảnh báo học tập cuối học kỳ chính**" in shown and "60%; mốc của quy định: lớn hơn 50%" in shown
    assert "Điều 11, Khoản 1, Điểm a" in shown and "kết quả tham khảo" in shown and "/policy/simulator" in shown
    assert len(gateway.requests) == 1


@pytest.mark.asyncio
async def test_a_double_negative_conclusion_is_stated_plainly():
    layer = AgentLayer(policy_rules=rules(), mode=lambda name: "on",
                       gateway=read_as("ATTENDANCE_REQUIREMENT", ("attendance.absent_ratio", 25, "nghỉ không phép 25%")))
    text = await layer.rule_answer("Em nghỉ không phép 25% số tiết của môn thì có bị điểm F không?")
    assert "trường hợp này **bị điểm F do nghỉ học quá mức cho phép**" in text and "Không bị" not in text
    assert conclusion_text("Không bị điểm F do nghỉ học", "SATISFIED") == "**không bị điểm F do nghỉ học**"
    assert conclusion_text("Hạng tốt nghiệp bị giảm", "NOT_SATISFIED") == "**không** thuộc diện «Hạng tốt nghiệp bị giảm»"
    assert conclusion_question("Thuộc diện buộc thôi học") == "có thuộc diện buộc thôi học không"
    assert conclusion_question("Không bị điểm F do nghỉ học") == "có bị điểm F do nghỉ học không"
    assert conclusion_question("Hạng tốt nghiệp bị giảm") == "có thuộc diện «Hạng tốt nghiệp bị giảm» không"


@pytest.mark.asyncio
async def test_a_conclusion_says_which_cohorts_it_is_for_and_none_is_given_for_an_earlier_one():
    """Điều 20: the regulation covers cohorts admitted from 2022 (K67)."""
    layer = AgentLayer(policy_rules=rules(), mode=lambda name: "on",
                       gateway=read_as("ATTENDANCE_REQUIREMENT", ("attendance.absent_ratio", 25, "nghỉ không phép 25%")))
    ask = "Em {}nghỉ không phép 25% số tiết của môn thì có bị điểm F không?"
    scope = "áp dụng cho khóa 67 trở về sau (tuyển sinh từ năm 2022)"
    unnamed, covered, earlier = [await layer.rule_answer(ask.format(who)) for who in ("", "học K70, ", "học K66, ")]
    assert "**bị điểm F" in unnamed and scope in unnamed
    assert "**bị điểm F" in covered and scope not in covered
    assert "Chưa kết luận được cho khóa 66" in earlier and scope in earlier and "**bị điểm F" not in earlier and "Phòng Đào tạo" in earlier


@pytest.mark.asyncio
async def test_figures_that_do_not_decide_are_shown_back_with_what_is_missing():
    layer = AgentLayer(policy_rules=rules(), mode=lambda name: "on",
                       gateway=read_as("GRADUATION_ELIGIBILITY", ("gpa.cumulative", 2.5, "tích lũy 2,5")))
    text = await layer.rule_answer("Em tích lũy 2,5 thì đã đủ điều kiện xét công nhận tốt nghiệp chưa?")
    assert "điểm trung bình tích lũy: 2,5" in text and "chưa đủ để kết luận" in text and "mức kỷ luật hiện tại" in text
    assert "với số liệu bạn nêu, trường hợp này" not in text


@pytest.mark.asyncio
async def test_no_rule_block_when_the_model_reads_no_rule_and_code_decides_when_it_does_not_answer():
    question = "Em nợ 26 tín chỉ từ đầu khóa thì có bị cảnh báo học tập không?"
    none = AgentLayer(policy_rules=rules(), mode=lambda name: "on", gateway=PlanGateway({"topic": "NONE", "values": []}))
    assert await none._read_rule(question) == (None, "model")
    broken = AgentLayer(policy_rules=rules(), mode=lambda name: "on", gateway=PlanGateway({"nothing": 1}))
    assert await broken._read_rule(question) == (broken.rule_result(question), "code")
    ordinary = PlanGateway({"topic": "ACADEMIC_WARNING", "values": []})
    layer = AgentLayer(policy_rules=rules(), mode=lambda name: "on", gateway=ordinary)
    assert (await layer._read_rule("Học phí K70 năm 2026 là bao nhiêu?"))[1] == "gate" and ordinary.requests == []


@pytest.mark.parametrize("var, value, quote, question, why", [
    ("semester.failed_credit_ratio", 60, "rớt 60%", "Em rớt 60% số tín chỉ", None),
    ("semester.failed_credit_ratio", 70, "rớt 60%", "Em rớt 60% số tín chỉ", "NUMBER_NOT_IN_QUOTE"),
    ("semester.failed_credit_ratio", 60, "trượt 60%", "Em rớt 60% số tín chỉ", "QUOTE_NOT_IN_QUESTION"),
    ("semester.failed_credit_ratio", 50, "quá 50%", "Trượt quá 50% số tín chỉ thì sao", "A_RANGE"),
    ("attendance.absent_ratio", 10, "nghỉ 10 tiết", "Em nghỉ 10 tiết", "UNIT_MISMATCH"),
    ("attendance.absent_periods", 10, "nghỉ 10 buổi", "Em nghỉ 10 buổi", "UNIT_MISMATCH"),
    ("warnings.consecutive", 3, "ba lần liên tiếp", "Em bị cảnh báo ba lần liên tiếp", None),
    ("gpa.cumulative", 7.5, "tích lũy 7,5", "Em tích lũy 7,5", "OUT_OF_RANGE"),
    ("semester.is_first", True, "không phải kỳ đầu", "Đây không phải kỳ đầu của em", "POLARITY"),
    ("discipline.level", "WARNING", "kỷ luật cảnh cáo", "Em đang bị kỷ luật cảnh cáo", None),
])
def test_a_figure_is_kept_only_when_the_question_states_it(var, value, quote, question, why):
    known = {v["var"]: v for v in rules().reading_catalog()[1]}
    assert rule_reader.check_value({"value": value, "quote": quote}, known[var], question)[1] == why


@pytest.mark.parametrize("question, opens", [
    ("Tổng kết môn được 3,9 thì coi như rớt phải không ạ", True), ("em vang khong phep 12 tiet tren tong 45 tiet mon nay, co bi F khong", True),   # everyday words
    ("Điểm học phần Sức bền vật liệu của em là 3,9, em có đạt học phần không?", True),    # the course name stands between the score and the figure
    ("Học kỳ này em rớt 60% số tín chỉ, có bị cảnh báo học tập không?", True),
    ("Điểm học phần K69 xem ở đâu?", False), ("Thư viện mở cửa lúc 7 giờ?", False),
])
def test_the_rule_model_is_asked_only_when_a_figure_of_the_case_is_stated(question, opens):
    from campus247.application.agents.rule_reader import worth_reading
    rules = [{"label": "Đạt học phần", "description": "", "fields": [{"label": "Điểm học phần"}]},
             {"label": "Bị cảnh báo học tập", "description": "", "fields": [{"label": "Tỉ lệ tín chỉ không đạt"}]},
             {"label": "Không bị điểm F do nghỉ học quá mức cho phép", "description": "", "fields": [{"label": "Số tiết nghỉ"}]}]
    assert worth_reading(question, rules) is opens


@pytest.mark.parametrize("text, opens", [
    ("Hủy giúp em lớp học phần Kết cấu thép", True), ("rút hộ em môn Giải tích 2", True),
    ("Đăng ký học phần xong có đổi lớp được không?", False), ("Vì sao đơn xin chuyển ngành thường bị từ chối?", False),
])
def test_the_planner_model_is_asked_only_beside_a_request(text, opens):
    from campus247.application.agents.planner import worth_planning
    assert worth_planning(text) is opens


@pytest.mark.asyncio
async def test_without_figures_the_rule_says_what_it_needs_and_shadow_adds_nothing():
    layer = AgentLayer(policy_rules=rules(), mode=lambda name: "on")
    state, _ = await run(layer, "Thế nào thì bị cảnh báo học tập cuối học kỳ chính?")
    assert "cần thêm: " in _agent_blocks(state) and "điểm trung bình học kỳ" in _agent_blocks(state)
    shadow = AgentLayer(policy_rules=rules(), mode=lambda name: "shadow")
    state, _ = await run(shadow, "Thế nào thì bị cảnh báo học tập cuối học kỳ chính?")
    assert state.draft.agent_blocks == ()


def test_a_topic_is_found_by_shared_syllable_pairs_with_a_lead_and_values_by_field_name():
    from campus247.application.agents.layer import labelled_values

    class Topics:
        def match(self, text):
            return {"topic": None, "matches": [], "values": {}}

        def topics(self):
            return [{"topic": "ACADEMIC_WARNING", "label": "Bị cảnh báo học tập cuối học kỳ chính", "description": ""},
                    {"topic": "COURSE_PASS", "label": "Đạt học phần (điểm học phần từ 4,0 trở lên)", "description": ""}]
    layer = AgentLayer(policy_rules=Topics())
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
