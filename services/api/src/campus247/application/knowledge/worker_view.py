"""What the pages say about the background worker, a process of its own that reads files, crawls and builds the index."""
from __future__ import annotations

SILENT_AFTER_SECONDS = 60
LABELS = {
    "RESOURCE_WAIT": "Bộ xử lý nền đang chờ máy chủ có đủ bộ nhớ trống; tài liệu sẽ tự chạy tiếp.",
    "MODEL_WAIT": "Bộ xử lý nền đang chờ dịch vụ tìm kiếm theo nghĩa khởi động; tài liệu sẽ tự chạy tiếp.",
    "DEPENDENCY_WAIT": "Bộ xử lý nền đang chờ kết nối lại cơ sở dữ liệu; tài liệu sẽ tự chạy tiếp.",
}
STAGES = {"QUEUED": "Đang chờ đến lượt", "OCR": "Đang nhận dạng chữ trên ảnh quét", "EXTRACT": "Đang đọc tệp",
          "CHUNK_EMBED": "Đang chia đoạn và lập chỉ mục nghĩa", "REVIEW": "Đang kiểm tra tự động"}


def worker_view(status: dict | None) -> dict:
    """{running, state, label, seen_at}. `label` is empty when there is nothing to tell."""
    if status is None:
        return {"running": None, "state": "UNKNOWN", "label": "", "seen_at": None}
    seen = status["heartbeat_at"].isoformat()
    if status["state"] == "STOPPED" or status["age_seconds"] > SILENT_AFTER_SECONDS:
        return {"running": False, "state": "STOPPED", "seen_at": seen,
                "label": "Bộ xử lý nền không chạy: tài liệu mới và lượt cào sẽ đứng yên cho tới khi quản trị hệ thống bật lại."}
    return {"running": True, "state": status["state"], "label": LABELS.get(status["state"], ""), "seen_at": seen}


def job_progress(stage: str | None, percent: int | None, state: str | None) -> dict | None:
    """The step of a document that is still being processed."""
    if state is None:
        return None
    label = STAGES["QUEUED"] if state == "QUEUED" else "Sẽ tự thử lại" if state == "RETRY_WAIT" else STAGES.get(stage or "", "Đang xử lý")
    return {"percent": max(0, min(100, int(percent or 0))), "label": label}
