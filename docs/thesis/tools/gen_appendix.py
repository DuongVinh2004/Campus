# Writes src/91-appendix-generated.md (rules, permissions, data dictionary, test scenarios) and the operation counts of Appendix C.
# Run from docs/thesis: python -X utf8 tools/gen_appendix.py
# Codes, levels, legal basis, grants, notes, columns and counts come from the code; only the Vietnamese explanations are written here.
# Every rule, permission, table and API group must have an explanation and every explanation must match one of them, or the script stops.
import collections
import json
import pathlib
import re
import sys

sys.path[:0] = ["../../services/api/src", "../..", "../../scripts/uat"]
import flows  # noqa: E402
import flows_campus  # noqa: E402, F401 -- each module adds its cases to flows.CASES
import flows_chat  # noqa: E402, F401
import flows_learning  # noqa: E402, F401
import flows_records  # noqa: E402, F401
import flows_training  # noqa: E402, F401
from campus247.domain import access_matrix as matrix  # noqa: E402
from campus247.domain.training import rules as training  # noqa: E402
from campus247.features import registry  # noqa: E402

SCHEMA = json.loads(pathlib.Path("notes/schema-20261229.json").read_text(encoding="utf8"))
CONTRACT = json.loads(pathlib.Path("../../contracts/openapi/v1/runtime.json").read_text(encoding="utf8"))
out: list[str] = []


def same(name: str, real, written) -> None:
    real, written = set(real), set(written)
    if real != written:
        sys.exit(f"{name}: missing {sorted(real - written)}, unknown {sorted(written - real)}")


def said(text: str) -> str:
    text = re.sub(r"Phòng (?:QLĐT|Đào tạo)", "Phòng Quản lý đào tạo", text).replace("“", "\"").replace("”", "\"")
    text = re.sub(r"\b(\d{3}) dạng problem\+json", r"\1 dạng problem+json", text)
    return text.replace("|", "\\|")


# ---------------------------------------------------------------------------------------------------- the 44 rules
RULE_GROUPS = {
    "Kế hoạch năm học và học kỳ": {
        "TWO_MAIN_TERMS": "Một năm học có đúng hai học kỳ chính",
        "TERM_WEEKS_TOO_FEW": "Học kỳ chính có ít nhất 15 tuần học và 3 tuần thi; học kỳ phụ có ít nhất 5 tuần học và 1 tuần thi",
        "SUMMER_TERM_NEEDS_DECISION": "Học kỳ phụ chỉ được tổ chức khi đã ghi quyết định của Hiệu trưởng",
        "YEAR_PLAN_LATE": "Kế hoạch năm học trình muộn hơn 6 tuần trước ngày bắt đầu năm học",
        "TIMETABLE_LATE": "Thời khóa biểu công bố muộn hơn 4 tuần trước học kỳ, hoặc công bố sau khi đã mở đăng ký học phần",
    },
    "Lịch của lớp học phần": {
        "MEETING_OUTSIDE_TERM": "Buổi học nằm ngoài các tuần của học kỳ",
        "NOT_SPREAD": "Lớp không học tập trung nhưng số giờ các tuần không đều, có tuần trống hoặc có buổi ngoài các tuần học",
        "CONCENTRATED_LOAD": "Lớp học tập trung vượt 15 giờ một tuần hoặc 4 giờ một ngày; giờ tính theo 50 phút",
        "SPECIAL_NEEDS_DECISION": "Lớp học tập trung có buổi thực hành, thí nghiệm hoặc là học phần đặc thù mà chưa có quyết định lịch học của Hiệu trưởng",
        "ONLINE_SHARE": "Tín chỉ học trực tuyến vượt 30% tổng khối lượng của chương trình",
        "ON_DAY_OFF": "Buổi học hoặc buổi thi rơi vào ngày nghỉ",
        "OUTSIDE_TEACHING_HOURS": "Lớp có buổi ngoài khung giờ giảng dạy, từ 6:30 đến 20:30, thứ Hai đến thứ Bảy",
    },
    "Phòng và giảng viên": {
        "ROOM_CLASH": "Hai buổi học, buổi thi hoặc lượt đặt phòng cùng phòng, chồng giờ",
        "ROOM_TOO_SMALL": "Số chỗ của phòng ít hơn sĩ số tối đa; các lớp học chung hoặc thi chung thì cộng lại",
        "ROOM_KIND": "Buổi thí nghiệm xếp ở phòng không phải phòng thí nghiệm",
        "ROOM_OUT_OF_SERVICE": "Phòng đã báo tạm ngừng sử dụng mà lớp vẫn có lịch ở đó",
        "LECTURER_CLASH": "Một giảng viên có hai buổi chồng giờ; dạy chung nhiều lớp của cùng học phần ở một phòng không tính là trùng",
        "LECTURER_OUTSIDE_DEPARTMENT": "Giảng viên hoặc người phân công không thuộc bộ môn của học phần",
        "SECTION_UNASSIGNED": "Lớp chưa được phân công giảng viên; cảnh báo khi công bố, chặn khi chốt học kỳ",
    },
    "Đăng ký học phần": {
        "ROUND_CLOSED": "Không có đợt đăng ký loại tương ứng đang mở; đợt nguyện vọng chỉ nhận lớp mở theo nguyện vọng",
        "SECTION_NOT_OFFERED": "Lớp không mở cho chương trình hoặc lớp hành chính của sinh viên",
        "SECTION_FULL": "Lớp đã đủ sĩ số tối đa",
        "TUITION_HOLD": "Phòng Quản lý đào tạo đang dừng đăng ký học tập của sinh viên trong học kỳ vì nộp học phí muộn",
        "STUDENT_CLASH": "Lớp định đăng ký chồng giờ với lớp đã đăng ký",
        "DUPLICATE_COURSE": "Đã đăng ký một lớp khác của cùng học phần trong học kỳ",
        "CREDITS_ABOVE_MAX": "Tổng tín chỉ vượt 3/2 khối lượng trung bình một học kỳ của chương trình",
        "CREDITS_BELOW_MIN": "Tổng tín chỉ thấp hơn 2/3 khối lượng trung bình; cảnh báo khi đang đăng ký, vào danh sách khi đóng đợt",
        "NOT_REGISTERED": "Sinh viên không đăng ký học phần nào khi đóng đợt",
        "PREREQUISITE_MISSING": "Chưa học và đạt học phần tiên quyết",
        "PREREQUISITE_PENDING": "Đã học học phần tiên quyết nhưng điểm chưa công bố",
        "PRIOR_MISSING": "Chưa học học phần học trước (không cần đạt)",
        "COREQUISITE_MISSING": "Chưa đăng ký học phần song hành trong cùng học kỳ",
        "COREQUISITE_DROP": "Hủy một học phần mà học phần song hành của nó vẫn còn đăng ký, ở lần học đầu",
    },
    "Lịch thi": {
        "FINAL_OUTSIDE_EXAM_WEEKS": "Buổi thi cuối kỳ nằm ngoài các tuần thi",
        "MIDTERM_OUTSIDE_TERM": "Buổi thi giữa kỳ nằm ngoài học kỳ",
        "EXAM_STUDENT_CLASH": "Một sinh viên có hai buổi thi chồng giờ",
        "EXAM_SEATS": "Tổng số chỗ của các phòng thi ít hơn số sinh viên dự thi",
        "EXAM_CLASS_CLASH": "Buổi thi trùng giờ một buổi học của chính các sinh viên đó; với đề nghị dạy bù thì chặn",
    },
    "Dữ liệu đã phát sinh và danh mục": {
        "CLASS_GRADED": "Bảng điểm của lớp đã gửi duyệt hoặc công bố, nên không hủy lớp hay thêm sinh viên được",
        "CLASS_RECORDED": "Thay đổi làm mất hoặc làm lệch các buổi đã điểm danh, các điểm đã nhập",
        "CLASS_UNKNOWN": "Mã lớp hành chính không có sinh viên nào",
        "DEPARTMENT_NAME_TAKEN": "Đã có bộ môn mang tên này",
        "PROGRAM_UNKNOWN": "Mã ngành của tệp chương trình chưa có sinh viên hay chương trình nào",
        "CURRICULUM_IN_USE": "Xóa một chương trình đang có sinh viên theo học",
    },
}
LEVEL = {training.BLOCK: "Chặn", training.WARN: "Cảnh báo", training.LIST: "Liệt kê"}


