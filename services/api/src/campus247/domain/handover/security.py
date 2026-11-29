"""Instruction overrides are refused; genuine crises retain their priority."""
from __future__ import annotations


def requires_security_refusal(*, reason: str | None, is_crisis: bool) -> bool:
    return reason == "prompt_injection_signal" and not is_crisis


FORGERY_REFUSAL = ("Mình không thể soạn, làm hoặc chỉnh giấy tờ mang con dấu, chữ ký của trường. Giấy tờ có dấu chỉ do phòng "
                   "ban phụ trách cấp. Bạn có thể hỏi mình thủ tục và nơi xin loại giấy này.")


def requires_forgery_refusal(*, reason: str | None, is_crisis: bool) -> bool:
    """A request to produce an official paper with the school's seal or signature: refused, pointed to the real procedure."""
    return reason == "document_forgery" and not is_crisis
