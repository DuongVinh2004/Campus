"""What a file told the worker, turned into words for a reviewer and into the decision whether the document may go on."""
from datetime import UTC, datetime

import pytest

from campus247.application.knowledge import extraction_notes as notes
from campus247.application.knowledge.worker_view import job_progress, worker_view

TEXT = "Thông báo về mức học phí của sinh viên hệ chính quy trong năm học 2026-2027. " * 8


def page(number, text=TEXT, **more):
    return {"page": number, "text": text, **more}


def extraction(*pages, issues=(), found=()):
    return {"pages": list(pages), "issues": list(issues), "notes": list(found), "page_count": len(pages)}


def codes(settled):
    return [(note["page"], note["code"]) for note in settled["review_notes"]]


def test_a_letterhead_rule_a_table_or_a_picture_does_not_stop_a_document():
    settled = notes.settle(extraction(page(1), page(2), issues=[
        {"page": 1, "code": "GRAPHIC_RELATIONS_REQUIRES_REVIEW"}, {"page": 1, "code": "TABLE_CONDITIONS_REQUIRES_REVIEW"},
        {"page": 1, "code": "TABLE_GRID_LIMIT"}, {"page": 2, "code": "RASTER_COVERAGE_REQUIRES_REVIEW"}]))
    assert settled["issues"] == [] and codes(settled) == [(1, "TABLE"), (2, "PICTURE")]
    check = notes.assess(notes.summary(settled), direct=True)
    assert check["ok"] and not check["needs_person"]
    assert check["detail"].startswith("trang 1 có bảng") and "trang 2 có hình ảnh" in check["detail"]


def test_words_nobody_could_read_stop_the_document_with_the_reason():
    scan = notes.settle(extraction(page(1), page(2, "", needs_ocr="NO_TEXT_LAYER")))
    assert scan["issues"] == [{"page": 2, "code": "OCR_ENGINE_UNAVAILABLE"}]
    empty = notes.settle(extraction(page(None, "  \n ")))
    assert empty["issues"] == [{"page": None, "code": "NO_READABLE_TEXT"}]
    unknown = notes.settle(extraction(page(1), issues=[{"page": 1, "code": "SOMETHING_NEW"}]))
    assert unknown["issues"] == [{"page": 1, "code": "SOMETHING_NEW"}]  # a finding nobody has judged yet is not waved through


def test_a_recognised_page_needs_a_person_even_when_it_was_sent_for_direct_publication():
    settled = notes.settle(extraction(page(1), page(2, read_by="ocr", ocr_confidence=0.93), page(3, "", read_by="ocr", ocr_confidence=0.0),
                                      issues=[{"page": 2, "code": "RASTER_COVERAGE_REQUIRES_REVIEW"}]))
    assert settled["issues"] == [] and codes(settled) == [(2, "OCR"), (3, "EMPTY_SCAN")]
    result = notes.summary(settled)
    assert result["ocr"] == {"pages": [2], "confidence": 0.93, "lowest": 0.93}
    direct, reviewed = notes.assess(result, direct=True), notes.assess(result, direct=False)
    assert direct["ok"] and direct["needs_person"] and not reviewed["needs_person"]
    assert "trang 2 là ảnh quét" in direct["detail"] and "93%" in direct["detail"] and "trang 3 là hình ảnh không đọc được" in direct["detail"]


def test_a_scan_too_poor_to_trust_is_refused_with_advice():
    settled = notes.settle(extraction(page(1, read_by="ocr", ocr_confidence=0.52), page(2, TEXT * 3, read_by="ocr", ocr_confidence=0.71)))
    result = notes.summary(settled)
    assert result["ocr"]["confidence"] == pytest.approx(0.6625) and result["ocr"]["lowest"] == 0.52  # weighted by length
    check = notes.assess(result, direct=False)
    assert not check["ok"] and "thêm bản rõ hơn" in check["detail"]


def test_a_document_without_vietnamese_letters_is_pointed_out_and_an_old_job_is_left_alone():
    assert (None, "NO_VIETNAMESE") in codes(notes.settle(extraction(page(1, "Hoc phi nam hoc moi cua sinh vien " * 20))))
    assert (None, "NO_VIETNAMESE") not in codes(notes.settle(extraction(page(1))))
    assert notes.assess(None, direct=True) == notes.assess({"pages": 3}, direct=True) == {"ok": True, "detail": "", "needs_person": False}


@pytest.mark.parametrize("pages,text", [([1], "trang 1"), ([1, 2, 3, 7], "trang 1–3, 7"), ([2, 4, 6], "trang 2, 4, 6"),
                                       (list(range(1, 60, 2)), "trang 1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, …")])
def test_page_numbers_are_written_like_a_person_writes_them(pages, text):
    assert notes.page_list(pages) == text


def test_every_failure_of_a_job_is_explained_and_an_unknown_one_keeps_its_code():
    assert "mật khẩu" in notes.job_error_text("PDF_PASSWORD_REQUIRED") and "NEW_CODE_7" in notes.job_error_text("NEW_CODE_7")
    assert notes.job_error_text(None) == "Xử lý tài liệu không hoàn tất."


def status(state="IDLE", age=3.0):
    return {"state": state, "age_seconds": age, "heartbeat_at": datetime(2026, 12, 22, 3, tzinfo=UTC)}


def test_the_page_says_when_the_background_worker_is_not_running():
    assert worker_view(None)["running"] is None and worker_view(None)["label"] == ""
    assert worker_view(status())["running"] and worker_view(status())["label"] == ""
    assert "đủ bộ nhớ" in worker_view(status("RESOURCE_WAIT"))["label"]
    for silent in (status(age=61), status("STOPPED"), status("PROCESSING", age=4000)):
        assert worker_view(silent)["running"] is False and "không chạy" in worker_view(silent)["label"]


def test_progress_has_words_for_every_step():
    assert job_progress(None, None, None) is None
    assert job_progress(None, 0, "QUEUED") == {"percent": 0, "label": "Đang chờ đến lượt"}
    assert job_progress("OCR", 140, "RUNNING") == {"percent": 100, "label": "Đang nhận dạng chữ trên ảnh quét"}
    assert job_progress("NEW_STAGE", 5, "RUNNING")["label"] == "Đang xử lý"
    assert job_progress("EXTRACT", 5, "RETRY_WAIT")["label"] == "Sẽ tự thử lại"
