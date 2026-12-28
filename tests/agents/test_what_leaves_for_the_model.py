"""Every request of a chat turn, as the provider would receive it, for sentences that carry personal data."""
import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from campus247.agent.state import NormalizedTurn
from campus247.application.agents.layer import AgentLayer
from campus247.bootstrap.app import create_app
from campus247.bootstrap.settings import Settings
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.llm.egress_policy import EgressPolicy
from campus247.infrastructure.llm.fake import DeterministicFakeProvider
from campus247.ports.identity import IdentityContext, IdentityRole


class Recorder:
    def __init__(self):
        self.inner, self.sent = DeterministicFakeProvider.default(), []

    async def generate(self, request):
        self.sent.append(json.dumps([request.system_instructions, list(request.input_items)], ensure_ascii=False))
        return await self.inner.generate(request)


SENTENCES = ["số em là 0912345678", "số em là 0912 345 678", "số em là 0912.345.678", "em là Nguyễn Văn An lớp 67PM2, mssv 0309867",
             "em tên Trần Thị Hoa, CCCD 001203004567", "mail a@huce.edu.vn", "MSV0309867 của em"]
PRIVATE = ("0912", "345 678", "345.678", "0309867", "001203004567", "a@huce", "Nguyễn Văn An")


@pytest.mark.parametrize("with_layer", [True, False])
@pytest.mark.parametrize("said", SENTENCES)
def test_no_request_of_the_turn_carries_what_identifies_the_person(said, with_layer):
    gateway, now = Recorder(), datetime.now(UTC)
    app = create_app(runtime_settings=Settings(_env_file=None), llm_gateway=gateway)
    if with_layer:
        app.state.agent_layer = AgentLayer(gateway=gateway)
    student = IdentityContext(generate_uuid7(), "ext:an", "test", (IdentityRole.STUDENT,), "Nguyễn Văn An", now, now + timedelta(hours=1), student_code="0309867")
    turn = NormalizedTurn(session_id=generate_uuid7(), turn_id=generate_uuid7(), user_id=student.subject_id, query=f"{said}, cho em hỏi học lại thì đóng học phí thế nào")
    asyncio.run(app.state.run_trusted_agent(turn, student))
    assert gateway.sent, "the turn did ask a model"
    for request in gateway.sent:
        assert not [p for p in PRIVATE if p in request]
        assert "học phí" in request
        EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", "messages": [{"role": "user", "content": request[:12000]}]})
