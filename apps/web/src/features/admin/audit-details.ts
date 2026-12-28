import { ROLE_LABEL } from "@/lib/role-labels";
import { FINDING_LABEL } from "@/lib/training-api";

/** What the server notes beside a write (the `detail` of ops_audit), under names an administrator can read. */
const LABELS: Record<string, string> = {
  rows: "Số dòng đã xuất", score: "Số sao", bytes: "Dung lượng (byte)", attachment: "Mã tệp", ticket: "Mã hồ sơ", requester: "Mã người gửi yêu cầu", type: "Loại",
  room: "Phòng", bookings: "Lượt đặt bị ảnh hưởng", lessons: "Buổi học bị ảnh hưởng", for_other: "Làm thay người khác", self_approval: "Tự duyệt",
  procedure: "Thủ tục", state: "Bước", fields: "Số ô đã điền", cleared: "Số ô đã bỏ", sections: "Số phần", weeks: "Tuần", notifications: "Số thông báo đã gửi",
  recipients: "Số người nhận", added: "Số người nhận thêm", unsent: "Chưa gửi đi", material: "Đổi nội dung chính", declined: "Số nguyện vọng",
  inserted: "Buổi thêm", updated: "Buổi sửa", restored: "Buổi khôi phục", deleted: "Buổi bỏ", unchanged: "Buổi giữ nguyên", skipped_past: "Buổi đã qua, không đổi",
  created: "Thêm mới", existing: "Đã có", linked: "Số buổi đã nối", already_linked: "Đã nối từ trước", unmatched_published: "Không khớp", synthetic: "Dữ liệu mô phỏng",
  lecturer_rows: "Buổi dạy", local_student_rows: "Buổi học", replaced_local_student_rows: "Buổi học đã thay",
  trn_years: "Năm học", trn_terms: "Học kỳ", trn_departments: "Bộ môn", trn_courses: "Học phần", trn_curricula: "Chương trình", trn_curriculum_items: "Học phần trong chương trình",
  students: "Số sinh viên", session: "Buổi học", sessions: "Số buổi hoặc phiên", changed: "Có thay đổi", first: "Lần ghi đầu", late: "Ghi sau hạn", marks: "Số điểm", standings: "Số tình trạng điểm",
  weights: "Trọng số (%)", course: "Học phần", approved: "Đồng ý", recognised: "Công nhận", sole_approver: "Một người vừa duyệt vừa công bố", route: "Người duyệt", origin: "Vì sao sửa", due_on: "Hạn", grades: "Có xem điểm",
  examiner: "Người chấm phúc khảo", before: "Trước đó",
  accounts: "Số tài khoản", role: "Vai trò", role_before: "Vai trò trước", role_after: "Vai trò sau", department_code_before: "Bộ môn trước", department_code_after: "Bộ môn sau",
  heads_department_before: "Trưởng bộ môn trước", heads_department_after: "Trưởng bộ môn sau",
  trn_sections: "Lớp học phần", trn_meetings: "Buổi trong tuần", trn_exams: "Lịch thi", trn_enrolments: "Lượt đăng ký",
};
/** Keys whose value is a number the server made for itself. */
const INTERNAL = new Set(["preview_id", "archived_version", "enrolment", "request", "change"]);
/** Lists of ids or of field codes: how many says more than the codes do. */
const COUNTED = new Set(["fields", "cleared", "sections"]);
const WORDS: Record<string, string> = {
  EXPORT: "Nhận bản sao dữ liệu", CORRECTION: "Sửa dữ liệu", DELETION: "Xóa dữ liệu",
  GENERAL_SUPPORT: "Hỗ trợ thủ tục học vụ", STUDENT_CERTIFICATE: "Giấy xác nhận", GRADE_APPEAL: "Phúc khảo",
  HEAD: "Trưởng bộ môn", OFFICE: "Phòng Đào tạo", ERROR: "Nhập sai", APPEAL: "Kết quả phúc khảo", COMPLETION: "Bổ sung điểm còn thiếu", SUBMITTED: "Chờ duyệt", APPROVED: "Chờ công bố", ...ROLE_LABEL,
};

const words = (value: unknown): unknown => (typeof value === "string" ? WORDS[value] ?? value : value);

export function auditDetail(detail: Record<string, unknown> | null | undefined): Record<string, unknown> {
  return Object.fromEntries(Object.entries(detail ?? {}).flatMap(([key, value]) => {
    if (INTERNAL.has(key)) return [];
    if (key === "warnings") return Array.isArray(value) && value.length ? [["Cảnh báo", value.map((code) => FINDING_LABEL[String(code)] ?? code)]] : [];
    const shown = COUNTED.has(key) && Array.isArray(value) ? value.length
      : value && typeof value === "object" && !Array.isArray(value) ? auditDetail(value as Record<string, unknown>) : words(value);
    return [[LABELS[key] ?? key, shown]];
  }));
}
