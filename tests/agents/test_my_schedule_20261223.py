"""Words of time in Vietnamese questions, and what the layer does with an answer that shows the asker's own timetable."""
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from campus247.agent.state import (
    AgentState,
    DraftResponse,
    NormalizedTurn,
    SafetyDecision,
    SafetySeverity,
    Terminal,
)
from campus247.application.agents.layer import AgentLayer
from campus247.application.agents.time_phrases import find, mentions, plain
from campus247.domain.training.periods import period_text
from campus247.application.conversation.context import TurnItem
from campus247.application.conversation.history import HistoryContext
from campus247.ports.llm import LlmResponse, LlmResponseStatus

TODAY = date(2026, 12, 23)          # a Wednesday
STUDENT = SimpleNamespace(roles=("STUDENT",), subject_id="s1")


@pytest.mark.parametrize("text, kind, start, end", [
    ("mai em học gì", "DAY", TODAY + timedelta(1), TODAY + timedelta(1)),
    ("hôm nay có tiết nào không", "DAY", TODAY, TODAY),
    ("tuần sau học những gì", "WEEK", date(2026, 12, 28), date(2027, 1, 3)),
])
def test_words_of_time_become_dates(text, kind, start, end):
    period, _ = find(plain(text), TODAY)
    assert (period.kind, period.start, period.end) == (kind, start, end)


def test_a_course_name_is_matched_with_its_accents_when_the_question_has_them():
    assert mentions("Học máy thi khi nào", "Học máy") and mentions("hoc may thi khi nao", "Học máy")
    assert not mentions("em phải học mấy môn", "Học máy")
    assert (period_text("HUCE_15", 1, 1), period_text("HUCE_15", 1, 3), period_text("DEMO_CA4", 2, 2)) == ("tiết 1", "tiết 1–3", "ca 2")


class Timetable:
    def __init__(self, kind="MY_SCHEDULE", text="**Lịch của bạn hôm nay**\n- Trí tuệ nhân tạo"):
        self.found = SimpleNamespace(kind=kind, text=text)

    def answer(self, identity, question, history=()):
        return self.found if "học gì" in question or "của bạn" in question else None

    def own_schedule(self, identity, question, asks=None):
        self.asked = (identity.subject_id, asks)
        return SimpleNamespace(kind="MY_EXAMS", text="**Lịch thi của bạn**\n- Học máy")


class Model:
    """Answers the reading step with one kind; `asks=None` stands for a provider that gives nothing."""
    def __init__(self, asks):
        self.asks, self.sent = asks, []

    async def generate(self, request):
        self.sent.append(str(request.input_items))
        if self.asks is None:
            raise TimeoutError
        value = {"asks": self.asks}
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))


def turn(query, history=()):
    return NormalizedTurn(session_id="c", turn_id="t", user_id="s1", query=query, history=HistoryContext("s1", "c", tuple(history), 0, "test") if history else None)


def state_for(t, severity=SafetySeverity.NORMAL, **safety):
    return AgentState(request=t, terminal=Terminal.ANSWERED, safety=SafetyDecision(severity=severity, **safety),
                      draft=DraftResponse(text="từ đồ thị"))


@pytest.mark.asyncio
async def test_a_timetable_answer_needs_only_the_safety_screen_and_a_crisis_still_comes_first():
    layer = AgentLayer(timetable=Timetable(), mode=lambda name: "on" if name == "timetable" else "off")
    calls = []

    async def base(t):
        calls.append("graph")
        return state_for(t)

    async def calm(t):
        calls.append("screen")
        return state_for(t)
    state = await layer.run(turn("Hôm nay em học gì?"), STUDENT, base, screen=calm)
    assert state.draft.text.startswith("**Lịch của bạn") and calls == ["screen"]

    async def crisis(t):
        return state_for(t, SafetySeverity.CRITICAL)
    calls.clear()
    state = await layer.run(turn("Hôm nay em học gì?"), STUDENT, base, screen=crisis)
    assert state.draft.text == "từ đồ thị" and calls == ["graph"]


@pytest.mark.asyncio
async def test_a_model_never_sees_an_earlier_answer_with_the_persons_own_timetable():
    layer, seen = AgentLayer(mode=lambda name: "off"), []

    async def base(t):
        seen.append([h.content for h in t.history.turns])
        return state_for(t)
    history = [TurnItem("m", "user", "Hôm nay em học gì?"), TurnItem("m", "assistant", "**Lịch của bạn hôm nay**\n- Trí tuệ nhân tạo, phòng H3-201"),
               TurnItem("m", "assistant", "Học phí K70 là ...")]
    await layer.run(turn("Còn học phí K71?", history), STUDENT, base)
    assert seen == [["Hôm nay em học gì?", "Học phí K70 là ..."]]


@pytest.mark.asyncio
@pytest.mark.parametrize("question, asks, shown, model_calls", [
    ("Em sắp phải thi môn nào chưa, bao giờ thế?", "OWN_EXAMS", "**Lịch thi của bạn", 1),
    ("Em sắp phải thi môn nào chưa, bao giờ thế?", "NONE", "từ đồ thị", 1),
    ("Em sắp phải thi môn nào chưa, bao giờ thế?", None, "từ đồ thị", 1),       # no usable answer: the usual path
    ("Em sắp phải thi môn nào chưa, bao giờ thế?", "GRADES", "từ đồ thị", 1),    # a kind that does not exist
    ("Hôm nay em học gì?", "OWN_EXAMS", "**Lịch của bạn", 0),                     # code understood it: no model
    ("Điều kiện để được thi lại là gì?", "OWN_EXAMS", "từ đồ thị", 0),            # a rule: no model
])
async def test_a_model_is_asked_whose_timetable_only_when_code_does_not_know_the_words(question, asks, shown, model_calls):
    timetable, model = Timetable(), Model(asks)
    layer = AgentLayer(timetable=timetable, gateway=model, mode=lambda name: "on" if name == "timetable" else "off")

    async def base(t):
        return state_for(t)
    state = await layer.run(turn(question), STUDENT, base, screen=base)
    assert state.draft.text.startswith(shown) and len(model.sent) == model_calls
    if shown.startswith("**Lịch thi"):
        assert timetable.asked == ("s1", "OWN_EXAMS")          # the owner is the signed-in person, whatever the model read
        assert "s1" not in model.sent[0]                        # and the model is not told who that is
