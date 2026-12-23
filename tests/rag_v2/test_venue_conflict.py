"""A source for one place must not answer a question about another place."""
from types import SimpleNamespace

import pytest

from campus247.rag_v2.verification.venue import campus_named, campus_note, names_in, outside_note, venue_conflict


def unit(path: str, text: str, title: str = "", document: str = "d"):
    return SimpleNamespace(path=path, text=text, doc_title=title, document_id=document, applies_to="")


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
    ("Ký túc xá có mấy giường?", [unit("tr. 16", "THƯ VIỆN\nPhòng đọc tầng 2.\nKÝ TÚC XÁ:\n500 giường")], False),   # its own line and a colon
    ("Ký túc xá có mấy giường?", [unit("tr. 16", "THƯ VIỆN\nPhòng đọc tầng 2 có 500 chỗ.")], True),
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


# --- another school, another audience, a name no source has

RULE = unit("Điều 5", "Sinh viên đăng ký học phần đúng hạn.", document="quy-che")
KNOWN = {"Đại Học", "Học Xây", "Xây Dựng", "Phòng Quản", "Quản Lý", "Lý Đào", "Đào Tạo", "Giải Phóng"}


def note(question, cited=(RULE,), evidence=(RULE,)):
    return outside_note(question, list(evidence), list(cited), lambda phrase: phrase in KNOWN) or ""


@pytest.mark.parametrize("question,says", [
    ("Đại học Xây dựng Miền Trung có được chuyển sang không?", "Trường Đại học Xây dựng Miền Trung"),
    ("dh xay dung mien tay hoc phi bao nhieu", "Trường Đại học Xây dựng Miền Tây"),
    ("học viên cao học đăng ký học phần thế nào", "không nhắc tới học viên cao học"),
    ("em làm NCS thì đăng ký học phần thế nào", "không nhắc tới nghiên cứu sinh"),
    ("Em ở phân hiệu TP.HCM thì đăng ký học phần thế nào?", "không nói riêng về phân hiệu TP. Hồ Chí Minh"),
    ("Đăng ký học phần ở cơ sở Mỹ Đình thế nào?", "không nhắc tới “Mỹ Đình”"),
])
def test_what_the_sources_are_not_about_is_said_before_the_answer(question, says):
    assert says in note(question)


@pytest.mark.parametrize("question", [
    "Đăng ký học phần thế nào?", "Khoa có bao nhiêu tiến sĩ?", "Trường có mấy thạc sĩ?", "Miền Trung bị lũ thì có được hoãn thi không?",
    "Phòng Quản Lý Đào Tạo ở đâu?", "Em tên Nguyễn Văn An, đăng ký học phần thế nào?", "Dùng Microsoft Word có được không?",
    "ĐĂNG KÝ HỌC PHẦN Ở MỸ ĐÌNH THẾ NÀO", "Giám Tuyển là môn gì?",
])
def test_an_ordinary_question_gets_no_note(question):
    assert note(question) == ""


def test_a_document_that_speaks_of_the_audience_needs_no_note_and_an_answer_without_sources_has_none():
    master = unit("Điều 1", "Áp dụng cho học viên cao học và sinh viên.", document="quy-che")
    assert note("học viên cao học đăng ký học phần thế nào", evidence=(RULE, master)) == ""
    assert note("Đại học Xây dựng Miền Trung có được chuyển sang không?", cited=()) == ""


def test_the_names_a_question_holds():
    assert names_in("Đăng ký ở Mỹ Đình hay Gia Lâm được không?") == ["Mỹ Đình", "Gia Lâm"]
    assert names_in("Môn Giám Tuyển học gì? KTX HUCE ở đâu, hỏi Trần Văn Bình à") == ["Giám Tuyển"]