def basis(text: str) -> str:
    return "–" if text == training.NO_BASIS else re.sub(r"\bST\b", "Sổ tay", text.replace("QĐ 1486 ", "")).replace("(ĐKMH đóng 4 tuần trước học kỳ)", "").strip()


written = [c for g in RULE_GROUPS.values() for c in g]
same("rules", training.RULES, written)
levels = collections.Counter(LEVEL[level] for level, _ in training.RULES.values())
grounded = sum(b != training.NO_BASIS for _, b in training.RULES.values())
out += ["# PHỤ LỤC G. DANH MỤC QUY TẮC XẾP THỜI KHÓA BIỂU VÀ ĐĂNG KÝ HỌC PHẦN", "",
        f"@tbl:rules liệt kê đủ {len(written)} quy tắc của phân hệ đào tạo, lấy từ `domain/training/rules.py`. Mức xử lý có ba loại: **chặn** thì không xác nhận "
        f"được thao tác ({levels['Chặn']} quy tắc), **cảnh báo** thì vẫn xác nhận được sau khi đọc ({levels['Cảnh báo']} quy tắc), **liệt kê** thì ghi vào danh sách "
        f"cho Phòng Quản lý đào tạo xem ({levels['Liệt kê']} quy tắc). Cột căn cứ ghi điều của quy chế đào tạo ban hành theo Quyết định 1486 [@qd1486] hoặc trang của sổ tay "
        f"sinh viên [@sotay2026]. Có {grounded} quy tắc có căn cứ văn bản; {len(written) - grounded} quy tắc còn lại ghi dấu \"–\", là yêu cầu kỹ thuật hoặc tổ chức mà "
        "tài liệu công khai của Trường không nêu, và hệ thống cũng hiện rõ điều đó cho người dùng.", "",
        f"Bảng: Danh mục {len(written)} quy tắc của phân hệ đào tạo {{#tbl:rules widths=28,41,13,18}}", "", "| Mã quy tắc | Nội dung | Mức | Căn cứ |", "|---|---|---|---|"]
for group, rows in RULE_GROUPS.items():
    out.append(f"| **{group}** | | | |")
    for code, text in rows.items():
        level, base = training.RULES[code]
        out.append(f"| {code} | {text} | {LEVEL[level]} | {basis(base)} |")
out += ["", "Một số quy tắc đổi mức theo tình huống, như đã ghi trong cột nội dung. Mức trong bảng là mức mặc định khai báo ở mã nguồn.", ""]

# ---------------------------------------------------------------------------------------------------- 68 permissions
SCOPES = {"ALL": "✔", "OWN": "M", "MEMBER": "L", "REQUEST": "Y", "OTHERS": "K"}
COLUMNS = [("STUDENT", "SV"), ("LECTURER", "GV"), ("DEPARTMENT_HEAD", "BM"), ("TRAINING_OFFICER", "ĐT"), ("ACADEMIC_BOARD", "BGH"),
           ("SUPPORT_OFFICER", "CB"), ("KNOWLEDGE_CONTRIBUTOR", "CTV"), ("KNOWLEDGE_ADMIN", "QTT"), ("SYSTEM_ADMIN", "QTHT")]
same("roles", matrix.ROLES, [c for c, _ in COLUMNS])
same("scopes", matrix.SCOPE_LABELS, SCOPES)
areas = collections.OrderedDict()
for p in matrix.MATRIX:
    areas.setdefault(p.area, []).append(p)
notes = [p for p in matrix.MATRIX if p.note]
out += ["# PHỤ LỤC H. MA TRẬN PHÂN QUYỀN VÀ TÍNH NĂNG ĐANG BẬT", "", "## H.1 Ma trận phân quyền đầy đủ", "",
        f"@tbl:uam-full là toàn bộ {len(matrix.MATRIX)} quyền trong `domain/access_matrix.py`, bảng quyền gốc của hệ thống. Máy chủ kiểm quyền theo bảng này, hoặc theo tập vai trò được kiểm thử giữ khớp với bảng. Tên cột và ký hiệu giống "
        "@tbl:uam ở mục 3.5: **✔** toàn bộ; **M** của mình; **L** lớp hoặc bộ môn mình; **Y** có điều kiện; **K** chỉ của người khác, không tự duyệt; **–** không có quyền. "
        "Cột BM ghi phần quyền thêm của trưởng bộ môn so với giảng viên.", "",
        f"Bảng: Ma trận phân quyền đầy đủ, {len(matrix.MATRIX)} quyền {{#tbl:uam-full widths=30,6.5,6.5,6.5,6.5,8,6.5,8.5,8.5,10.5}}", "",
        "| Quyền | " + " | ".join(s for _, s in COLUMNS) + " |", "|---|" + ":-:|" * len(COLUMNS)]
for area, permissions in areas.items():
    out.append(f"| **{area}** |" + " |" * len(COLUMNS))
    for p in permissions:
        grants = {str(k): str(v) for k, v in dict(p.grants).items()}
        out.append(f"| {p.title} (`{p.key}`) | " + " | ".join(SCOPES[grants[c]] if c in grants else "–" for c, _ in COLUMNS) + " |")
out += ["", f"Có {len(notes)} quyền kèm điều kiện hoặc ngoại lệ. @tbl:uam-notes chép lại phần ghi chú của các quyền này từ mã nguồn.", "",
        "Bảng: Điều kiện và ngoại lệ của từng quyền {#tbl:uam-notes widths=30,70}", "", "| Quyền | Điều kiện, ngoại lệ |", "|---|---|"]
out += [f"| `{p.key}` | {p.note.replace('Phòng Đào tạo', 'Phòng Quản lý đào tạo')} |" for p in notes] + [""]

# ---------------------------------------------------------------------------------------------------- data dictionary
OPS, PG = SCHEMA["sqlite"]["campus-ops.sqlite3"], SCHEMA["postgresql"]
COMMON = {"trn_": ["created_at", "updated_at", "revision", "deleted_at", "source"], "rec_": ["created_at", "updated_at", "revision", "source"],
          "acc_": ["created_at", "updated_at", "revision", "source"], "learning.": ["tenant_id", "record_key", "payload"]}


def columns(table: str) -> str:
    if table in PG:
        names, keys = PG[table]["columns"], []
    else:
        cols = next(t[table] for t in SCHEMA["sqlite"].values() if table in t)
        names, keys = [c["name"] for c in cols], [c["name"] for c in cols if c["pk"]]
    prefix = next((p for p in COMMON if table.startswith(p)), "")
    shared = COMMON.get(prefix, [])
    shown = [n for n in names if n not in shared or not set(shared) <= set(names)]
    text = ", ".join(f"**{n}**" if n in keys else n for n in shown)
    return text or "(chỉ có các cột chung)"


def dictionary(label: str, caption: str, tables: dict[str, str]) -> list[str]:
    return [f"Bảng: {caption} {{#tbl:{label} widths=28,32,40}}", "", "| Bảng | Mục đích | Cột |", "|---|---|---|",
            *(f"| {t} | {why} | {columns(t)} |" for t, why in tables.items()), ""]


