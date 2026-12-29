"""Routes of the lecture assistant (feature `learning.study_assistant`).

  POST /v1/learning/versions/{version_id}/study-questions   a question on a lecture (student or lecturer of the class)
  GET  /v1/learning/versions/{version_id}/study-insights    pages students asked about, k >= 5 (lecturer of the class)
  POST /v1/learning/versions/{version_id}/study-reports     "this answer is wrong", by a student who got one (counts only)
  PUT  /v1/learning/materials/{material_id}/study-assistant switch it on/off per material (preview + confirmation)
"""
from typing import Annotated, Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from campus247.application.learning.study_assistant import STUDY_MODES

Mode = Literal["ask", "explain", "example", "summary", "quiz", "check", "hint"]
assert set(Mode.__args__) == set(STUDY_MODES)


class StudyTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["student", "assistant"]
    text: Annotated[str, StringConstraints(max_length=6000)]


class StudyQuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "ask"
    question: Annotated[str, StringConstraints(max_length=2000)] = ""
    page_no: int = Field(strict=True, ge=1, le=500)
    quote: Annotated[str, StringConstraints(max_length=2000)] | None = None
    history: list[StudyTurn] = Field(default_factory=list, max_length=12)
    scope: Literal["page", "section", "document"] = "page"
    student_answer: Annotated[str, StringConstraints(max_length=2000)] | None = None


class StudyReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pages: list[Annotated[int, Field(strict=True, ge=1, le=500)]] = Field(min_length=1, max_length=5)


def study_input_models(model):
    return {
        "study-assistant-settings": model("LearningStudyAssistantSettings", revision=(int, Field(strict=True, ge=0)),
                                          enabled=(bool, Field(strict=True)),
                                          modes=(list[Mode], Field(min_length=1, max_length=len(STUDY_MODES)))),
    }


def register_study_routes(router, read_endpoint, write_endpoint, actor, service):
    router.add_api_route("/versions/{version_id}/study-insights", read_endpoint("study_insights", "version_id"),
                         methods=["GET"], name="learning_study_insights")
    router.add_api_route("/materials/{material_id}/study-assistant", write_endpoint("study-assistant-settings", "material_id"),
                         methods=["PUT"], name="learning_study-assistant-settings")

    @router.post("/versions/{version_id}/study-questions", name="learning_study_question")
    async def ask(version_id: str, request: Request, body: StudyQuestionInput):
        current = actor(request, write=True)
        result = await service.study_ask(current, version_id, body.model_dump(), still_valid=lambda: actor(request, write=True))
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @router.post("/versions/{version_id}/study-reports", name="learning_study_report")
    async def report(version_id: str, request: Request, body: StudyReportInput):
        current = actor(request, write=True)
        result = await service.study_report(current, version_id, body.pages, still_valid=lambda: actor(request, write=True))
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
