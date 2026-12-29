"""A safe source-opening alternative when the existing history policy rejects text."""
import json
import re
from dataclasses import replace

from campus247.agent.state import AgentState, Route, Terminal
from campus247.application.retrieval.citations import CitationBundle
from campus247.application.retrieval.public_notice_contacts import (
    UNIT_MAILBOX,
    is_pinned_public_notice,
    public_notice_contact_redactor,
)
from campus247.domain.contact_values import EMAIL_PATTERN

_IN_SOURCE = "(địa chỉ ghi trong nguồn dẫn)"


def without_staff_mailboxes(result):
    """The answer with each mailbox that the history may not keep replaced by a pointer to the cited source that prints it.

    The history keeps shared mailboxes only (`UNIT_MAILBOX`); one address of a member of staff made the whole answer, with the office
    and the room it names, unshowable. The address stays out of the answer and the person opens the source for it.
    """
    printed = []
    for citation in result.citations:
        view = json.loads(citation.citation_json)
        if view.get("source_status") != "SYNTHETIC":
            # Some documents break an address at the "@" ("ks.phong@\nhuce.edu.vn"); the answer writes it joined.
            printed.append(re.sub(r"\s*@\s*", "@", str(view.get("quote") or "")))

    def pointer(match):
        address = match.group(0)
        return address if UNIT_MAILBOX.fullmatch(address) or not any(address in quote for quote in printed) else _IN_SOURCE
    return replace(result, content=EMAIL_PATTERN.sub(pointer, result.content))


def history_policy_alternative(state, result):
    text = "Nội dung này chưa thể hiển thị trong cuộc trò chuyện theo quy tắc lưu lịch sử hiện tại. Bạn có thể mở tài liệu gốc hoặc gửi yêu cầu hỗ trợ."
    if (isinstance(state, AgentState) and state.route == Route.GROUNDED_FAQ and state.terminal == Terminal.ANSWERED
            and state.draft and state.draft.is_grounded and state.draft.gate_decision == "grounded"
            and state.tool_flow and result.response_class == "grounded_answer"):
        bundle = CitationBundle.build(state.tool_flow.candidates)
        redact = public_notice_contact_redactor(bundle)
        contacts = [r for r in bundle.citations.values() if is_pinned_public_notice(r) and redact(r.content_text) != r.content_text]
        if len(contacts) == 1:
            record = contacts[0]
            location = f" ở trang {record.page_start}" if type(record.page_start) is int and record.page_start > 0 else ""
            text = f"Bạn có thể xem số điện thoại/email liên hệ{location} trong [thông báo HUCE gốc]({record.publication.publisher_uri})."
    return replace(result, status="abstained", response_class="safe_refusal", content=text, citations=())