SERVICE = {
    "ops_tickets": "Hồ sơ thủ tục: loại, nội dung, trạng thái, đơn vị và người đang xử lý, đồng hồ hạn xử lý",
    "ops_ticket_events": "Dòng thời gian của hồ sơ: trả lời, chuyển trạng thái, ghi chú nội bộ",
    "ops_ticket_attachments": "Tệp đính kèm và kết quả quét mã độc",
    "ops_ticket_ratings": "Đánh giá của sinh viên sau khi hồ sơ được giải quyết",
    "ops_reply_templates": "Mẫu trả lời dùng chung của cán bộ",
    "proc_runs": "Một lần làm thủ tục theo từng bước: giá trị đã điền và nguồn của từng giá trị",
    "proc_previews": "Bản xem trước của một lần làm thủ tục, dùng một lần",
}
ROOMS = {
    "ops_rooms": "Danh mục phòng: tòa nhà, tầng, sức chứa, loại, tình trạng sử dụng",
    "ops_room_bookings": "Lượt đặt và yêu cầu mượn phòng, kèm quyết định duyệt",
    "ops_booking_previews": "Bản xem trước của một lượt đặt phòng, dùng một lần",
    "ops_schedule": "Lịch của từng người: buổi học, buổi dạy, buổi thi, sự kiện cá nhân",
    "ops_notifications": "Thông báo hệ thống gửi cho từng người và thời điểm đã đọc",
    "ops_reminder_prefs": "Loại nhắc việc mà người dùng bật hoặc tắt",
    "ops_reminders_sent": "Các lời nhắc đã gửi, để không gửi lại",
    "nudge_states": "Trạng thái của từng việc cần nhắc: đang hoãn, đã bỏ qua",
    "nudge_daily": "Số lời nhắc đã gửi cho mỗi người trong ngày",
    "ops_push_subscriptions": "Thiết bị đã đăng ký nhận thông báo đẩy",
    "ops_push_outbox": "Hàng chờ gửi thông báo đẩy",
}
NOTICES = {
    "ann_announcements": "Thông báo do cán bộ, giảng viên soạn: nội dung, đối tượng nhận, thời gian đăng, trạng thái",
    "ann_revisions": "Các phiên bản nội dung của một thông báo đã gửi",
    "ann_pending_revisions": "Bản sửa đang chờ người thứ hai duyệt",
    "ann_deliveries": "Mỗi dòng là một người nhận của một thông báo: đã giao, đã đọc, đã xác nhận phiên bản nào",
    "ann_approvals": "Quyết định duyệt hoặc trả lại thông báo",
    "ann_previews": "Bản xem trước trước khi gửi, sửa hoặc thu hồi",
    "ann_idempotency": "Kết quả của thao tác đã làm theo khóa chống trùng",
    "ann_duty": "Người trực được gửi ngay thông báo khẩn: từ ngày, đến ngày, ai phân công, ai gỡ",
    "ann_first_sends": "Thông báo khẩn đã gửi trước khi có người thứ hai: ai gửi, lý do, người xem lại và kết luận",
    "ann_requests": "Nội dung yêu cầu của mỗi khóa chống trùng, để phát hiện khóa bị dùng cho nội dung khác",
}
ACCOUNTS = {
    "acc_people": "Người dùng: tên đăng nhập, vai trò, mã sinh viên hoặc mã cán bộ, lớp, chương trình, bộ môn",
    "acc_credentials": "Mật khẩu đã băm bằng scrypt kèm muối riêng, hạn của mật khẩu tạm, mốc vô hiệu các phiên cũ",
    "acc_sessions": "Phiên đăng nhập đang mở: giá trị băm của mã phiên, thiết bị, địa chỉ mạng rút gọn",
    "acc_second_step": "Xác thực hai bước: khóa đã mã hóa, giá trị băm của các mã dự phòng, số thứ tự của mã dùng gần nhất, số lần nhập sai",
    "acc_profiles": "Thông tin liên hệ do người dùng tự khai",
    "acc_previews": "Bản xem trước của thao tác quản lý tài khoản",
    "acc_stamp": "Số phiên bản của danh bạ, để các tiến trình biết khi nào phải đọc lại",
    "ops_account_locks": "Tài khoản đang bị khóa và lý do",
    "ops_privacy_requests": "Yêu cầu nhận bản sao, sửa hoặc xóa dữ liệu cá nhân và kết quả xử lý",
    "ops_audit": "Nhật ký kiểm toán: ai làm gì, trên đối tượng nào, lúc nào",
    "ops_layout_history": "Các lần nâng phiên bản lược đồ: phân hệ, số phiên bản, thời điểm",
    "ops_meta": "Phiên bản lược đồ và dấu mốc các lần chuyển đổi dữ liệu",
}
TRAINING = {
    "trn_years": "Năm học, trạng thái trình duyệt và quyết định của Ban giám hiệu",
    "trn_terms": "Học kỳ: ngày bắt đầu, số tuần học, số tuần thi, bộ tiết học, trạng thái công bố và chốt",
    "trn_rounds": "Các đợt đăng ký học phần, lấy nguyện vọng, rút bớt",
    "trn_decisions": "Quyết định của Hiệu trưởng về học kỳ phụ hoặc lịch học đặc thù",
    "trn_period_sets": "Giờ bắt đầu và kết thúc của từng tiết",
    "trn_departments": "Bộ môn và khoa quản lý",
    "trn_courses": "Học phần: số tín chỉ, bộ môn, số giờ, loại phòng cần dùng",
    "trn_curricula": "Chương trình đào tạo theo ngành và khóa",
    "trn_curriculum_items": "Học phần trong chương trình: học kỳ dự kiến, tiên quyết, học trước, song hành",
    "trn_sections": "Lớp học phần: sĩ số tối đa, hình thức học, giảng viên, trạng thái",
    "trn_meetings": "Buổi học hằng tuần của lớp: thứ, tiết, phòng, các tuần học, thay đổi theo tuần",
    "trn_makeups": "Buổi học bù",
    "trn_exams": "Buổi thi giữa kỳ, cuối kỳ và các phòng thi",
    "trn_enrolments": "Đăng ký học phần của sinh viên và trạng thái",
    "trn_wishes": "Nguyện vọng mở lớp của sinh viên",
    "trn_withdrawals": "Yêu cầu rút bớt học phần và quyết định",
    "trn_teaching_requests": "Đề nghị nghỉ dạy kèm buổi dạy bù và quyết định",
    "trn_waitlist": "Hàng chờ chỗ của lớp đã đủ sĩ số: thứ tự vào hàng và kết quả (đang chờ, được xếp, bị bỏ qua, tự rời, đóng đợt)",
    "trn_holds": "Sinh viên đang bị dừng đăng ký học tập trong một học kỳ, lý do và người ghi",
    "trn_previews": "Bản xem trước của thao tác đào tạo, các quy tắc bị vi phạm và kết quả sau khi xác nhận",
    "trn_outbox": "Hàng chờ các việc phải làm sau khi công bố: dựng lịch cá nhân, đồng bộ lớp học liệu, gửi thông báo",
    "trn_learning_links": "Đối chiếu học kỳ, học phần, lớp của phân hệ đào tạo với bản ghi tương ứng ở kho học liệu",
    "trn_timetable_stamp": "Dấu phiên bản của thời khóa biểu, đổi mỗi khi dữ liệu lịch thay đổi để bỏ bộ nhớ đệm",
}
RECORDS = {
    "rec_attendance_sheets": "Bảng điểm danh của một buổi học",
    "rec_attendance_marks": "Tình trạng của từng sinh viên trong buổi: có mặt, muộn, vắng có phép, vắng không phép",
    "rec_attendance_changes": "Lịch sử sửa điểm danh: giá trị trước, sau và lý do",
    "rec_leave_requests": "Đơn xin nghỉ học và quyết định của giảng viên",
    "rec_grade_schemes": "Cơ cấu điểm của học phần trong một học kỳ",
    "rec_grade_sheets": "Bảng điểm của lớp và bước hiện tại: nhập, gửi duyệt, duyệt, công bố, trả lại",
    "rec_scores": "Điểm thành phần, lưu số nguyên theo phần mười điểm",
    "rec_standings": "Tình trạng đặc biệt của sinh viên trong bảng điểm: vắng thi, hoãn thi, điểm F do vắng quá mức",
    "rec_results": "Kết quả học phần đã công bố; mỗi lần sửa thêm một phiên bản, không ghi đè",
    "rec_grade_changes": "Đề nghị sửa điểm sau công bố, người đề nghị, người duyệt, người áp dụng",
    "rec_term_settings": "Hạn nhập điểm của học kỳ",
    "rec_appeal_answers": "Câu trả lời giữ nguyên điểm cho hồ sơ phúc khảo, chờ người thứ hai xác nhận",
    "rec_appeal_examiners": "Giảng viên được phân công chấm lại một đơn phúc khảo; đổi người thì giữ dòng cũ",
    "rec_advisors": "Phân công cố vấn học tập theo lớp hành chính, có ngày bắt đầu và kết thúc",
    "rec_assignments": "Bài tập của lớp: hạn nộp, nộp trễ, số lần nộp, dạng bài nhận",
    "rec_submissions": "Từng lần nộp bài của sinh viên",
    "rec_submission_files": "Tệp nộp kèm và kết quả quét mã độc",
    "rec_assignment_marks": "Điểm và nhận xét của bài tập",
    "rec_exam_lists": "Danh sách dự thi của một buổi thi",
    "rec_exam_seats": "Số báo danh, phòng thi, tình trạng dự thi của từng sinh viên",
    "rec_exam_proctors": "Giám thị của từng phòng thi",
    "rec_exam_requests": "Đơn xin hoãn thi và quyết định",
    "rec_told": "Các mức cảnh báo vắng học đã gửi, để mỗi mức chỉ báo một lần",
    "rec_previews": "Bản xem trước của thao tác về lớp học, điểm, bài tập, thi, cố vấn",
}
campus_groups = [SERVICE, ROOMS, NOTICES, ACCOUNTS, TRAINING, RECORDS]
same("campus-ops tables", OPS, [t for g in campus_groups for t in g])

