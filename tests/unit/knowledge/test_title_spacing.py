"""Document titles get back the space PDF and web extraction dropped (audit 2026-12-17, N4), and nothing else changes."""
import pytest

from campus247.application.knowledge.platform_models import IntakeMetadata
from campus247.domain.title_spacing import spaced_title


@pytest.mark.parametrize(("stored", "shown"), [
    ("Thông báo tổ chức thi đánh giá trình độ tiếng Anh đợt tháng10năm2026 — PDFđính kèm bài360/TB-ĐHXDHN",
     "Thông báo tổ chức thi đánh giá trình độ tiếng Anh đợt tháng 10 năm 2026 — PDF đính kèm bài 360/TB-ĐHXDHN"),
    ("Quyết định2114/QĐ-ĐHXDHN31/12/2024 — Quy chế đảm bảo An toàn thông tin HUCE",
     "Quyết định 2114/QĐ-ĐHXDHN31/12/2024 — Quy chế đảm bảo An toàn thông tin HUCE"),
    ("Quyết định 94/QĐ-ĐHXDHN ngày13/01/2026 — Quy định phân loại đầu vào",
     "Quyết định 94/QĐ-ĐHXDHN ngày 13/01/2026 — Quy định phân loại đầu vào"),
    ("Thông báo338/TB-ĐHXDHN-CTSV và toàn bộ phụ lục", "Thông báo 338/TB-ĐHXDHN-CTSV và toàn bộ phụ lục"),
    ("Nội quy Trung tâm CNTT&CSDL — bản quyết định09/4/2024", "Nội quy Trung tâm CNTT&CSDL — bản quyết định 09/4/2024"),
])
def test_titles_found_glued_on_the_published_release_are_spaced(stored, shown):
    assert spaced_title(stored) == shown


@pytest.mark.parametrize("title", ["Phòng 304 nhà A1, K66, HK1, 20 km2, 360/TB", "QĐ-ĐHXDHN", "IELTS6.5 và Covid19",
                                   "ĐẠI HỌC XÂY DỰNG HÀ NỘI", "Sổ tay sinh viên 2026–2027", "Công nghiệp 4.0"])
def test_codes_units_and_titles_already_spaced_are_left_as_written(title):
    assert spaced_title(title) == title


GLUED = "Quyết định2114/QĐ-ĐHXDHN"


def _stored_row(title):
    return {"title": title, "owner_unit": "Phòng Đào tạo", "canonical_uri": "urn:test:title", "campus_scope": "HUCE",
            "faculty_scope": ["FIT"], "program_scope": ["PUBLIC"], "audiences": ["STUDENT"], "authority_level": 50,
            "effective_from": None, "effective_until": None}


def test_the_intake_model_keeps_a_title_byte_for_byte():
    # Titles are spaced when shown, never inside the model: metadata_binding() rebuilds reviewed hashes through it.
    metadata = IntakeMetadata(title=GLUED, owner_unit="Phòng Đào tạo", canonical_uri="urn:test:title",
                              programs=["PUBLIC"], audiences=["STUDENT"])
    assert metadata.title == GLUED


def test_a_reviewed_hash_of_a_glued_title_still_binds():
    """19 Dec 2026: spacing titles inside the model changed every rebuilt hash of a glued stored title, so the reviewed
    versions stopped being eligible and the cloud release could not be prepared after a restart."""
    from campus247.application.knowledge.platform_models import digest, metadata_binding

    row = _stored_row(GLUED)
    uploaded = IntakeMetadata(title=GLUED, owner_unit=row["owner_unit"], canonical_uri=row["canonical_uri"],
                              campus=row["campus_scope"], faculties=row["faculty_scope"], programs=row["program_scope"],
                              audiences=row["audiences"], authority_level=row["authority_level"])
    assert metadata_binding(row) == digest(uploaded.model_dump(mode="json", exclude={"source_id"}))
    assert metadata_binding(row) != metadata_binding(_stored_row(spaced_title(GLUED)))


def test_a_citation_saved_with_the_old_title_still_opens_its_source():
    from datetime import UTC, datetime, timedelta
    import hashlib

    from campus247.application.conversation.citation_source import CitationSourceService
    from campus247.ports.citation_source import CitationSourceExcerpt

    text = "Điều 1. Quy chế đảm bảo an toàn thông tin."
    source = CitationSourceExcerpt(
        "s", "v", "c", "Quyết định2114/QĐ-ĐHXDHN", "https://huce.edu.vn/qd", "v1", "CURRENT", {"page_start": 1},
        "Trường Đại học Xây dựng Hà Nội", datetime.now(UTC) - timedelta(days=1), None,
        text, hashlib.sha256(text.encode()).hexdigest())
    for saved_title in ("Quyết định2114/QĐ-ĐHXDHN", "Quyết định 2114/QĐ-ĐHXDHN"):
        citation = {"source_id": "s", "document_version_id": "v", "chunk_id": "c", "source_title": saved_title,
                    "canonical_uri": "https://huce.edu.vn/qd", "version_label": "v1", "source_status": "CURRENT",
                    "locator": {"page_start": 1}, "quote": "Điều 1."}
        CitationSourceService._validate(source, citation, datetime.now(UTC))
