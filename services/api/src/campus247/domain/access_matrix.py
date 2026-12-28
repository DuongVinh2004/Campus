"""UAM: the one table of which role may do what (user access matrix).

Every permission names the roles that hold it and how far it reaches:

  ALL      the whole function, for every record it covers
  OWN      only the person's own records (their requests, bookings, conversations, schedule)
  MEMBER   only classes the person belongs to (a lecturer teaching the class section, a student enrolled in it)
  REQUEST  may ask; the request waits for someone holding the matching approval permission
  OTHERS   may act on other people's records, never on their own (separation of duties: no self-approval)

Pure domain code: no I/O. Services read it through `scope()`/`allows()`; older services keep their own role sets, and
`tests/unit/test_access_matrix.py` pins every one of those sets to this table, so the table and the code cannot drift.
`scripts/uam_matrix.py` writes the readable copy in `docs/00-governance/UAM_MATRIX.md` from this module.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

STUDENT, LECTURER, OFFICER = "STUDENT", "LECTURER", "SUPPORT_OFFICER"
CONTRIBUTOR, KNOWLEDGE_ADMIN, SYSTEM_ADMIN = "KNOWLEDGE_CONTRIBUTOR", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"
# Training office module (docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 2).
TRAINING_OFFICER, ACADEMIC_BOARD, DEPARTMENT_HEAD = "TRAINING_OFFICER", "ACADEMIC_BOARD", "DEPARTMENT_HEAD"
ROLES = (STUDENT, LECTURER, OFFICER, CONTRIBUTOR, KNOWLEDGE_ADMIN, SYSTEM_ADMIN, TRAINING_OFFICER, ACADEMIC_BOARD,
         DEPARTMENT_HEAD)
# DEPARTMENT_HEAD is never held alone: the directory gives it to a lecturer who heads a department, next to LECTURER.
# It adds only what a head does; everything a person has as such (chat, privacy, rooms...) comes from the base role.
BASE_ROLES = tuple(r for r in ROLES if r != DEPARTMENT_HEAD)
ROLE_LABELS = {
    STUDENT: "Sinh viên", LECTURER: "Giảng viên", OFFICER: "Cán bộ phòng ban",
    CONTRIBUTOR: "Cộng tác viên tri thức", KNOWLEDGE_ADMIN: "Quản trị tri thức", SYSTEM_ADMIN: "Quản trị hệ thống",
    TRAINING_OFFICER: "Chuyên viên Phòng Quản lý đào tạo", ACADEMIC_BOARD: "Ban giám hiệu", DEPARTMENT_HEAD: "Trưởng bộ môn",
}

ALL, OWN, MEMBER, REQUEST, OTHERS = "ALL", "OWN", "MEMBER", "REQUEST", "OTHERS"
SCOPE_LABELS = {ALL: "Toàn bộ", OWN: "Của mình", MEMBER: "Lớp mình", REQUEST: "Gửi yêu cầu, chờ duyệt",
                OTHERS: "Của người khác (không tự duyệt)"}
# When a person holds several roles, the widest reach wins.
_ORDER = (REQUEST, OWN, MEMBER, OTHERS, ALL)

# Rooms a person books for themself, confirmed at once; every other kind is a teaching room that needs approval.
SELF_SERVICE_ROOM_KINDS = frozenset({"study", "meeting"})
TEACHING_ROOM_KINDS = frozenset({"lecture", "lab", "hall", "studio"})


@dataclass(frozen=True)
class Permission:
    key: str
    area: str
    title: str
    grants: tuple[tuple[str, str], ...]  # (role, scope)
    note: str = ""


def _p(key: str, area: str, title: str, note: str = "", **grants: str) -> Permission:
    unknown = set(grants) - set(ROLES)
    if unknown:
        raise ValueError(f"unknown roles in {key}: {sorted(unknown)}")
    return Permission(key, area, title, tuple(grants.items()), note)


_EVERYONE_OWN = {r: OWN for r in BASE_ROLES}

MATRIX: tuple[Permission, ...] = (
    # ---- Trợ lý học vụ
    _p("chat.ask", "Trợ lý học vụ", "Hỏi trợ lý", **_EVERYONE_OWN,
       note="Giảng viên và cán bộ đọc cùng nguồn viết cho sinh viên, để tư vấn đúng quy định sinh viên được áp dụng. "
            "Danh sách lịch sử hội thoại hiện chỉ có cho sinh viên; tài khoản khác hỏi được nhưng chưa xem lại hội thoại cũ."),
    _p("chat.gap_report", "Trợ lý học vụ", "Báo câu trả lời thiếu thông tin", **_EVERYONE_OWN),
    # ---- Thủ tục một cửa
    _p("service.submit", "Thủ tục một cửa", "Gửi yêu cầu thủ tục, theo dõi, nhắc, hủy, mở lại", STUDENT=OWN),
    _p("service.handle", "Thủ tục một cửa", "Hàng đợi, nhận xử lý, trả lời, chuyển đơn vị, ghi chú, mẫu trả lời",
       SUPPORT_OFFICER=ALL, SYSTEM_ADMIN=ALL,
       note="Cán bộ của Bộ phận Một cửa làm trên mọi hồ sơ. Cán bộ được gắn với một phòng chỉ thấy hồ sơ đang ở phòng đó và hồ sơ mình đang giữ."),
    _p("service.case_brief", "Thủ tục một cửa", "Tóm tắt hồ sơ bằng AI cho người xử lý",
       SUPPORT_OFFICER=ALL, KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL),
    # ---- Lịch
    _p("schedule.view", "Lịch", "Xem lịch học, lịch dạy, lịch thi; xuất ICS", STUDENT=OWN, LECTURER=OWN,
       note="Sinh viên thấy lịch lớp mình học; giảng viên thấy các buổi mình dạy. Cùng một nguồn lịch học kỳ."),
    _p("schedule.personal_event", "Lịch", "Thêm, sửa, xóa sự kiện cá nhân", STUDENT=OWN, LECTURER=OWN),
    # ---- Phòng
    _p("room.view", "Phòng", "Xem danh sách phòng và lịch trống", **{r: ALL for r in BASE_ROLES}),
    _p("room.book_self_service", "Phòng", "Đặt phòng tự học, phòng họp nhóm (xác nhận ngay)",
       STUDENT=OWN, LECTURER=OWN, SUPPORT_OFFICER=OWN, SYSTEM_ADMIN=OWN),
    _p("room.request_teaching", "Phòng", "Yêu cầu giảng đường, phòng thí nghiệm, xưởng, hội trường",
       LECTURER=REQUEST, SUPPORT_OFFICER=REQUEST, SYSTEM_ADMIN=REQUEST,
       note="Sinh viên không đặt được các loại phòng này; cần mượn thì nhờ giảng viên hoặc đơn vị gửi yêu cầu."),
    _p("room.approve", "Phòng", "Duyệt hoặc từ chối yêu cầu phòng", SUPPORT_OFFICER=OTHERS, SYSTEM_ADMIN=OTHERS),
    _p("room.cancel", "Phòng", "Hủy lượt đặt hoặc yêu cầu phòng", STUDENT=OWN, LECTURER=OWN,
       SUPPORT_OFFICER=ALL, SYSTEM_ADMIN=ALL, note="Cán bộ hủy lượt của người khác phải ghi lý do; người đặt được báo."),
    _p("room.maintain", "Phòng", "Báo phòng bảo trì, mở lại phòng", SUPPORT_OFFICER=ALL, SYSTEM_ADMIN=ALL,
       note="Phòng bảo trì không nhận lượt đặt mới. Người đã đặt và Phòng Đào tạo (khi phòng có lớp hoặc lịch thi) được báo; "
            "lượt đã đặt chỉ mất khi cán bộ hủy kèm lý do."),
    # ---- Học liệu
    _p("learning.catalog", "Học liệu", "Tạo học kỳ, học phần, lớp học phần; xếp giảng viên và sinh viên vào lớp",
       TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL),
    _p("learning.teach", "Học liệu", "Tạo buổi học, tải và công bố học liệu, gắn học liệu vào buổi, trả lời câu hỏi lớp",
       LECTURER=MEMBER, note="Chỉ giảng viên được xếp dạy lớp học phần đó."),
    _p("learning.read", "Học liệu", "Đọc học liệu đã công bố, ghi chú, đánh dấu, hỏi trong lớp",
       STUDENT=MEMBER, LECTURER=MEMBER),
    _p("learning.idea_cards", "Học liệu", "Thẻ ý chính và luyện tập", STUDENT=MEMBER),
    _p("learning.study_assistant", "Học liệu", "Hỏi trợ giảng AI trên bài giảng (trích dẫn trang, kiểm chứng nguồn)",
       STUDENT=MEMBER, LECTURER=MEMBER,
       note="Chỉ học liệu giảng viên đã bật trợ giảng; lịch sử hỏi đáp nằm trên trình duyệt, máy chủ chỉ đếm số câu mỗi ngày."),
    _p("learning.study_assistant_manage", "Học liệu", "Bật, tắt trợ giảng AI cho học liệu; xem trang sinh viên hay hỏi",
       LECTURER=MEMBER,
       note="Bật cần xác nhận việc gửi đoạn bài giảng tới nhà cung cấp mô hình; thống kê chỉ hiện trang có từ 3 sinh viên hỏi."),
    # ---- Đào tạo (Phòng Quản lý đào tạo, Ban giám hiệu, bộ môn)
    _p("training.year_plan", "Đào tạo", "Soạn, trình kế hoạch năm học", TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL),
    _p("training.year_approve", "Đào tạo", "Duyệt hoặc trả lại kế hoạch năm học; quyết định học kỳ phụ, lịch đặc thù",
       ACADEMIC_BOARD=OTHERS, SYSTEM_ADMIN=OTHERS,
       note="Không tự duyệt kế hoạch mình trình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt "
            "và nhật ký ghi rõ là tự duyệt."),
    _p("training.catalog", "Đào tạo", "Học phần, bộ môn, chương trình đào tạo; nhập kế hoạch giảng dạy",
       TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL),
    _p("training.schedule", "Đào tạo",
       "Mở lớp, xếp lịch, lịch thi, công bố; mở và đóng đợt, chốt, điều chỉnh; ghi danh theo lớp; xử lý rút bớt, nguyện vọng",
       TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL),
    _p("training.assign", "Đào tạo", "Phân công giảng viên cho lớp học phần",
       DEPARTMENT_HEAD=MEMBER, TRAINING_OFFICER=ALL, SYSTEM_ADMIN=ALL,
       note="Trưởng bộ môn phân công trong bộ môn mình (\"Lớp mình\" ở đây là lớp học phần của bộ môn); Phòng Quản lý đào tạo "
            "phân công mọi lớp để phối hợp với chương trình kỹ sư, kiến trúc sư (Điều 8.3)."),
    _p("training.view_plan", "Đào tạo", "Xem kế hoạch học kỳ và thời khóa biểu đã công bố", **{r: ALL for r in ROLES}),
    _p("registration.enrol", "Đào tạo", "Đăng ký học phần, hủy trong đợt, gửi rút bớt, gửi nguyện vọng", STUDENT=OWN),
    # ---- Lớp học, điểm danh, điểm (docs/ACADEMIC_RECORDS_PLAN_20261224.md mục 4). Quản trị hệ thống không có khóa nào ở đây.
    _p("classes.view", "Lớp học", "Xem lớp học phần và danh sách lớp",
       STUDENT=OWN, LECTURER=MEMBER, DEPARTMENT_HEAD=MEMBER, TRAINING_OFFICER=ALL,
       note="Sinh viên thấy mã, họ tên, lớp hành chính của bạn cùng lớp và không gì khác. Trưởng bộ môn: lớp của bộ môn mình."),
    _p("classes.export", "Lớp học", "Xuất danh sách lớp ra tệp", LECTURER=MEMBER, DEPARTMENT_HEAD=MEMBER, TRAINING_OFFICER=ALL),
    _p("attendance.view", "Lớp học", "Xem điểm danh và tỉ lệ vắng",
       STUDENT=OWN, LECTURER=MEMBER, DEPARTMENT_HEAD=MEMBER, TRAINING_OFFICER=ALL),
    _p("attendance.record", "Lớp học", "Ghi và sửa điểm danh lớp mình dạy", LECTURER=MEMBER,
       note="Sửa tự do trong 7 ngày sau buổi học; sau đó phải ghi lý do; đã gửi duyệt điểm thì chỉ Phòng Quản lý đào tạo sửa."),
    _p("attendance.correct", "Lớp học", "Sửa điểm danh sau khi bảng điểm đã gửi duyệt", TRAINING_OFFICER=ALL,
       note="Phòng Quản lý đào tạo sửa thay giảng viên cả trước khi gửi duyệt, lần nào cũng phải ghi lý do."),
    _p("leave.request", "Lớp học", "Gửi và hủy đơn xin nghỉ buổi học", STUDENT=OWN),
    _p("leave.decide", "Lớp học", "Duyệt hoặc từ chối đơn xin nghỉ của lớp mình dạy", LECTURER=MEMBER),
    _p("grades.scheme", "Điểm", "Đặt cơ cấu điểm của học phần trong học kỳ", DEPARTMENT_HEAD=MEMBER, TRAINING_OFFICER=ALL,
       note="Đã có điểm thì chỉ Phòng Quản lý đào tạo mở lại được cơ cấu, kèm lý do."),
    _p("grades.enter", "Điểm", "Nhập điểm, gửi duyệt, đề nghị sửa điểm của lớp mình dạy", LECTURER=MEMBER,
       note="Đơn phúc khảo do giảng viên được phân công chấm lại, không phải người đã dạy, nhập hay gửi điểm của lớp."),
    _p("grades.approve", "Điểm", "Duyệt hoặc trả lại bảng điểm và đề nghị sửa điểm, phân công người chấm phúc khảo của bộ môn mình", DEPARTMENT_HEAD=OTHERS,
       note="Không duyệt bảng điểm lớp mình dạy: lớp đó đi thẳng tới Phòng Quản lý đào tạo."),
    _p("grades.publish", "Điểm", "Công bố điểm, áp dụng sửa điểm, đặt hạn nhập điểm", TRAINING_OFFICER=ALL,
       note="Người công bố khác người duyệt; nếu cả hệ thống chỉ còn một chuyên viên thì được làm cả hai và nhật ký ghi rõ."),
    _p("grades.view_own", "Điểm", "Xem bảng điểm của mình", STUDENT=OWN),
    _p("student_record.view", "Hồ sơ sinh viên", "Tra hồ sơ một sinh viên", TRAINING_OFFICER=ALL, SUPPORT_OFFICER=REQUEST,
       note="Cán bộ phòng ban chỉ mở được khi sinh viên đó đang có hồ sơ gửi tới các phòng ban (hoặc vừa được trả lời trong 30 ngày), và không thấy điểm. "
            "Mỗi lần mở đều ghi nhật ký."),
    # ---- Đợt 2 (docs/ACADEMIC_RECORDS_ROUND2_PLAN_20261225.md mục 4): cố vấn, bài tập, danh sách dự thi.
    _p("advising.view", "Cố vấn học tập", "Xem tình hình học tập của lớp hành chính và hồ sơ học tập từng sinh viên",
       LECTURER=MEMBER, TRAINING_OFFICER=ALL,
       note="Giảng viên chỉ mở được lớp hành chính mình đang được phân công cố vấn (giáo viên chủ nhiệm); hết phân công thì hết quyền. "
            "Mỗi lần mở đều ghi nhật ký."),
    _p("advising.assign", "Cố vấn học tập", "Phân công và thôi phân công cố vấn học tập", TRAINING_OFFICER=ALL),
    _p("assignments.manage", "Lớp học", "Giao bài tập, chấm, trả bài của lớp mình dạy", LECTURER=MEMBER),
    _p("assignments.submit", "Lớp học", "Xem đề, nộp bài tập, xem điểm bài đã trả", STUDENT=OWN),
    _p("exams.arrange", "Thi", "Chia phòng, đánh số báo danh, phân công giám thị, công bố danh sách dự thi", TRAINING_OFFICER=ALL),
    _p("exams.invigilate", "Thi", "Xem danh sách phòng mình coi thi, ghi người vắng thi", LECTURER=MEMBER,
       note="\"Lớp mình\" ở đây là phòng thi mình được phân công trong danh sách đã công bố."),
    _p("exams.view_own", "Thi", "Xem số báo danh và phòng thi của mình", STUDENT=OWN),
    _p("exams.defer_request", "Thi", "Gửi và hủy đơn xin hoãn thi", STUDENT=OWN),
    _p("exams.defer_decide", "Thi", "Cho hoặc không cho hoãn thi", TRAINING_OFFICER=ALL, note="QĐ 1486 Điều 9.2: đơn gửi Phòng Quản lý đào tạo."),
    _p("overview.view", "Tình hình tuần", "Xem số liệu tổng hợp về dạy, học, thi, điểm và hồ sơ (không có tên sinh viên)",
       ACADEMIC_BOARD=ALL, TRAINING_OFFICER=ALL),
    _p("teaching.request", "Đào tạo", "Xin nghỉ dạy một buổi và đề xuất buổi dạy bù", LECTURER=MEMBER,
       note="Phòng Quản lý đào tạo quyết định (khóa Mở lớp, xếp lịch). Luồng này là đề xuất, chưa có văn bản của trường trong tài liệu dự án."),
    # ---- Tài khoản
    _p("account.profile", "Tài khoản", "Xem thông tin cá nhân, sửa liên hệ, xem và đóng phiên đăng nhập", **_EVERYONE_OWN),
    _p("account.password", "Tài khoản", "Tự đổi mật khẩu", **{r: OWN for r in BASE_ROLES if r not in (SYSTEM_ADMIN, KNOWLEDGE_ADMIN)},
       note="Hai loại tài khoản quản trị đổi mật khẩu bằng tệp trên máy chủ, để luôn còn một đường vào."),
    _p("account.second_step", "Tài khoản", "Bật, đổi, tắt xác thực hai bước của mình", **_EVERYONE_OWN,
       note="Khi công tắc Bắt buộc xác thực hai bước bật, tài khoản quản trị, người duyệt và công bố điểm phải thiết lập trước khi dùng chức năng khác."),
    _p("account.manage", "Tài khoản", "Tạo, sửa tài khoản, cấp mật khẩu tạm, gỡ xác thực hai bước khi mất điện thoại", SYSTEM_ADMIN=ALL),
    # ---- Thông báo
    _p("announcement.read", "Thông báo", "Đọc thông báo gửi tới mình", **_EVERYONE_OWN),
    _p("announcement.compose", "Thông báo", "Soạn và gửi thông báo (có xem trước, xác nhận)",
       LECTURER=OWN, SUPPORT_OFFICER=OWN, KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL,
       note="Giảng viên, cán bộ quản lý thông báo của mình; quản trị quản lý mọi thông báo."),
    _p("announcement.approve", "Thông báo", "Duyệt thông báo cần người thứ hai duyệt (gửi diện rộng, khẩn)",
       SUPPORT_OFFICER=OTHERS, KNOWLEDGE_ADMIN=OTHERS, SYSTEM_ADMIN=OTHERS,
       note="Không tự duyệt thông báo của mình khi còn người khác có quyền duyệt; nếu chỉ còn một người thì được tự duyệt "
            "và nhật ký ghi rõ là tự duyệt. Người đang trực gửi thông báo khẩn trước, người thứ hai xem lại sau và có thể thu hồi."),
    _p("announcement.duty", "Thông báo", "Phân công người trực được gửi ngay thông báo khẩn",
       KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL, note="Không tự phân công cho mình; mỗi lần phân công có hạn và có nhật ký."),
    # ---- Tri thức
    _p("knowledge.add_document", "Tri thức", "Thêm tài liệu nguồn cho trợ lý",
       KNOWLEDGE_CONTRIBUTOR=REQUEST, KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL,
       note="Tài liệu của cộng tác viên phải được người thứ hai duyệt trước khi công bố."),
    _p("knowledge.publish", "Tri thức", "Duyệt, công bố, gỡ tài liệu nguồn; quản lý nguồn thu thập",
       KNOWLEDGE_ADMIN=OTHERS, SYSTEM_ADMIN=OTHERS),
    _p("policy.author", "Tri thức", "Soạn luật chính sách (bản nháp)",
       KNOWLEDGE_CONTRIBUTOR=OWN, KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL),
    _p("policy.review", "Tri thức", "Duyệt luật chính sách", KNOWLEDGE_ADMIN=OTHERS, SYSTEM_ADMIN=OTHERS,
       note="Không tự duyệt luật mình soạn hoặc sửa sau cùng khi còn người khác có quyền duyệt; nếu chỉ còn một người thì "
            "được tự duyệt và nhật ký ghi rõ là tự duyệt."),
    # ---- Quy chế
    _p("policy.simulate", "Quy chế", "Kiểm tra điều kiện theo quy chế (nhập số liệu, xem điều khoản căn cứ)",
       STUDENT=OWN, LECTURER=OWN, SUPPORT_OFFICER=OWN, KNOWLEDGE_ADMIN=OWN, SYSTEM_ADMIN=OWN,
       note="Sinh viên tự kiểm tra cho mình; giảng viên và cán bộ nhập số liệu của sinh viên đang tư vấn; quản trị "
            "kiểm tra luật đang chạy. Không lưu số liệu đã nhập. Cộng tác viên tri thức không cần chức năng này."),
    # ---- Dữ liệu cá nhân
    _p("privacy.own_data", "Dữ liệu cá nhân", "Xem thông báo quyền riêng tư, đồng ý, yêu cầu tải hoặc xóa dữ liệu của mình",
       **_EVERYONE_OWN),
    _p("privacy.process", "Dữ liệu cá nhân", "Xử lý yêu cầu nhận, sửa hoặc xóa dữ liệu cá nhân", SYSTEM_ADMIN=OTHERS,
       note="Không xử lý yêu cầu của chính mình khi còn một quản trị hệ thống khác. Hệ thống không tự xóa gì: người xử lý làm "
            "rồi trả lời người gửi. Quản trị tri thức không xem hồ sơ của sinh viên nên không có quyền này."),
    # ---- Quản trị
    _p("admin.features", "Quản trị", "Bật, tắt tính năng", KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL),
    _p("admin.overview", "Quản trị", "Tổng quan vận hành, nhật ký kiểm toán, khóa tài khoản",
       KNOWLEDGE_ADMIN=ALL, SYSTEM_ADMIN=ALL),
    _p("admin.records", "Quản trị", "Xóa mềm và khôi phục bản ghi nghiệp vụ", SYSTEM_ADMIN=ALL,
       note="Hồ sơ, lượt đặt phòng, phòng, thông báo, mẫu trả lời, học phần, buổi học, lịch thi. Nhật ký kiểm toán không xóa "
            "được; lịch cá nhân là dữ liệu riêng của từng người nên không nằm ở đây. Quản trị tri thức không xem hồ sơ của "
            "sinh viên nên không có quyền này."),
)
BY_KEY = {p.key: p for p in MATRIX}
if len(BY_KEY) != len(MATRIX):
    raise ValueError("duplicate permission keys")


def _names(roles: Iterable[object]) -> set[str]:
    return {str(getattr(r, "value", r)) for r in roles}


def scope(roles: Iterable[object], key: str) -> str | None:
    """The widest reach any of these roles has for the permission, or None."""
    held = dict(BY_KEY[key].grants)
    found = [held[r] for r in _names(roles) if r in held]
    return max(found, key=_ORDER.index) if found else None


def allows(roles: Iterable[object], key: str, *scopes: str) -> bool:
    """True when one of the roles holds the permission (with one of `scopes`, when given)."""
    held = dict(BY_KEY[key].grants)
    return any(r in held and (not scopes or held[r] in scopes) for r in _names(roles))


def roles_with(key: str, *scopes: str) -> frozenset[str]:
    return frozenset(r for r, s in BY_KEY[key].grants if not scopes or s in scopes)


def sole_approver(key: str, actor_subject_id: str, accounts: Iterable[dict], is_active=lambda subject_id: True) -> bool:
    """Separation of duties (owner decision 2026-12-21). An OTHERS permission forbids approving one's own item while
    another active account holds the same permission, so a second person can approve it. When the actor is the only
    active holder nobody else could ever approve, so the actor may, and the caller audits it as a self-approval.

    `accounts` rows carry `subject_id` and `roles`; `is_active(subject_id)` is False for a locked or removed account."""
    holders = roles_with(key, OTHERS, ALL)
    return not any(
        a.get("subject_id") != actor_subject_id and _names(a.get("roles") or ()) & holders and is_active(a.get("subject_id"))
        for a in accounts)