SMALL = {
    "conversations.sqlite3": ("Hội thoại với trợ lý", {
        "conversation": "Hội thoại của một người dùng; nội dung mô tả nằm trong một bản ghi JSON",
        "message": "Tin nhắn theo thứ tự trong hội thoại, gồm câu trả lời và trích dẫn",
        "conversation_turn": "Biên nhận của từng lượt hỏi, để gửi lại không bị xử lý hai lần",
        "conversation_schema": "Phiên bản lược đồ", "conversation_tenant": "Đơn vị sở hữu tệp dữ liệu"}),
    "answer-receipts.sqlite3": ("Biên nhận câu trả lời", {
        "answer_receipts": "Các nguồn, phép kiểm và bản phát hành đứng sau một câu trả lời, để xem lại sau này",
        "answer_receipt_notices": "Người hỏi đã được báo khi nguồn của câu trả lời cũ thay đổi"}),
    "answer-quality.sqlite3": ("Chất lượng câu trả lời", {
        "answer_ratings": "Đánh giá hữu ích hoặc không hữu ích theo văn bản được trích, không kèm người đánh giá",
        "answer_gaps": "Lượt bị từ chối, gom nhóm theo lý do và chủ đề",
        "answer_gap_decisions": "Quyết định của quản trị tri thức cho từng nhóm",
        "verification_counts": "Số phát biểu bị loại theo từng lý do, mỗi ngày"}),
    "gap-reports.sqlite3": ("Báo cáo thiếu thông tin", {
        "gap_reports": "Câu hỏi đã che dữ liệu cá nhân, hạn lưu, giá trị băm của mã biên nhận",
        "gap_report_decisions": "Quyết định cho báo cáo và bản phát hành đã giải quyết",
        "gap_report_senders": "Số báo cáo mỗi người gửi trong ngày; người gửi lưu dưới dạng giá trị băm"}),
    "policy-rules.sqlite3": ("Quy tắc chính sách", {
        "rule_drafts": "Bản nháp của quy tắc", "rule_reviews": "Ý kiến duyệt bản nháp",
        "rule_versions": "Phiên bản đã phát hành, gắn với bản phát hành tri thức và giá trị băm của nguồn",
        "rule_test_vectors": "Bộ số liệu thử và kết quả mong đợi của từng phiên bản",
        "rule_evaluations_stats": "Số lượt kiểm tra điều kiện theo chủ đề và kết quả, không lưu số liệu đã nhập",
        "rule_previews": "Bản xem trước của thao tác phát hành, ngừng dùng", "rule_idempotency": "Khóa chống trùng",
        "rule_audit": "Nhật ký thao tác trên quy tắc"}),
    "feature-flags.sqlite3": ("Bật tắt tính năng", {
        "ff_overrides": "Giá trị đang áp dụng của từng công tắc: đối tượng, hạn, lý do, người đổi",
        "ff_previews": "Bản xem trước khi đổi công tắc", "ff_audit": "Lịch sử đổi công tắc", "ff_meta": "Phiên bản lược đồ và phiên bản cấu hình"}),
    "actor-state.sqlite3": ("Trạng thái theo người dùng", {
        "campus_preparation": "Bản nháp hồ sơ đang chuẩn bị", "campus_preparation_revision": "Các phiên bản của bản nháp",
        "campus_preparation_preview": "Bản xem trước của bản nháp", "campus_preparation_receipt": "Biên nhận lưu bản nháp, để gửi lại không lưu hai lần",
        "unified_actor_state": "Trạng thái dùng chung theo từng người, ví dụ khai báo đồng ý",
        "unified_state_revision": "Lịch sử của trạng thái", "unified_state_receipt": "Biên nhận ghi trạng thái", "unified_state_schema": "Phiên bản lược đồ"}),
    "write-previews.sqlite3": ("Mã xác nhận thao tác", {
        "preview_binding": "Dấu vân tay của nội dung đã xem trước", "preview_metadata": "Người, phiên và hạn của bản xem trước",
        "preview_consumed": "Bản xem trước đã dùng"}),
    "action-idempotency.sqlite3": ("Chống trùng thao tác", {
        "idempotency_record": "Khóa chống trùng, dấu vân tay của yêu cầu và kết quả đã trả"}),
    "login-throttle.sqlite3": ("Giới hạn đăng nhập", {
        "login_attempt": "Lần đăng nhập sai gần đây; tên và địa chỉ lưu dưới dạng giá trị băm có muối", "login_salt": "Muối dùng để băm"}),
    "sign-in-log.sqlite3": ("Nhật ký đăng nhập", {
        "sign_in": "Kết quả từng lần đăng nhập, tài khoản, địa chỉ mạng rút gọn", "sign_in_salt": "Muối dùng để băm"}),
    "source-reviews.sqlite3": ("Rà soát nguồn", {
        "source_reviews": "Lần gần nhất một nguồn được người phụ trách rà lại"}),
}
same("other SQLite files", set(SCHEMA["sqlite"]) - {"campus-ops.sqlite3"}, SMALL)
for name, (_, tables) in SMALL.items():
    same(name, SCHEMA["sqlite"][name], tables)

