"""Audit 16/12: /v1/knowledge/platform/availability answered every visitor with the model usage counters and the source
backlog. A visitor now gets whether the assistant answers; a knowledge administrator still gets the operating figures."""
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from campus247.application.knowledge.platform_models import PlatformError
from campus247.presentation.knowledge_platform import create_knowledge_platform_router

FULL = {"ready": True, "serving_documents": 114, "answering_available": True, "generation": 31, "message": "m", "identity": "i",
        "model_budget": {"usage_counts": {"tokens": 4170878}}, "pending_versions": 128, "unserved_sources": 17}


def app_for(identity):
    async def availability():
        return dict(FULL)

    def admin(actor):
        if actor != "admin":
            raise PlatformError(403, "KNOWLEDGE_FORBIDDEN", "no")

    platform = SimpleNamespace(availability=availability, admin=admin, repo=SimpleNamespace(tenant="t"), storage=SimpleNamespace())
    app = FastAPI()

    @app.middleware("http")
    async def who(request: Request, call_next):
        if identity:
            request.state.identity = identity
        return await call_next(request)

    app.include_router(create_knowledge_platform_router(platform, SimpleNamespace(), lambda actor: None))
    return app


def test_a_visitor_sees_only_the_public_part(monkeypatch):
    import campus247.presentation.knowledge_platform as module

    def current(request):  # stands in for the identity middleware: a plain marker instead of a signed session
        identity = getattr(request.state, "identity", None)
        if identity is None:
            raise PermissionError("signed out")
        return identity

    monkeypatch.setattr(module, "get_current_identity", current)
    seen = TestClient(app_for(None)).get("/v1/knowledge/platform/availability").json()
    assert seen == {"ready": True, "answering_available": True, "serving_documents": 114, "generation": 31, "message": "m", "identity": "i"}
    student = TestClient(app_for("student")).get("/v1/knowledge/platform/availability").json()
    assert "model_budget" not in student and "pending_versions" not in student
    admin = TestClient(app_for("admin")).get("/v1/knowledge/platform/availability").json()
    assert admin == FULL
