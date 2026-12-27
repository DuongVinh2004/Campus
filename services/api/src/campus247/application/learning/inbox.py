"""What the in-app bell says about an event in a class.

The learning page keeps its own list of updates, which a person sees only after opening it. The bell is on every page, so the
events somebody waits for are said there too: new material, an answer, a question to answer, a ticket to fill in. The rest stays
on the learning page.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlencode

from campus247.application.learning.links import learning_link

PREFERENCE = "learning"  # the switch in "Thông báo của tôi"


def _lecture_link(row: Mapping[str, Any]) -> str:
    more = {key: row[key] for key in ("page_no", "session_id") if row.get(key)}
    return "/learning?" + urlencode({"version_id": row["version_id"], **more})


def _question_link(row: Mapping[str, Any]) -> str:
    """The page opens "Hỏi đáp" on this question, or says that it is gone."""
    return _lecture_link(row) + (f"&question_id={row['question_id']}" if row.get("question_id") else "")


def _message(state: Mapping[str, Any], row: Mapping[str, Any]) -> tuple[str, str, str] | None:
    event = row.get("event_type", "MATERIAL_PUBLISHED")
    lecture = (state["materials"].get(row["material_id"]) or {}).get("title") or row["title"]
    where = f"“{lecture}”" + (f", trang {row['page_no']}" if row.get("page_no") else "")
    question = state["questions"].get(row.get("question_id") or "") or {}
    asker = question.get("author_id") == row["actor_id"]
    if event == "MATERIAL_PUBLISHED":
        return "Học liệu mới", f"Giảng viên vừa công bố {where}.", _lecture_link(row)
    if event == "QUESTION_CREATED":
        teaches = any(m["offering_id"] == row["offering_id"] and m["actor_subject_id"] == row["actor_id"] and m["role"] == "INSTRUCTOR"
                      for m in state["members"].values())
        # A classmate's question is on the learning page; the bell of the whole class is not the place for it.
        return ("Câu hỏi mới của lớp", f"{question.get('author_name') or 'Sinh viên'} hỏi về {where}.", _question_link(row)) if teaches else None
    if event == "QUESTION_REPLIED":
        return ("Câu hỏi của bạn có trả lời" if asker else "Người hỏi vừa viết tiếp", f"Về {where}.", _question_link(row))
    if event == "REPLY_ENDORSED":
        return "Giảng viên xác nhận câu trả lời của bạn", f"Về {where}.", _question_link(row)
    if event in {"QUESTION_REMOVED", "REPLY_REMOVED"}:
        what = "câu hỏi" if event == "QUESTION_REMOVED" else "câu trả lời"
        return f"Giảng viên đã gỡ {what} của bạn", f"Về {where}." + (f" Lý do: {row['reason']}" if row.get("reason") else ""), _lecture_link(row)
    if event == "PAGE_EXPLANATION_PUBLISHED":
        return "Lời giải mới của giảng viên", f"Về {where}.", _lecture_link(row)
    if event == "EXIT_TICKET_UPDATED":
        session = (state["sessions"].get(row["session_id"]) or {}).get("title") or "buổi học"
        return "Phiếu ra lớp", f"Có cập nhật cho “{session}”. Mở phiếu để xem.", learning_link(row, exit_ticket_id=row["exit_ticket_id"])
    if event == "MATERIAL_QUARANTINED":
        return "Tệp học liệu bị cách ly", f"{where} không qua lần quét an toàn mới nhất nên sinh viên không mở được. Hãy tải bản khác.", "/learning"
    return None


def inbox_messages(state: Mapping[str, Any], rows: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    messages = []
    for row in rows:
        said = _message(state, row)
        if said is not None:
            messages.append({"subject_id": row["actor_id"], "title": said[0], "body": said[1], "link": said[2]})
    return messages


__all__ = ["PREFERENCE", "inbox_messages"]