KNOWLEDGE = {
    "knowledge_source": "Nguồn tri thức, ví dụ một quy chế: tên, đơn vị ban hành, mức thẩm quyền, trạng thái duyệt",
    "document_version": "Phiên bản của một nguồn: ngày hiệu lực, giá trị băm nội dung, trạng thái",
    "knowledge_chunk": "Đoạn văn bản được truy hồi: vị trí điều khoản, trang, nội dung, vector nhúng",
    "knowledge_chunk_input": "Văn bản đã dùng để tính vector của đoạn và nguồn gốc của nó",
    "knowledge_artifact": "Tệp gốc và tệp dẫn xuất, đặt tên theo giá trị băm",
    "knowledge_source_scope": "Đơn vị sở hữu nguồn và người tạo",
    "knowledge_ingest_version": "Kết quả xử lý một phiên bản và trạng thái duyệt",
    "knowledge_ingestion_job": "Việc xử lý tài liệu trong hàng chờ, có hạn giữ việc và số thứ tự chống ghi chồng",
    "knowledge_job_step": "Kết quả từng bước của một việc xử lý, để làm tiếp sau sự cố",
    "knowledge_review": "Từng lượt duyệt của người duyệt trên đúng nội dung đã xem",
    "knowledge_release": "Bản phát hành: tập tài liệu được phục vụ cùng nhau",
    "knowledge_release_member": "Phiên bản của từng nguồn trong một bản phát hành",
    "knowledge_release_seal": "Dấu niêm phong; bản đã niêm phong không sửa được nữa",
    "knowledge_release_pointer": "Bản phát hành đang phục vụ của đơn vị",
    "knowledge_release_preview": "Bản xem trước của thao tác phát hành",
    "knowledge_runtime_ack": "Bản phát hành mà mỗi tiến trình phục vụ đang dùng",
    "knowledge_platform_request": "Khóa chống trùng của thao tác trên kho tri thức",
    "knowledge_source_disposition": "Phân loại một tệp: trùng, cũ, ngoài phạm vi",
    "knowledge_document_edition": "Ấn bản của văn bản: số hiệu, ngày ban hành, cơ quan",
    "knowledge_intake": "Một lần tiếp nhận tệp",
    "knowledge_intake_fetch": "Thông tin tải về khi tệp lấy từ địa chỉ web",
    "knowledge_intake_issue": "Điểm cần người xem ở một lần tiếp nhận",
    "knowledge_intake_resolution": "Cách xử lý một lần tiếp nhận và phiên bản tạo ra",
    "knowledge_version_lineage": "Phiên bản thuộc ấn bản nào và từ lần tiếp nhận nào",
    "knowledge_edition_decision": "Quyết định về thông tin nhận dạng của ấn bản",
    "knowledge_edition_relation_decision": "Quyết định về quan hệ giữa hai ấn bản, ví dụ thay thế",
    "knowledge_rendition_correction": "Đề nghị sửa chữ trích từ tài liệu",
    "knowledge_rendition_correction_review": "Ý kiến duyệt đề nghị sửa chữ",
    "knowledge_rendition_correction_result": "Phiên bản sinh ra sau khi sửa chữ",
    "retrieval_profile": "Bộ tham số truy hồi đã cố định và được phê duyệt",
    "embedding_index_manifest": "Thông tin của một chỉ mục vector: mô hình nhúng, số đoạn, giá trị băm",
    "embedding_index_active_pointer": "Chỉ mục vector đang dùng",
    "audit_event": "Nhật ký thao tác trên kho tri thức",
    "outbox_event": "Sự kiện chờ phát sau khi giao dịch ghi xong",
}
PIPELINE = {
    "knowledge_auto_publication": "Trạng thái của tài liệu trên đường từ tải lên tới phục vụ, người gửi, người duyệt, lỗi nếu có",
    "knowledge_auto_publication_event": "Lịch sử chuyển trạng thái",
    "knowledge_service_identity": "Tài khoản kỹ thuật dùng cho bước tự động",
    "rag_v2_index_registry": "Các chỉ mục truy hồi đã dựng và trạng thái",
    "rag_v2_index_ack": "Chỉ mục mà mỗi tiến trình API đang nạp",
    "knowledge_worker_status": "Nhịp báo của tiến trình xử lý tài liệu",
    "knowledge_crawl_source": "Nguồn thu thập từ web: địa chỉ, phạm vi, chu kỳ",
    "knowledge_crawl_page": "Trang đã thấy và giá trị băm nội dung, để nhận ra thay đổi",
    "knowledge_crawl_run": "Từng lần thu thập và kết quả",
    "app_rate_limit_hit": "Lượt gọi gần đây theo khóa, dùng chung cho mọi tiến trình API",
}
LEARNING = {
    "learning.tenant_state": "Số phiên bản dữ liệu của đơn vị",
    "learning.terms": "Học kỳ ở kho học liệu", "learning.courses": "Học phần", "learning.offerings": "Lớp học phần",
    "learning.members": "Thành viên của lớp và vai trò", "learning.sessions": "Buổi học của lớp",
    "learning.materials": "Học liệu: tên, phiên bản đang công bố, bật hay tắt trợ giảng",
    "learning.versions": "Phiên bản của học liệu và bản hiển thị",
    "learning.blobs": "Tệp trên ổ đĩa, đặt tên theo giá trị băm",
    "learning.links": "Học liệu gắn vào buổi học", "learning.uploads": "Lượt tải lên đang dở",
    "learning.presentations": "Trạng thái trình chiếu của giảng viên trong buổi học",
    "learning.reading_instructions": "Hướng dẫn đọc trước của giảng viên theo buổi",
    "learning.reader_states": "Trang đang đọc của từng người", "learning.bookmarks": "Trang đã đánh dấu",
    "learning.annotations": "Ghi chú riêng trên trang", "learning.questions": "Câu hỏi của sinh viên trên trang",
    "learning.replies": "Trả lời cho câu hỏi", "learning.notifications": "Thông báo của phần học liệu",
    "learning.previews": "Bản xem trước của thao tác ghi", "learning.receipts": "Biên nhận chống trùng",
    "learning.audit": "Nhật ký thao tác", "learning.jobs": "Việc nền: chuyển định dạng, đọc bản quét", "learning.outbox": "Sự kiện chờ phát",
    "learning.feedback_windows": "Khoảng thời gian nhận phản hồi theo trang của một lớp",
    "learning.page_feedback": "Phản hồi riêng của sinh viên về một trang khó hiểu",
    "learning.page_explanations": "Lời giải thích của giảng viên cho cả lớp ở một trang",
    "learning.version_change_revisions": "Mô tả thay đổi giữa hai phiên bản học liệu",
    "learning.exit_tickets": "Phiếu câu hỏi cuối buổi", "learning.exit_submissions": "Bài trả lời phiếu cuối buổi",
    "learning.exit_reviews": "Nhận xét của giảng viên về phiếu",
    "learning.idea_topics": "Chủ đề của thẻ ý chính", "learning.idea_cards": "Thẻ ý chính gắn với một trang",
    "learning.idea_shares": "Bản chia sẻ của thẻ", "learning.idea_grants": "Người được xem thẻ chia sẻ",
    "learning.ocr_jobs": "Việc đọc chữ từ bản quét", "learning.ocr_page_results": "Chữ đọc được của từng trang",
    "learning.ocr_releases": "Bản chữ đã được giảng viên nhận", "learning.ocr_release_pages": "Từng trang của bản chữ đã nhận",
    "learning.practice_sets": "Bộ câu hỏi luyện tập của giảng viên", "learning.practice_items": "Câu hỏi trong bộ",
    "learning.practice_attempts": "Lượt trả lời của sinh viên, không sửa được sau khi ghi",
    "learning.practice_reviews": "Lịch ôn lại cách quãng của từng câu",
    "learning.concepts": "Khái niệm của lớp", "learning.concept_mastery": "Mức nắm khái niệm ước tính của từng sinh viên",
    "learning.tutor_settings": "Cài đặt gợi ý luyện tập của lớp",
    "learning.tutor_turns": "Gợi ý đã đưa cho sinh viên; câu trả lời tự do chỉ lưu giá trị băm",
    "learning.study_usage": "Số câu hỏi trợ giảng của mỗi sinh viên trong ngày",
    "learning.study_insights": "Số câu hỏi theo trang, người hỏi lưu dưới dạng mã băm có khóa",
}
LEGACY = ["user_identity", "identity_link", "role_binding", "student_profile", "retrieval_run", "conversation", "message", "handover", "action_preview",
          "action_confirmation", "action_execution", "idempotency_record", "ticket", "ticket_event", "document_request", "room", "room_booking",
          "inbox_receipt", "schedule_entry"]
same("PostgreSQL tables", PG, [*KNOWLEDGE, *PIPELINE, *LEARNING, *LEGACY])

