"""Which words of a question are the name of a major. 22/12/2026: 60 of 2,945 questions had ordinary words taken for one, and the answer then
said "không nêu riêng cho khác thì có" or was refused as if it were about another major."""
import pytest
from campus247.rag_v2.scope_terms import missing_terms
from campus247.rag_v2.service import RagV2Service
from campus247.rag_v2.types import Scope, Unit
from campus247.rag_v2.vocabulary import EMPTY, Vocabulary

from .test_service import FakeGateway, Reranker, UnitIndex, unit

DOCUMENT = ("Chuyên ngành Kỹ thuật xây dựng công trình thủy thuộc ngành Kỹ thuật xây dựng. Ngành Khoa học máy tính. Ngành Công nghệ thông tin. "
            "Ngành Kỹ thuật công trình biển kỹ sư. Chuyên ngành Máy xây dựng. Ngành Đường sắt tốc độ cao và Đường sắt đô thị áp dụng từ K71.")


@pytest.mark.parametrize("question", [
    "Em đăng ký học lẻ mấy môn của ngành khác thì có được xét tốt nghiệp chương trình thứ hai luôn không?",
    "Chuyển ngành thì ngoài Hiệu trưởng còn cần ai đồng ý nữa ạ?",
    "Em đang học hai ngành mà ngành đầu bị cảnh báo học tập thì ngành hai có học tiếp được không?",
    "Nghe nói năm nhất là được chuyển ngành luôn, vậy nộp đơn được rồi đúng không?",
    "chuyen nganh co duoc khong a", "chuyển ngành đc ko", "song ngành khối lượng học thế nào", "ngành chính - ngành phụ",
    "em học ngành K70KAE thì chọn môn nào",
])
def test_ordinary_words_after_nganh_are_not_a_major(question):
    assert EMPTY.terms_in(question) == ()


@pytest.mark.parametrize(("question", "names"), [
    ("Em học ngành Kiến trúc K71KDE, môn Cấu tạo kiến trúc mấy tín", ("kien truc",)),
    ("Nganh Kien truc tu K71KDE co hoc phan nao", ("kien truc",)),
    ("Điểm chuẩn ngành Kỹ thuật hàng không năm 2026", ("ky thuat hang khong",)),
    ("Học phí ngành Y đa khoa một năm", ("y da khoa",)),
    ("ngành Trí tuệ nhân tạo đóng học phí bao nhiêu", ("tri tue nhan tao",)),
])
def test_a_named_major_is_read_whole_and_no_further(question, names):
    assert EMPTY.terms_in(question) == names


def test_the_names_of_the_documents_are_whole_and_the_longest_one_counts():
    vocabulary = Vocabulary.from_units([unit(DOCUMENT, uid="a" * 16)])
    assert {"ky thuat xay dung cong trinh thuy", "khoa hoc may tinh", "ky thuat cong trinh bien", "duong sat toc do cao va duong sat do thi"} \
        <= vocabulary.majors
    assert vocabulary.terms_in("Môn Công trình bảo vệ bờ chuyên ngành Kỹ thuật xây dựng công trình thủy K71") == ("ky thuat xay dung cong trinh thuy",)
    assert vocabulary.terms_in("ngành khoa học máy tính K69 học môn gì") == ("khoa hoc may tinh",)
    assert vocabulary.terms_in("mon an ninh mang nganh cntt chuyen sau mang va he thong thong tin") == ("cong nghe thong tin",)


def test_initials_name_the_major_that_is_called_so_not_one_that_only_holds_it():
    text = "Ngành An toàn thông tin. Ngành Công nghệ đa phương tiện và An toàn thông tin. Ngành Kinh tế và Quản lý đô thị."
    vocabulary = Vocabulary.from_units([unit(text, uid="a" * 16)])
    assert vocabulary.terms_in("ATTT K71 học môn gì ở kỳ 3") == ("an toan thong tin",)
    assert vocabulary.terms_in("ngành QLĐT học mấy năm") == ("kinh te va quan ly do thi",)       # no major is called just that


@pytest.mark.asyncio
async def test_a_rule_that_mentions_another_major_answers_a_question_about_another_major():
    rule = "Sinh viên có thể đăng ký học thêm các học phần của ngành khác khi điều kiện của Trường cho phép."
    service = RagV2Service((), Vocabulary.from_units([unit(DOCUMENT, uid="a" * 16)]))
    result = await service.answer("Em đăng ký học lẻ mấy môn của ngành khác thì có được không?", (), gateway=FakeGateway(drafts=[[rule]]),
                                  index=UnitIndex([unit(rule, uid="b" * 16)]), reranker=Reranker(), embed=None)
    assert result.kind == "answer" and not result.preface


def plan(title, text, document):
    return Unit(document[0] * 16, (document,), document, "v", title, "f", "page", "p", 1, text, scope=Scope())


MISPRINTED = plan("Kế hoạch giảng dạy — Ngành Thuật đô thị (K71KDMT)", "NGÀNH THUẬT ĐÔ THỊ (K71KDMT)\nHọc kỳ 1", "b")
PLANS = [plan("K70_and_earlier_verify_individual_row — Mỹ thuật đô thị", "NGÀNH THUẬT ĐÔ THỊ (K69KDMT)\nHọc kỳ 1", "a"), MISPRINTED,
         plan("K70_and_earlier_verify_individual_row — Kỹ thuật XD 8 chuyên ngành",
              "CHUYÊN NGÀNH KẾT CẤU CÔNG TRÌNH (TỪ K69XDC)\nCHUYÊN NGÀNH KỸ THUẬT CƠ SỞ HẠ TẦNG (TỪ K69XDC)", "c"),
         plan("K71 — Kỹ thuật xây dựng/Chuyên ngành Kỹ thuật đô thị", "CHUYÊN NGÀNH KỸ THUẬT ĐÔ THỊ\nTổng số 180 TC (180TC)", "d")]


def test_a_plan_is_recognised_by_the_class_code_it_shares_with_the_named_major():
    """The school's listing says "Mỹ thuật đô thị"; its PDFs print "NGÀNH THUẬT ĐÔ THỊ (K71KDMT)"."""
    names = Vocabulary.from_units(PLANS)
    assert names.codes["my thuat do thi"] == {"kdmt"} and "ket cau cong trinh" not in names.codes   # XDC: several majors of one plan
    assert not any("tc" in codes for codes in names.codes.values())                                  # "(180TC)" is a number of credits
    assert missing_terms(["my thuat do thi"], [MISPRINTED], names) == []
    assert missing_terms(["ky thuat do thi"], [MISPRINTED], names) == ["ky thuat do thi"]            # a different major stays different


@pytest.mark.parametrize(("term", "title"), [
    ("ky thuat xay dung", "Kỹ thuật XD 8 chuyên ngành"), ("xay dung dan dung va cong nghiep", "Chuyên ngành Xây dựng dân dụng & công nghiệp"),
    ("ky thuat nuoc", "Kỹ thuật \nNước – MTN"),
])
def test_a_name_is_found_however_the_document_spaces_or_shortens_it(term, title):
    assert missing_terms([term], [plan(title, "Học kỳ 1", "e")], Vocabulary()) == []


def test_an_ampersand_stays_inside_the_name():
    names = Vocabulary.from_units([plan("Sơ đồ — Chuyên ngành Xây dựng DD&CN", "Học kỳ 1", "f")])
    assert "xay dung dd&cn" in names.majors and names.terms_in("em K70 xây dựng DD&CN, môn an toàn lao động mấy tín") == ("xay dung dd&cn",)
