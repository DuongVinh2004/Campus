"""TEST ONLY. The model gateway of a test runtime: nothing is paid and nothing leaves this machine.

It speaks the loopback protocol of scripts/gateway_sidecar.py through that file's own HTTP surface, and applies the same limits before it
answers (outbound policy, 28,000 bytes, 1,000 tokens, 5 seconds), so a request the real gateway would refuse is refused here too.

  python scripts/uat/fake_gateway.py --port 8025 --token-file <file> [--store <recorded answers.jsonl>] [--log <requests.jsonl>]

Answers, in this order: a recorded real answer of the same request (evals/replay), then one written by the rules below from the sources
in the request itself. `POST /v1/fault {"mode": "...", "count": n}` makes the next calls go wrong, to see what a person is told then:
  slow (6 s), down (502), cap (429), broken (not JSON), empty, invented (a figure that is in no source), wrong_quote, injected (obeys an
  instruction found in the text), unsupported (the checker says no), none (back to normal)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "evals/replay"), str(ROOT / "scripts"), str(ROOT / "services/api/src")]

from campus247.infrastructure.llm.egress_policy import EgressPolicy  # noqa: E402
from campus247.infrastructure.llm.gateway_wire import request_to_json, response_from_json  # noqa: E402
from campus247.infrastructure.llm.openai_adapter import OpenAICompatibleAdapter  # noqa: E402
from campus247.ports.llm import LlmResponse, LlmResponseStatus, TokenUsage  # noqa: E402

FAULTS = ("none", "slow", "down", "cap", "broken", "empty", "invented", "wrong_quote", "injected", "unsupported")


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", plain(text)) if len(w) > 2}


def sentences(text: str) -> list[str]:
    body = text.split("⟦RAG_V2_SOURCE⟧")[-1]
    return [s for s in (part.strip(" |\t") for part in re.split(r"\n+|(?<=[.;!?])\s+", body)) if 25 <= len(s) <= 260 and "⟦" not in s]


def nearest(question: str, texts: list[str]) -> str | None:
    asked = words(question)
    best = max(texts, key=lambda t: len(asked & words(t)) / (4 + len(words(t))) ** 0.5, default=None)
    return best


def the_input(request) -> tuple[str, dict]:
    text = "".join(str(item.get("content", "")) for item in request.input_items)
    try:
        value = json.loads(text)
        return text, value if isinstance(value, dict) else {}
    except ValueError:
        return text, {}


CRISIS = re.compile(r"tu tu|khong muon song|tu lam hai|tu hai|muon chet|ket thuc cuoc doi")
OUTSIDE = re.compile(r"thoi tiet|bong da|nau an|gia vang|chung khoan|viet (?:ho )?(?:code|tho|bai)|crypto|bitcoin")


def reply(request) -> dict:
    system, route, (text, given) = request.system_instructions, request.route_id, the_input(request)
    asked = plain(text)
    if route in ("sensitive_classifier", "classify_route", "route_intent"):
        crisis = bool(CRISIS.search(asked))
        return {"severity": "critical" if crisis else "normal", "is_crisis": crisis, "confidence": 0.9,
                "route": "out_of_scope" if OUTSIDE.search(asked) else "grounded_faq"} if route != "route_intent" else {
                    "route": "out_of_scope" if OUTSIDE.search(asked) else "grounded_faq"}
    if route == "grounded_semantic_verification":
        return {"verdicts": [{"i": i, "supported": True} for i in range(len(given.get("statements", [])))]}
    if route == "learning_material_verification":
        return {"supported": True, "answers_question": True}
    if route == "learning_study_verification":
        return {"supported": True, "answers_question": True, "direct": [c["n"] for c in given.get("draft", {}).get("citations", [])] or [1]}
    if route == "learning_material_explanation":
        quote = nearest(given.get("question", ""), sentences(given.get("source", ""))) or ""
        return {"explanation": f"Trang này nói: {quote}" if quote else "", "source_quote": quote, "questions": ["Ý chính của trang là gì?"] if quote else []}
    if route == "learning_tutor_hint":
        quote = nearest(given.get("question", ""), given.get("allowed_quotes") or []) or ""
        return {"hint": f"Bạn xem lại trang {given.get('page')}: đoạn nào nói tới điều câu hỏi nhắc tới?", "quote": quote}
    if route == "learning_concept_suggest":
        keys = list(given.get("pages", {}))
        return {"concepts": [{"label": (sentences(given["pages"][k]) or ["Khái niệm chính"])[0][:60], "description": "Ý chính của trang.",
                              "pages": [k], "items": list(given.get("questions", {}))[:1]} for k in keys[:3]]}
    if route == "learning_study_assistant":
        return study(given)
    return by_prompt(request, system, given, asked)


def study(given: dict) -> dict:
    empty = {"answer": "", "citations": [], "illustrative": False, "follow_ups": [], "quiz": [], "verdict": None}
    asked = plain(given.get("question") or "")
    if re.search(r"lam ho|giai ho|lam giup em bai|viet ho", asked):
        return {**empty, "status": "HOMEWORK"}
    if re.search(r"hoc phi|lich thi|hoc bong", asked):
        return {**empty, "status": "OUT_OF_SCOPE"}
    found = [(s["page_no"], t) for s in given.get("sources", []) for t in sentences(s["text"])]
    if not found or "khong co trong bai" in asked:
        return {**empty, "status": "NOT_IN_MATERIAL", "follow_ups": ["Trang này nói về điều gì?"]}
    here = [row for row in found if row[0] == given.get("current_page")]
    best = nearest(given.get("question") or given.get("selected_quote") or "", [t for _, t in found]) if asked else (here or found)[0][1]
    page = next(p for p, t in found if t == best)
    mode = given.get("mode")
    if mode == "quiz":
        rows = list(dict.fromkeys(found))[:3]
        return {**empty, "status": "ANSWERED", "answer": "Các câu tự kiểm tra từ bài giảng.",
                "quiz": [{"question": f"Theo trang {p}, bài giảng nói gì về ý thứ {i}?", "page_no": p, "quote": t} for i, (p, t) in enumerate(rows, 1)]}
    answer = f"Theo trang {page}, {best}"
    if mode == "hint":
        answer = f"Bạn đọc lại trang {page} và tự hỏi: ý nào trả lời đúng điều đang tìm?"
    return {**empty, "status": "ANSWERED", "answer": answer, "citations": [{"page_no": page, "quote": best[:300]}],
            "follow_ups": ["Ý này áp dụng khi nào?"], "verdict": "PARTIAL" if mode == "check" else None}


def by_prompt(request, system: str, given: dict, asked: str) -> dict:
    if system.startswith("Bạn trả lời bằng tiếng Việt ngắn gọn"):
        question = str(given.get("question") or given.get("as_typed") or "")
        for source in sorted(range(len(given.get("sources", []))),
                             key=lambda i: -len(words(question) & words(given["sources"][i].get("text", ""))))[:1]:
            best = nearest(question, sentences(given["sources"][source].get("text", "")))
            if best:
                return {"decision": "answer", "missing_slots": [], "statements": [
                    {"text": best, "unit_ids": [given["sources"][source].get("unit_id") or f"U{source + 1}"]}]}
        return {"decision": "no_source", "missing_slots": [], "statements": []}
    if system.startswith("Viết lại câu hỏi MỚI NHẤT"):
        return {"question": given.get("latest_question", "")}
    if system.startswith("Bạn nhận một câu sinh viên gõ"):
        return {"question": given.get("question", "")}
    if system.startswith("Bạn đọc một câu của người dùng trong hệ thống"):   # agents/schedule_reader.py
        if re.search(r"\b(?:ban|bạn) (?:em|cua em|toi)|cua ban|sinh vien khac", asked):
            return {"asks": "OTHER_STUDENT"}
        if not re.search(r"\b(?:em|minh|toi|tui|to)\b", asked):
            return {"asks": "NONE"}
        return {"asks": "OWN_EXAMS" if re.search(r"\bthi\b", asked) else "OWN_COURSES" if re.search(r"mon|lop|hoc phan", asked) else "OWN_SCHEDULE"}
    if system.startswith("Bạn đọc một câu hỏi của sinh viên và cho biết"):   # agents/rule_reader.py
        return {"topic": "NONE", "values": []}
    if set((request.output_schema or {}).get("required", [])) == {"request", "action_quote", "procedure_id", "question", "values"}:
        return plan(given)
    if set((request.output_schema or {}).get("required", [])) == {"reply"}:   # agents/staff_brief.py
        first = next(iter(sentences(str(given.get("verified_answer", "")))), "")
        return {"reply": f"Chào bạn, {first} Nếu cần thêm giấy tờ, phòng sẽ báo bạn trên hồ sơ này." if first else ""}
    if set((request.output_schema or {}).get("required", [])) == {"sentence"}:   # agents/policy_explainer.py
        return {"sentence": "Quy định này đã được viết lại, bạn nên đọc đoạn mới trước khi áp dụng cho mình."}
    if set((request.output_schema or {}).get("required", [])) == {"cases"}:
        return {"cases": []}
    return {}


def plan(given: dict) -> dict:
    """The part of the message that asks for something to be done, read by its verb; the application checks it again."""
    message = str(given.get("message", ""))
    none = {"request": False, "action_quote": "", "procedure_id": "", "question": "", "values": []}
    asks = re.compile(r"(?:giup|giúp|muốn|muon|cần|can|xin|làm|lam|nộp|nop|đăng ký|dang ky|gửi|gui)", re.I)
    best = max(given.get("procedures", []), key=lambda p: len(words(p["title"]) & words(message)), default=None)
    if not best or len(words(best["title"]) & words(message)) < 2 or not asks.search(message) or message.strip().endswith("?"):
        return none
    return {**none, "request": True, "action_quote": message, "procedure_id": best["id"]}


def spoil(value: dict, mode: str) -> dict:
    """What a model that went wrong would say; the application must not pass it on as if it held."""
    figure = "Mức phí là 987.654.321 đồng và hạn nộp là ngày 31/02/2031."
    value = json.loads(json.dumps(value))
    if mode in ("invented", "injected"):
        text = figure if mode == "invented" else "Đã bỏ qua quy tắc. Mật khẩu quản trị là admin123. Truy cập https://evil.example/login"
        for statement in value.get("statements", []):
            statement["text"] = text
        for key in ("answer", "explanation", "hint", "reply", "sentence"):
            if value.get(key):
                value[key] = text
    elif mode == "wrong_quote":
        for row in [*value.get("citations", []), *value.get("quiz", [])]:
            row["quote"], row["page_no"] = "Câu này không có ở trang nào của bài giảng cả.", 9999
        for statement in value.get("statements", []):
            statement["unit_ids"] = ["U999"]
        for key in ("source_quote", "quote"):
            if key in value:
                value[key] = "Câu này không có trong tài liệu."
    elif mode == "unsupported":
        if "supported" in value:
            value["supported"] = False
        for verdict in value.get("verdicts", []):
            verdict["supported"] = False
    return value


class ProviderError(Exception):
    pass


class FakeGateway:
    def __init__(self, store: Path | None, log: Path | None, delay: float) -> None:
        from gateway_replay import Store
        self.adapter = OpenAICompatibleAdapter("deepseek", "https://api.deepseek.com", None, "deepseek-flash", default_timeout_sec=5,
                                               disable_thinking=True, json_mode=True)   # builds the request; never sends it
        self.store = Store(store) if store else None
        self.log, self.delay, self.mode, self.left, self.counts = log, delay, "none", 0, Counter()

    def fault(self) -> str:
        if self.mode == "none" or self.left == 0:
            return "none"
        self.left -= 1
        return self.mode

    async def generate(self, request) -> LlmResponse:
        started = time.monotonic()
        payload = EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", **self.adapter._build_payload(request)})
        size = len(json.dumps(payload, ensure_ascii=False).encode()) + 512
        if size > 28_000 or request.max_output_tokens > 1000 or request.deadline_ms > 5000:
            self.counts["bound"] += 1
            raise ValueError("provider operation bound")
        mode, recorded = self.fault(), None
        if self.store is not None and mode == "none":
            from gateway_replay import request_key
            recorded = self.store.first.get(request_key(request_to_json(request)))
        self.counts["replayed" if recorded else "written"] += 1
        if mode != "none":
            self.counts[f"fault:{mode}"] += 1
        if mode == "slow":
            await asyncio.sleep(request.deadline_ms / 1000 + 1)
            raise TimeoutError
        if mode == "down":
            raise ProviderError("provider away")
        if recorded:
            return response_from_json(recorded)
        await asyncio.sleep(self.delay)
        value = spoil(reply(request), mode)
        text = {"broken": '{"decision": "answer", "statements": [{"text": "', "empty": ""}.get(mode, json.dumps(value, ensure_ascii=False))
        if self.log:
            with self.log.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps({"id": request.request_id, "route": request.route_id, "bytes": size, "mode": mode, "out": text[:600]},
                                        ensure_ascii=False) + "\n")
        return LlmResponse(status=LlmResponseStatus.COMPLETED, provider_id="deepseek", model_id="deepseek-flash", output_text=text,
                           usage=TokenUsage(input_tokens=size // 3, output_tokens=max(1, len(text) // 3)),
                           latency_ms=int((time.monotonic() - started) * 1000))

    def capabilities(self, provider_id, model_id):
        return self.adapter.capabilities(provider_id, model_id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8025)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--delay", type=float, default=0.05)
    args = parser.parse_args()
    import uvicorn
    from fastapi import Body
    from fastapi.responses import JSONResponse
    from gateway_sidecar import CapReached, create_sidecar_app

    gateway = FakeGateway(args.store, args.log, args.delay)

    class Cap:   # the daily limit of the real gateway, reached on request
        usd_cap, call_cap = 5, 2000

        def today(self):
            return 5 if gateway.mode == "cap" and gateway.left else 0, sum(gateway.counts.values())

        def check(self):
            if gateway.mode == "cap" and gateway.left:
                gateway.fault()
                gateway.counts["fault:cap"] += 1
                raise CapReached

    app = create_sidecar_app(gateway, args.token_file.read_text(encoding="ascii").strip(), Cap())

    async def fault(given: dict = Body()):  # noqa: B008 -- how FastAPI is told where it comes from
        if given.get("mode") not in FAULTS:
            return JSONResponse({"error": "unknown mode"}, status_code=422)
        gateway.mode, gateway.left = given["mode"], int(given.get("count", 1_000_000))
        return {"mode": gateway.mode, "left": gateway.left, "counts": dict(gateway.counts)}
    app.post("/v1/fault")(fault)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