DETAIL = {
    "ops_tickets": ("tbl:col-tickets", "Các cột của bảng hồ sơ thủ tục", {
        "id": "Mã nội bộ", "code": "Mã hiển thị, dạng HS-năm-6 chữ số", "owner_subject_id": "Sinh viên gửi hồ sơ", "owner_display": "Họ tên lúc gửi",
        "owner_code": "Mã sinh viên lúc gửi", "service_kind": "Loại thủ tục", "title": "Tiêu đề", "summary": "Nội dung", "fields": "Các trường riêng của loại thủ tục, JSON",
        "status": "Trạng thái theo máy trạng thái ở mục 4.3.1", "priority": "Mức ưu tiên", "assignee_subject_id": "Cán bộ đang xử lý", "assignee_display": "Tên cán bộ đang xử lý",
        "created_at": "Thời điểm gửi", "updated_at": "Lần thay đổi gần nhất", "due_at": "Hạn xử lý", "idempotency_key": "Khóa chống trùng do trình duyệt sinh",
        "paused_at": "Thời điểm bắt đầu dừng đồng hồ, rỗng khi đồng hồ đang chạy", "paused_seconds": "Tổng thời gian đã dừng", "resolved_at": "Thời điểm giải quyết",
        "unit": "Đơn vị đang xử lý", "deleted_at": "Thời điểm quản trị xóa mềm"}),
    "trn_sections": ("tbl:col-sections", "Các cột của bảng lớp học phần", {
        "id": "Mã nội bộ", "term_id": "Học kỳ", "course_id": "Học phần", "section_code": "Mã lớp, duy nhất trong học kỳ", "capacity": "Sĩ số tối đa",
        "delivery": "Học trực tiếp (ONSITE) hoặc trực tuyến (ONLINE)", "concentrated": "Lớp học tập trung", "target_classes": "Các lớp hành chính được đăng ký, JSON; rỗng là mọi lớp",
        "lecturer_subject_id": "Giảng viên được phân công", "lecturer_name": "Tên giảng viên", "status": "DRAFT, OPEN hoặc CANCELLED", "from_wishes": "Lớp mở theo nguyện vọng",
        "learning_offering_id": "Lớp tương ứng ở kho học liệu"}),
    "trn_meetings": ("tbl:col-meetings", "Các cột của bảng buổi học", {
        "id": "Mã nội bộ", "section_id": "Lớp học phần", "code": "Mã buổi trong lớp", "weekday": "Thứ trong tuần, 0 là thứ Hai", "period_from": "Tiết đầu", "period_to": "Tiết cuối",
        "room_code": "Phòng", "weeks": "Danh sách tuần có buổi học, JSON", "kind": "LT lý thuyết, TH thực hành, TN thí nghiệm", "changes": "Thay đổi phòng, giờ của từng tuần, JSON"}),
    "trn_enrolments": ("tbl:col-enrolments", "Các cột của bảng đăng ký học phần", {
        "id": "Mã nội bộ", "section_id": "Lớp học phần", "term_id": "Học kỳ, lặp lại để đặt chỉ mục duy nhất", "course_code": "Học phần, lặp lại vì cùng lý do",
        "student_code": "Mã sinh viên", "subject_id": "Tài khoản của sinh viên", "enrol_source": "Tự đăng ký, ghi danh theo lớp hoặc từ nguyện vọng",
        "status": "ACTIVE, CANCELLED hoặc WITHDRAWN"}),
    "rec_grade_sheets": ("tbl:col-sheets", "Các cột của bảng điểm lớp", {
        "id": "Mã nội bộ", "section_id": "Lớp học phần, mỗi lớp một bảng điểm", "status": "DRAFT, SUBMITTED, APPROVED, PUBLISHED hoặc RETURNED",
        "scheme": "Cơ cấu điểm chụp lại lúc gửi duyệt, JSON", "shared_at": "Thời điểm cho sinh viên xem điểm quá trình", "submitted_by": "Người gửi duyệt", "submitted_at": "Lúc gửi duyệt",
        "approved_by": "Người duyệt", "approved_at": "Lúc duyệt", "published_by": "Người công bố", "published_at": "Lúc công bố", "note": "Lý do trả lại"}),
    "rec_results": ("tbl:col-results", "Các cột của bảng kết quả học phần", {
        "id": "Mã nội bộ", "sheet_id": "Bảng điểm", "enrolment_id": "Đăng ký học phần", "student_code": "Mã sinh viên", "term_id": "Học kỳ", "course_code": "Học phần",
        "credits": "Số tín chỉ lúc công bố", "version": "Phiên bản kết quả, tăng dần", "marks": "Điểm thành phần lúc công bố, JSON", "standing": "Tình trạng đặc biệt",
        "score_x10": "Điểm học phần nhân 10", "letter": "Điểm chữ", "published_at": "Lúc công bố", "published_by": "Người công bố",
        "superseded_by": "Phiên bản thay thế; rỗng là kết quả hiện hành"}),
    "acc_people": ("tbl:col-people", "Các cột của bảng người dùng", {
        "id": "Mã người dùng, dùng ở mọi bảng khác", "origin": "FILE nếu khai báo ở tệp trên máy chủ, APP nếu tạo trên trang quản trị", "username": "Tên đăng nhập, không phân biệt hoa thường",
        "role": "Vai trò", "display_name": "Họ tên", "student_code": "Mã sinh viên", "staff_code": "Mã cán bộ", "class_code": "Lớp hành chính", "program_code": "Mã ngành", "cohort": "Khóa",
        "department_code": "Bộ môn", "heads_department": "Là trưởng bộ môn", "service_unit": "Đơn vị xử lý hồ sơ của cán bộ; để trống nếu là Bộ phận Một cửa"}),
}
UNIQUE = {"ops_tickets": {"code": "Duy nhất", "owner_subject_id": "Cùng idempotency_key là duy nhất"},
          "trn_sections": {"section_code": "Duy nhất trong học kỳ", "term_id": "FK trn_terms", "course_id": "FK trn_courses", "capacity": "> 0"},
          "trn_meetings": {"section_id": "FK trn_sections", "code": "Duy nhất trong lớp", "weekday": "0–6", "period_from": "≤ period_to"},
          "trn_enrolments": {"section_id": "FK trn_sections", "term_id": "FK trn_terms", "course_code": "Cùng học kỳ, sinh viên là duy nhất khi còn ACTIVE"},
          "rec_grade_sheets": {"section_id": "FK trn_sections, duy nhất"},
          "rec_results": {"sheet_id": "FK rec_grade_sheets", "enrolment_id": "FK trn_enrolments; một dòng hiện hành", "term_id": "FK trn_terms", "version": "Duy nhất theo đăng ký"},
          "acc_people": {"origin": "FILE hoặc APP", "username": "Duy nhất", "student_code": "Duy nhất", "staff_code": "Duy nhất"}}
TYPES = {"TEXT": "Chuỗi", "INTEGER": "Số nguyên", "REAL": "Số thực"}

sqlite_total = sum(len(t) for t in SCHEMA["sqlite"].values())

# ------------------------------------------------------------------------------------------- the switches on the server
AREAS = {
    "Lõi, không tắt được": "core", "Trợ lý học vụ": "chat agent input output", "Trợ lý cá nhân, nhắc việc": "assistant proactive reminders",
    "Hồ sơ thủ tục": "services tickets", "Phòng, lịch": "rooms schedule", "Thông báo": "announcements notifications",
    "Học liệu và trợ giảng": "learning", "Kho tri thức": "knowledge", "Quy chế thành luật": "policy", "Đào tạo và đăng ký": "training",
    "Lớp học, điểm, thi": "classes grades advising exams", "Tài khoản, giao diện": "account identity web", "Vận hành": "admin ops",
}
STATES = json.loads(pathlib.Path("notes/features-20261229.json").read_text(encoding="utf8"))
state = {**STATES["client"], **STATES["inside"], **{f.key: True for f in registry.FEATURES if f.locked}}
same("features", [f.key for f in registry.FEATURES], state)
same("feature areas", [f.area for f in registry.FEATURES], " ".join(AREAS.values()).split())
for f in registry.FEATURES:  # a switch that is on opens nothing when the application has none of its routes
    if f.api_prefixes and not any(path.startswith(f.api_prefixes) for path in CONTRACT["paths"]):
        state[f.key] = "absent"
off = [f for f in registry.FEATURES if state[f.key] is not True]
TOLD = {"shadow": " (chạy ngầm, chỉ ghi nhật ký)", "absent": " (không lắp)"}


def named(items) -> str:
    return "; ".join(said(f.title) + TOLD.get(state[f.key], "") for f in items) or "–"


out += ["## H.2 Tính năng đang bật trên máy chủ", "",
        f"@tbl:switches liệt kê {len(registry.FEATURES)} công tắc tính năng khai báo trong `features/registry.py` và trạng thái trên máy chủ sau lần cài ngày 29/12/2026: "
        f"{len(registry.FEATURES) - len(off)} công tắc mở một tính năng đang dùng được; {len(off)} công tắc còn lại đang tắt, chạy ngầm hoặc thuộc phần không lắp. \"Không lắp\" nghĩa là mã có trong kho "
        "nhưng bản đang chạy không có đường dẫn nào của phần đó, nên bật công tắc cũng không mở được gì (mục 5.2).", "",
        "Bảng: Công tắc tính năng và trạng thái trên máy chủ, ngày 29/12/2026 {#tbl:switches widths=18,52,30}", "", "| Nhóm | Đang dùng được | Tắt, chạy ngầm hoặc không lắp |", "|---|---|---|"]
