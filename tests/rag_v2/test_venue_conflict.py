"""A source for one place must not answer a question about another place."""
from types import SimpleNamespace

import pytest

from campus247.rag_v2.verification.venue import campus_named, campus_note, venue_conflict


def unit(path: str, text: str, title: str = "", document: str = "d"):
    return SimpleNamespace(path=path, text=text, doc_title=title, document_id=document)


LAB = unit("Nội quy Phòng thực hành máy tính > 3", "Không được sử dụng điện thoại di động trong phòng máy.")
EXAM = unit("Quy chế thi > Điều 9", "Thí sinh không mang điện thoại vào phòng thi.")
GENERIC = unit("Quy chế đào tạo > Điều 5", "Sinh viên đăng ký học phần đúng hạn.")
BOTH = unit("Nội quy > 1", "Phòng thi và phòng máy đều cấm điện thoại.")


@pytest.mark.parametrize("question,cited,expected", [
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [LAB], True),
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [EXAM], False),
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [LAB, EXAM], False),
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [BOTH], False),
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [GENERIC], False),
    ("Học phí K69 là bao nhiêu?", [LAB], False),
    ("Thư viện mở cửa mấy giờ?", [LAB], True),
    ("Dùng điện thoại trong phòng máy được không?", [LAB], False),
    ("Dùng điện thoại trong phòng thi có bị đình chỉ không?", [], False),
])
def test_venue_conflict(question, cited, expected):
    assert venue_conflict(question, cited) is expected


LIBRARY = unit("Dịch vụ thư viện", "Làm thẻ đọc tại tầng 2 nhà Thư viện.", "Hướng dẫn sử dụng dịch vụ Thư viện HUCE")
LIBRARY_SOUTH = unit("Dịch vụ thư viện", "Thư viện của Phân hiệu Thành phố Hồ Chí Minh ở tầng 3.")


@pytest.mark.parametrize("question,cited,expected", [
    ("Thư viện ở phân hiệu TP.HCM làm thẻ ở tầng mấy?", [LIBRARY], True),
    ("Thư viện ở phân hiệu TP.HCM làm thẻ ở tầng mấy?", [LIBRARY_SOUTH], False),
    ("Thư viện ở phân hiệu TP.HCM làm thẻ ở tầng mấy?", [GENERIC], False),
    ("Thư viện làm thẻ ở tầng mấy?", [LIBRARY], False),
    ("Ký túc xá cơ sở Hà Nam có mấy giường?", [unit("KTX", "Ký túc xá Mễ Trì có 100 giường.")], True),
])
def test_the_library_of_the_main_site_is_not_the_library_of_a_branch(question, cited, expected):
    assert venue_conflict(question, cited) is expected


@pytest.mark.parametrize("text,site", [
    ("em học ở phân hiệu ạ", "phân hiệu TP. Hồ Chí Minh"), ("tphcm", "phân hiệu TP. Hồ Chí Minh"),
    ("Phân hiệu Thành phố Hồ Chí Minh", "phân hiệu TP. Hồ Chí Minh"), ("TP. HỒ CHÍ MINH", "phân hiệu TP. Hồ Chí Minh"),
    ("vay o sai gon thi nop o dau", "phân hiệu TP. Hồ Chí Minh"), ("huce hcm tuyển sinh", "phân hiệu TP. Hồ Chí Minh"),
    ("ktx dưới hà nam bn giường", "cơ sở Hà Nam"), ("CƠ SỞ HÀ NAM", "cơ sở Hà Nam"),
    ("Tư tưởng Hồ Chí Minh mấy tín chỉ?", None), ("Đoàn TNCS Hồ Chí Minh ở đâu?", None), ("Tư tưởng HCM", None),
    ("lịch học năm nay", None), ("cơ sở dữ liệu có mấy tín", None), ("em ở nam định", None),
])
def test_a_site_is_named_only_by_words_that_mean_the_site(text, site):
    assert campus_named(text) == site


def test_a_general_rule_answers_a_branch_with_a_note_and_a_document_about_the_branch_without_one():
    rule = unit("Điều 5", "Sinh viên đăng ký học phần đúng hạn.", document="quy-che")
    notice = [unit("tr. 1", "Kính gửi: Phân hiệu Thành phố Hồ Chí Minh.", document="tb"), unit("tr. 4", "Giảm 70% học phí.", document="tb")]
    question = "Em ở phân hiệu TP.HCM thì đăng ký học phần thế nào?"
    assert "không nói riêng về phân hiệu TP. Hồ Chí Minh" in campus_note(question, [rule, *notice], [rule])
    assert campus_note(question, [rule, *notice], [notice[1]]) is None      # another page of the same document names the branch
    assert campus_note("Đăng ký học phần thế nào?", [rule], [rule]) is None
    assert campus_note(question, [rule], []) is None
