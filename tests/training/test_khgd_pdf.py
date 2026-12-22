"""KHGD reader (plan §8.2) on the real KHMT K71 teaching plan, and its refusals."""
import importlib.util
import shutil
from collections import Counter
from pathlib import Path

import pytest
from campus247.domain.training import khgd as khgd_model
from campus247.domain.training.khgd import KhgdError
from campus247.domain.training.rules import credit_limits
from campus247.infrastructure.training import khgd_pdf
from campus247.infrastructure.training.khgd_pdf import CatalogKhgdReader, parse_khgd

ROOT = Path(__file__).resolve().parents[2]
MAIN_REPO = ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT
KHMT_K71 = "doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8"
KHMT_FILE = Path("data/huce-discovery-20261020/objects/1678a05abdcf5e77f96aa3d13ab574a5012d619ebfa5aaf762dace12caa002e6")
NOT_A_CHART = "doc-curriculum-1CoFsdOzqixs2B5srF8bFE8mvg3lw1llE"  # Kiến trúc: a row table, not a column chart


def pdf() -> Path:
    path = next((root / KHMT_FILE for root in (ROOT, MAIN_REPO) if (root / KHMT_FILE).is_file()), None)
    if path is None:
        pytest.skip("KHMT K71 teaching plan PDF is not on this machine")
    return path


def test_khmt_k71_columns_items_and_totals():
    plan = parse_khgd(pdf())
    assert plan.semesters == 9 and plan.total_credits == 180
    counted = [i for i in plan.items if i.counts_toward_credits]
    assert len(counted) == 62 and plan.counted_credits == 180
    assert plan.semester_totals == (21, 20, 22, 23, 20, 24, 16, 16, 18)
    assert [plan.semester_credits(s) for s in range(1, 10)] == [21, 20, 22, 23, 20, 24, 16, 16, 18]
    assert Counter(i.semester for i in counted) == {1: 9, 2: 8, 3: 9, 4: 9, 5: 7, 6: 8, 7: 5, 8: 5, 9: 2}
    # Defence education is a certificate course (QĐ 1486 Điều 3.2b): read, kept, not counted; the printed total says so.
    [gdqp] = [i for i in plan.items if not i.counts_toward_credits]
    assert (gdqp.code, gdqp.credits, gdqp.semester, gdqp.name) == ("4801xx", 8, 2, "Giáo dục quốc phòng 1,2,3,4")
    assert "Giáo dục quốc phòng" in plan.excluded_note
    by_code = {i.code: i for i in plan.items}
    assert (by_code["608829"].semester, by_code["608829"].credits, by_code["608829"].name) == (1, 2, "Giới thiệu ngành Khoa học máy tính")
    assert (by_code["606681"].semester, by_code["606681"].credits, by_code["606681"].name) == (9, 10, "Đồ án tốt nghiệp")
    assert by_code["362401"].name == "Khoa học quản lý, quản trị" and by_code["362401"].semester == 6  # "362401– 3": no space
    assert all(i.page == 1 for i in plan.items) and len(plan.source_sha256) == 64
    assert "KHOA HỌC MÁY TÍNH" in plan.title and "KỸ SƯ" in plan.title
    # Plan §4: average 20 credits a term, limits 13.3 to 30.
    limits = credit_limits(plan.counted_credits, plan.semesters)
    assert (limits.average, round(limits.minimum, 1), limits.maximum) == (20, 13.3, 30)


def test_refuses_when_a_column_does_not_add_up(monkeypatch):
    real = khgd_pdf._fragments

    def drop_one_course(page):
        return [f for f in real(page) if not f.text.startswith("608829")]

    monkeypatch.setattr(khgd_pdf, "_fragments", drop_one_course)
    with pytest.raises(KhgdError) as error:
        parse_khgd(pdf())
    assert "học kỳ 1: đọc được 19, in 21" in error.value.reason


def test_refuses_when_columns_cannot_be_separated(monkeypatch):
    real = khgd_pdf._fragments

    def squeeze(page):  # every box drawn at the same x: no columns
        return [khgd_pdf._Frag(f.raw, 100.0, f.y) if khgd_pdf.CODE.match(f.text) else f for f in real(page)]

    monkeypatch.setattr(khgd_pdf, "_fragments", squeeze)
    with pytest.raises(KhgdError) as error:
        parse_khgd(pdf())
    assert error.value.reason.startswith("Không tách được 9 cột học kỳ")


def test_catalog_reader_checks_the_entry_kind_and_hash(tmp_path):
    pdf()
    reader = CatalogKhgdReader([ROOT, MAIN_REPO])
    plan, meta = reader(KHMT_K71)
    assert meta["major"] == "Khoa học máy tính" and meta["cohort"] == "K71" and len(plan.items) == 63
    with pytest.raises(KhgdError, match="không có kế hoạch giảng dạy"):
        reader("doc-khong-ton-tai")
    with pytest.raises(KhgdError, match="mã – tín chỉ|không đoán"):
        reader(NOT_A_CHART)  # a layout no reader takes whole: refused with the reason, never imported half-read
    # A file whose bytes differ from the catalog hash is not read.
    fake_root = tmp_path / "root"
    (fake_root / KHMT_FILE.parent).mkdir(parents=True)
    (fake_root / khgd_pdf.CATALOG.parent).mkdir(parents=True)
    shutil.copy(next(r / khgd_pdf.CATALOG for r in (ROOT, MAIN_REPO) if (r / khgd_pdf.CATALOG).is_file()), fake_root / khgd_pdf.CATALOG)
    (fake_root / KHMT_FILE).write_bytes(pdf().read_bytes() + b"\n%tampered")
    with pytest.raises(KhgdError, match="mã băm"):
        CatalogKhgdReader([fake_root])(KHMT_K71)


def test_the_recorded_plans_of_the_training_tests_match_the_documents():
    pdf()
    spec = importlib.util.spec_from_file_location("training_world_record", Path(__file__).with_name("conftest.py"))
    world = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(world)
    recorded, reader = world.RecordedKhgdReader(), CatalogKhgdReader([ROOT, MAIN_REPO])
    assert KHMT_K71 in recorded.recorded
    for catalog_id in recorded.recorded:
        assert recorded(catalog_id) == reader(catalog_id)


def test_plan_counts_only_counted_courses():
    item = khgd_model.KhgdItem
    plan = khgd_model.KhgdPlan("x", 2, (item(1, "000001", 3, "A", 1), item(2, "000002", 2, "B", 1, False)), (3, 0), 3)
    assert plan.counted_credits == 3 and plan.semester_credits(2) == 0