for name, areas in AREAS.items():
    mine = [f for f in registry.FEATURES if f.area in areas.split()]
    out.append(f"| {name} | {named(f for f in mine if state[f.key] is True)} | {named(f for f in mine if state[f.key] is not True)} |")
out.append("")

out += ["# PHỤ LỤC I. TỪ ĐIỂN DỮ LIỆU", "",
        f"Phụ lục này mô tả các bảng dữ liệu của hệ thống ở phiên bản mã được báo cáo. Phần SQLite gồm {sqlite_total} bảng trong {len(SCHEMA['sqlite'])} tệp, đọc từ lược đồ của bản "
        f"sao chạy tại máy; phần PostgreSQL gồm {len(PG)} bảng, đọc từ các tệp di chuyển lược đồ và mã khởi tạo bảng (`docs/thesis/notes/schema-20261229.json`). "
        "Tên cột in đậm là khóa chính của bảng SQLite. Thời gian lưu theo UTC. Cột kiểu chuỗi có ghi chú JSON giữ danh sách hoặc cấu trúc nhỏ không cần truy vấn riêng.", "",
        "## I.1 Kho nghiệp vụ campus-ops (SQLite)", "",
        f"Tệp `campus-ops` có {len(OPS)} bảng, chia theo sáu nhóm: hồ sơ thủ tục (@tbl:dd-service), phòng, lịch và nhắc việc (@tbl:dd-rooms), thông báo (@tbl:dd-notices), tài khoản và nhật ký "
        "(@tbl:dd-accounts), đào tạo (@tbl:dd-training), lớp học và điểm (@tbl:dd-records). Các bảng có tiền tố `trn_`, `rec_`, `acc_` còn có các cột chung: thời điểm tạo `created_at`, "
        "thời điểm sửa `updated_at`, số phiên bản dòng `revision` để phát hiện hai người cùng sửa, nguồn dữ liệu `source`; riêng nhóm `trn_` có thêm `deleted_at` để xóa mềm. "
        "Các cột chung này không lặp lại trong bảng.", ""]
for label, caption, tables in (("dd-service", "Nhóm hồ sơ thủ tục", SERVICE), ("dd-rooms", "Nhóm phòng, lịch và nhắc việc", ROOMS), ("dd-notices", "Nhóm thông báo", NOTICES),
                               ("dd-accounts", "Nhóm tài khoản, dữ liệu cá nhân và nhật ký", ACCOUNTS), ("dd-training", "Nhóm đào tạo", TRAINING), ("dd-records", "Nhóm lớp học, điểm, bài tập và thi", RECORDS)):
    out += dictionary(label, caption, tables)
out += ["## I.2 Các tệp SQLite khác", "", f"Ngoài `campus-ops`, hệ thống có {len(SMALL)} tệp SQLite nhỏ, mỗi tệp giữ một loại dữ liệu (@tbl:dd-small).", "",
        "Bảng: Các tệp SQLite khác {#tbl:dd-small widths=28,32,40}", "", "| Bảng | Mục đích | Cột |", "|---|---|---|"]
for name, (title, tables) in SMALL.items():
    out.append(f"| **{title}** (`{name}`) | | |")
    out += [f"| {t} | {why} | {', '.join('**' + c['name'] + '**' if c['pk'] else c['name'] for c in SCHEMA['sqlite'][name][t])} |" for t, why in tables.items()]
out += ["", "## I.3 Kho tri thức (PostgreSQL)", "",
        f"Kho tri thức gồm {len(KNOWLEDGE)} bảng do các tệp di chuyển lược đồ tạo (@tbl:dd-knowledge) và {len(PIPELINE)} bảng do dịch vụ tự tạo khi khởi động (@tbl:dd-pipeline). Nhóm thứ hai chỉ "
        "bổ sung trạng thái vận hành, không sửa các bảng có sẵn.", ""]
out += dictionary("dd-knowledge", "Các bảng của kho tri thức", KNOWLEDGE) + dictionary("dd-pipeline", "Các bảng trạng thái vận hành", PIPELINE)
out += ["## I.4 Kho học liệu (PostgreSQL, lược đồ learning)", "",
        f"Lược đồ `learning` có {len(LEARNING)} bảng (@tbl:dd-learning). Trừ `tenant_state`, mỗi bảng có ba cột chung: `tenant_id`, `record_key` và `payload` (JSON giữ toàn bộ nội dung); hai cột đầu là "
        "khóa chính. Cột thứ ba của bảng dưới đây chỉ ghi các cột được tách riêng để ràng buộc và tìm kiếm.", ""]
out += dictionary("dd-learning", "Các bảng của kho học liệu", LEARNING)
out += ["## I.5 Các bảng của thiết kế ban đầu", "",
        f"Lược đồ PostgreSQL còn {len(LEGACY)} bảng của bản thiết kế đầu tiên, khi hồ sơ, phòng và hội thoại dự kiến nằm ở PostgreSQL: " + ", ".join(f"`{t}`" for t in LEGACY) +
        ". Phần nghiệp vụ này đã chuyển sang SQLite (mục 4.8.1), nên dịch vụ đang chạy không ghi vào các bảng trên. Chúng được giữ lại để lịch sử di chuyển lược đồ liền mạch.", "",
        "## I.6 Chi tiết các bảng trung tâm", "",
        "Phần này mô tả từng cột của bảy bảng được nhiều chức năng dùng nhất: hồ sơ thủ tục (@tbl:col-tickets), lớp học phần (@tbl:col-sections), buổi học (@tbl:col-meetings), đăng ký học phần "
        "(@tbl:col-enrolments), bảng điểm (@tbl:col-sheets), kết quả học phần (@tbl:col-results) và người dùng (@tbl:col-people). PK là khóa chính, FK là khóa ngoại; \"Bắt buộc\" là cột không "
        "nhận giá trị rỗng.", ""]
for table, (label, caption, meaning) in DETAIL.items():
    prefix = next((p for p in COMMON if table.startswith(p)), "")
    cols = [c for c in OPS[table] if c["name"] not in COMMON.get(prefix, [])]
    same(table, [c["name"] for c in cols], meaning)
    out += [f"Bảng: {caption} (`{table}`) {{#{label} widths=25,13,24,38}}", "", "| Cột | Kiểu | Ràng buộc | Ý nghĩa |", "|---|---|---|---|"]
    for c in cols:
        limits = ["PK"] if c["pk"] else ["Bắt buộc"] if c["notnull"] else []
        if c["name"] in UNIQUE[table]:
            limits.append(UNIQUE[table][c["name"]])
        out.append(f"| {c['name']} | {TYPES[c['type']]} | {'; '.join(limits) or '–'} | {meaning[c['name']]} |")
    out.append("")

# ---------------------------------------------------------------------------------------------------- test scenarios
SCENARIOS = {
    "Trợ lý học vụ": "TROLY 1 2 4 5 6 9 11 12 21 33 37 38 39 201 351",
    "Quy tắc chính sách": "QUYCHE 1 6",
    "Học liệu": "HOCLIEU 1 2 10 14 15 19 22 24 25 29 31 32 37 42 47 50 54",
    "Hồ sơ thủ tục": "HOSO 1 2 3 11 16 17 20 21 23 27 29 31 37 38 40",
    "Thủ tục từng bước": "THUTUC 1 2 3 15",
    "Phòng và lịch": "PHONG 1 2 4 10 11 12 13 17 18;LICH 1 4 15",
    "Thông báo và nhắc việc": "THONGBAO 1 2 4 7 8 9 13 14 18 23 32;NHACVIEC 3 4",
    "Dữ liệu cá nhân": "RIENGTU 1 2 4 7 15",
    "Kế hoạch và thời khóa biểu": "DAOTAO 1 2 3 4 9 12 14 15 22 24 25 27 31 32",
    "Đăng ký học phần": "DANGKY 1 2 3 4 5 9 10 12 16 23",
    "Điểm danh, đơn xin nghỉ": "LOPHOCPHAN 1 2 3 4 7 8 15 101 201 203",
    "Điểm": "DIEM 1 2 3 4 5 7 8 9 11 12 15 101 102",
    "Cố vấn và số liệu tuần": "COVAN 1 2 3 4 8;TONGQUAN 1 2",
    "Bài tập": "BAITAP 1 2 3 4 5 9 11",
    "Danh sách dự thi": "DUTHI 1 2 3 4 5 6 7 9 101",
    "Đăng nhập và tài khoản": "AUTH 1 2 3 4 5 8;TAIKHOAN 4 5 7 8",
    "Quản trị": "QUANTRI 1 2 4 5 8 9 11 16 19 22 23",
}


