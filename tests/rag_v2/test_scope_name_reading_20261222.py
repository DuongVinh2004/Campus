"""Which words of a question are the name of a major. 22/12/2026: 60 of 2,945 questions had ordinary words taken for one, and the answer then
said "không nêu riêng cho khác thì có" or was refused as if it were about another major."""
import pytest
from campus247.rag_v2.service import RagV2Service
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


@pytest.mark.asyncio
async def test_a_rule_that_mentions_another_major_answers_a_question_about_another_major():
    rule = "Sinh viên có thể đăng ký học thêm các học phần của ngành khác khi điều kiện của Trường cho phép."
    service = RagV2Service((), Vocabulary.from_units([unit(DOCUMENT, uid="a" * 16)]))
    result = await service.answer("Em đăng ký học lẻ mấy môn của ngành khác thì có được không?", (), gateway=FakeGateway(drafts=[[rule]]),
                                  index=UnitIndex([unit(rule, uid="b" * 16)]), reranker=Reranker(), embed=None)
    assert result.kind == "answer" and not result.preface
