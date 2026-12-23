"""Read tools of the catalog, run for one identity (used by AG5 staff brief and the AG8 MCP server).

`answer_question` runs one full assistant turn (`app.state.run_trusted_agent`): safety, source authorization, deterministic
and semantic verification and the output guard are the chat's own; only the reply and its citations come back.
"""
from __future__ import annotations

import json

from campus247.domain.shared.values import generate_uuid7


async def answer_question(run_turn, identity, question: str) -> dict:
    from campus247.agent.state import NormalizedTurn
    from campus247.application.conversation.stream_result import StreamFailure, prepare_chat_result
    turn = NormalizedTurn(session_id=str(generate_uuid7()), turn_id=str(generate_uuid7()),
                          user_id=identity.subject_id, query=question[:600])
    state = await run_turn(turn, identity)
    try:
        result = prepare_chat_result(state)
    except StreamFailure:
        return {"response_class": "system_error", "text": "Chưa trả lời được lúc này.", "citations": []}
    citations = []
    for citation in getattr(result, "citations", None) or ():
        data = json.loads(citation.citation_json) if hasattr(citation, "citation_json") else {}
        citations.append({k: data.get(k) for k in ("source_title", "canonical_uri", "version_label", "source_status",
                                                   "locator", "quote") if k in data})
    return {"response_class": result.response_class, "text": result.content, "citations": citations}


async def rule_check(layer, question: str) -> dict:
    text = await layer.rule_answer(question) if layer is not None else None
    return {"text": text or "Chưa có quy tắc đã duyệt khớp với câu hỏi này, hoặc câu hỏi chưa nêu số liệu."}


def procedure_catalog(procedures) -> dict:
    items = [{"id": p["id"], "title": p["title"], "description": p.get("description", ""),
              "link": f"/services/procedures?procedure={p['id']}"} for p in (procedures.catalog()["items"] if procedures else ())]
    # Most MCP clients show the model only `text`; "OK" told it nothing.
    lines = [f"- {i['title']}: {i['description']} ({i['link']})" for i in items]
    return {"items": items, "text": "\n".join(["Thủ tục trực tuyến đang mở:", *lines]) if items else "Chưa có thủ tục trực tuyến nào."}