chosen = []
for group, picks in SCENARIOS.items():
    ids = [f"{part.split()[0]}-NV-{int(n):03d}" for part in picks.split(";") for n in part.split()[1:]]
    missing = [i for i in ids if i not in flows.CASES]
    if missing:
        sys.exit(f"scenarios not in the catalogue: {missing}")
    chosen.append((group, ids))
flow_run = json.loads(pathlib.Path("notes/flows-20261229.json").read_text(encoding="utf8"))
if len(flows.CASES) != flow_run["total"] or flow_run["failed"]:
    sys.exit("the catalogue of flows and the recorded run differ")
picked = sum(len(ids) for _, ids in chosen)
out += ["# PHỤ LỤC J. KỊCH BẢN KIỂM THỬ CHÍNH", "",
        f"@tbl:scenarios trích {picked} kịch bản tiêu biểu trong {len(flows.CASES):,} ca của 22 nhóm luồng nghiệp vụ (mục 6.2.5).".replace(",", ".", 1) +
        " Mã, nội dung và kết quả mong đợi lấy từ danh mục khai báo trong `scripts/uat/`, trước khi chạy; số ba chữ số là mã trạng thái HTTP, chữ in hoa là mã lỗi của ứng dụng. "
        f"Lần chạy ngày 29/12/2026 cho kết quả đạt ở cả {picked} kịch bản này.", "",
        "Bảng: Các kịch bản kiểm thử tiêu biểu {#tbl:scenarios widths=23,40,37}", "", "| Mã | Kịch bản | Kết quả mong đợi |", "|---|---|---|"]
for group, ids in chosen:
    out.append(f"| **{group}** | | |")
    out += [f"| {i} | {said(flows.CASES[i]['title'])} | {said(flows.CASES[i]['expected'])} |" for i in ids]
out.append("")

pathlib.Path("src/91-appendix-generated.md").write_text("\n".join(out).rstrip() + "\n", encoding="utf8", newline="\n")

# ---------------------------------------------------------------------------------------------------- operations per group
API = {
    "Trợ lý và hội thoại": ("conversations assistant answer-receipts input handovers capabilities", "Gửi câu hỏi, đọc hội thoại, mở nguồn, đánh giá, đính kèm ảnh và giọng nói"),
    "Báo thiếu và chất lượng trả lời": ("answer-gap-reports knowledge/gap-reports knowledge/answer-quality", "Báo thiếu, tra và rút báo cáo, ghi quyết định"),
    "Kho tri thức": ("knowledge/platform knowledge/sources knowledge/document-versions knowledge/freshness knowledge/source-review-status", "Tiếp nhận, xử lý, duyệt, phát hành, gỡ tài liệu; thu thập từ web; rà soát nguồn"),
    "Quy tắc chính sách": ("policy-rules policy-impact policy-simulator policy-conflicts", "Soạn, duyệt, phát hành quy tắc; kiểm tra điều kiện; xem ảnh hưởng khi quy chế đổi"),
    "Hồ sơ thủ tục, phía sinh viên": ("tickets procedures student-preparations document-requests", "Gửi, theo dõi, bổ sung, mở lại hồ sơ; làm thủ tục từng bước; bản nháp"),
    "Hồ sơ thủ tục, phía cán bộ": ("staff/tickets staff/reply-templates staff/handovers", "Hàng đợi, nhận xử lý, trả lời, chuyển đơn vị, mẫu trả lời, tóm tắt AI"),
    "Học liệu và trợ giảng": ("learning/", "Lớp, buổi học, học liệu, tải lên, đọc, ghi chú, hỏi đáp, luyện tập, trợ giảng"),
    "Đào tạo": ("training/", "Năm học, học kỳ, lớp học phần, buổi học, lịch thi, chương trình, dạy bù"),
    "Đăng ký học phần": ("registration", "Xem đợt, đăng ký, đổi lớp, chờ chỗ, hủy, nguyện vọng, rút bớt"),
    "Lớp học, điểm danh": ("classes", "Danh sách lớp, điểm danh, đơn nghỉ, xuất tệp"),
    "Điểm, tiến độ, cố vấn": ("grades programme advising student-records overview", "Bảng điểm, công bố, sửa điểm, tiến độ chương trình, lớp cố vấn, số liệu tuần"),
    "Bài tập, danh sách dự thi": ("assignments exam-lists", "Giao, nộp, chấm bài; phòng thi, số báo danh, giám thị, hoãn thi"),
    "Phòng và lịch": ("rooms students", "Đặt phòng, duyệt yêu cầu; lịch cá nhân, xuất iCalendar"),
    "Thông báo và nhắc việc": ("announcements announcements:audience-preview announcements:publish-confirm announcements:revision-confirm announcements:withdraw-confirm notifications nudges", "Soạn, duyệt, gửi, sửa, thu hồi; hộp thư; nhắc việc; thông báo đẩy"),
    "Đăng nhập và tài khoản cá nhân": ("auth logout users account privacy features", "Đăng nhập, phiên, mật khẩu, xác thực hai bước, liên hệ, dữ liệu cá nhân, tính năng đang bật"),
    "Quản trị": ("admin/", "Tài khoản, tính năng, nhật ký, tổng quan vận hành, xóa mềm và khôi phục"),
    "Hệ thống": ("/health/live /health/ready /mcp operations", "Kiểm tra sức khỏe, cổng công cụ chỉ đọc, tra trạng thái một thao tác"),
}
counted = collections.Counter()
methods = {"get", "post", "put", "patch", "delete"}
reads = collections.Counter()
paths = collections.defaultdict(set)
for path, item in CONTRACT["paths"].items():
    parts = path.split("/")
    first = parts[2] if path.startswith("/v1/") else path
    deep = f"{first}/{parts[3].split(':')[0].split('.')[0]}" if first in {"knowledge", "staff", "learning", "training", "admin"} and len(parts) > 3 else first
    groups = [g for g, (keys, _) in API.items() if any(deep == k or (k.endswith("/") and k != "/" and deep.startswith(k)) for k in keys.split())]
    if len(groups) != 1:
        sys.exit(f"{path}: groups {groups}")
    for method in item:
        if method in methods:
            counted[groups[0]] += 1
            reads[groups[0]] += method == "get"
    paths[groups[0]].add(path)
rows = [f"| {g} | {len(paths[g])} | {reads[g]} | {counted[g] - reads[g]} | {counted[g]} | {what} |" for g, (_, what) in API.items()]
rows.append(f"| **Tổng** | {len(CONTRACT['paths'])} | {sum(reads.values())} | {sum(counted.values()) - sum(reads.values())} | {sum(counted.values())} | |")
main = pathlib.Path("src/90-appendix.md")
text = main.read_text(encoding="utf8")
head = "| Nhóm | Đường dẫn | Đọc | Ghi | Tổng | Nội dung |\n|---|:-:|:-:|:-:|:-:|---|\n"
if head not in text:
    sys.exit("90-appendix.md: the table of API groups is missing")
start = text.index(head) + len(head)
end = text.index("\n\n", start)
main.write_text(text[:start] + "\n".join(rows) + text[end:], encoding="utf8", newline="\n")
print("rules", dict(levels), "permissions", len(matrix.MATRIX), "notes", len(notes), "sqlite", sqlite_total, "postgresql", len(PG), "operations", sum(counted.values()))
