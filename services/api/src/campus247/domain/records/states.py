"""The path of a class mark sheet and of a correction after publication."""
from __future__ import annotations

DRAFT, SUBMITTED, APPROVED, PUBLISHED, RETURNED = "DRAFT", "SUBMITTED", "APPROVED", "PUBLISHED", "RETURNED"
SHEET_STATES = {DRAFT: "Đang nhập", SUBMITTED: "Chờ duyệt", APPROVED: "Đã duyệt, chờ công bố", PUBLISHED: "Đã công bố", RETURNED: "Bị trả lại"}
EDITABLE = frozenset({DRAFT, RETURNED})
SENT = frozenset({SUBMITTED, APPROVED, PUBLISHED})  # attendance behind these marks is closed for the lecturer
MOVES = {
    "submit": (EDITABLE, SUBMITTED),
    "approve": (frozenset({SUBMITTED}), APPROVED),
    "return": (frozenset({SUBMITTED, APPROVED}), RETURNED),
    "publish": (frozenset({APPROVED}), PUBLISHED),
}

PROPOSED, AGREED, APPLIED, REFUSED, TAKEN_BACK = "PROPOSED", "APPROVED", "APPLIED", "REJECTED", "WITHDRAWN"
CHANGE_STATES = {PROPOSED: "Chờ duyệt", AGREED: "Đã duyệt, chờ áp dụng", APPLIED: "Đã áp dụng", REFUSED: "Không chấp nhận", TAKEN_BACK: "Người gửi đã rút"}
CHANGE_ORIGINS = {"ERROR": "Nhập sai", "APPEAL": "Kết quả phúc khảo", "COMPLETION": "Bổ sung điểm còn thiếu (I, X)",
                  "RECOGNITION": "Công nhận tín chỉ"}


def can_move(move: str, status: str) -> bool:
    return status in MOVES[move][0]
