// Feedback for every state-changing request: a short toast on success and on failure.
//
// Screens call the API through several clients (ApiClient, the learning gateway, the knowledge pages' own fetch), so the
// one place every write passes is window.fetch. `installMutationObserver` watches same-origin /v1/ requests whose method
// is not GET and reports what happened; all it adds to the request is whose page it comes from (lib/acting-as), and the response is untouched. `classifyMutation` decides what a
// person is told: requests that only read or preview (search, preview, evaluate, chat streams...) stay silent, the rest
// get a success message, specific for the actions people care about and generic otherwise.

import { asThisActor } from "./acting-as";
import { limitMessage, rateLimited } from "./api/client";
import { say } from "./api/page-language";
import { isTimeout, noConnection, unanswered } from "./api/timeout";

export type MutationOutcome =
  | { kind: "success"; message: string }
  | { kind: "error"; message: string };

type Rule = { test: RegExp; message: string | null; method?: "DELETE" | "POST" };

// First match wins. `null` = silent: the request reads, previews or keeps a session, so nothing was saved yet.
const RULES: Rule[] = [
  // ---- training office and course registration: every write route answers with a preview, and nothing is saved until
  // POST …/previews/{id}:confirm (or /curricula:import). The confirmation names the action it wrote, so its toast is
  // looked up in TRAINING_ACTION_MESSAGES by the observer; the preview calls stay silent. These come before the generic
  // silent rule because "/previews/" contains "preview".
  { test: /\/v1\/(training|registration)\/previews\/[^/]+:confirm$/, message: "Đã lưu thay đổi." },
  { test: /\/v1\/training\/curricula:import$/, message: "Đã nhập chương trình đào tạo." },
  { test: /\/v1\/(training|registration)\//, message: null },
  // ---- classes, attendance, marks, accounts: the same two steps, the toast named by the action
  { test: /\/v1\/(classes|grades|admin\/accounts|advising|assignments|exam-lists|exam-lists\/requests)\/previews\/[^/]+:confirm$/, message: "Đã lưu thay đổi." },
  { test: /\/v1\/(classes|grades|advising|assignments|exam-lists)\/|\/v1\/admin\/accounts\/(previews|import-preview)$/, message: null },
  // Only shows the code to scan: nothing is switched on until the person proves that their phone reads it.
  { test: /\/v1\/account\/second-step:begin$/, message: null },
  { test: /\/v1\/account\/profile$/, message: "Đã lưu thông tin cá nhân." },
  { test: /\/v1\/account\/password$/, message: "Đã đổi mật khẩu. Các phiên đăng nhập khác đã kết thúc." },
  { test: /\/v1\/account\/sessions/, message: "Đã đăng xuất ở thiết bị kia." },
  // ---- schedule (before the silent rule below: that one knows "/events" as the stream of an answer)
  { test: /\/schedule\/events(\/|$)/, message: "Đã cập nhật lịch cá nhân." },
  // ---- reads, previews and helpers sent as POST
  { test: /(preview|:read|\/read$|search|evaluate|\/match$|:resolve|\/resolve$|:compose|:revalidate|:prepare|\/prepare$|draft:prepare|batch:prepare|projection|agent-brief|audience-preview|assistant\/student|study-questions|document-assistant|service-assistant|\/conversations(\/|$)|\/chat\/|\/messages|reader-state|\/seen$|\/events$|local-session|\/session$|demo-login|\/logout$|push\/subscriptions|\/notifications\/[^/]+\/read$|\/notifications\/read-all|\/me\/notifications\/|cases\/notification:open|context:|:ocr$|:transcribe$|:resume$|:stream$|surface:resolve)/i, message: null },
  // Asked for an answer, not to keep anything: "saved" under a question to the assistant or a what-if would be untrue.
  { test: /\/procedures\/runs(:from-text)?$|\/policy-simulator\/|\/explain$|\/drafts\/[^/]+\/validate$|\/answer-gap-reports\/status$|\/assistant\/(context|baseline\/)|\/upload-intents\/[^/]+\/content$|\/crawl-sources\/[^/]+\/run$/, message: null },
  // Saving a draft is said on the form with its receipt; when the draft goes out at once, "Đã gửi hồ sơ." is the news.
  { test: /\/student-preparations\/(save|[^/]+\/discard)$/, message: null },
  // ---- one-stop service desk
  { test: /\/staff\/tickets\/[^/]+\/claim$/, message: "Đã nhận xử lý hồ sơ." },
  { test: /\/staff\/tickets\/[^/]+\/takeover$/, message: "Đã nhận thay hồ sơ." },
  { test: /\/staff\/tickets\/[^/]+\/reply$/, message: "Đã gửi phản hồi cho sinh viên." },
  { test: /\/staff\/tickets\/[^/]+\/note$/, message: "Đã lưu ghi chú nội bộ." },
  { test: /\/staff\/tickets\/[^/]+\/status$/, message: "Đã cập nhật trạng thái hồ sơ." },
  { test: /\/staff\/tickets\/[^/]+\/transfer$/, message: "Đã chuyển hồ sơ sang đơn vị khác." },
  { method: "DELETE", test: /\/staff\/reply-templates/, message: "Đã lưu trữ mẫu trả lời." },
  { test: /\/staff\/reply-templates/, message: "Đã lưu mẫu trả lời." },
  { test: /\/tickets\/[^/]+\/cancel$/, message: "Đã hủy hồ sơ." },
  { test: /\/tickets\/[^/]+\/reopen$/, message: "Đã mở lại hồ sơ." },
  { test: /\/tickets\/[^/]+\/nudge$/, message: "Đã nhắc cán bộ xử lý." },
  { test: /\/tickets\/[^/]+\/rating$/, message: "Đã gửi đánh giá." },
  { test: /\/tickets\/[^/]+\/reply$/, message: "Đã gửi phản hồi." },
  { test: /\/tickets\/[^/]+\/attachments/, message: "Đã tải tệp lên." },
  { test: /\/v1\/tickets$/, message: "Đã gửi hồ sơ." },
  { test: /cases:confirm|cases\/supplement:confirm|batch:confirm/, message: "Đã gửi hồ sơ." },
  { test: /service-requests\/[^/]+\/confirm$/, message: "Đã gửi yêu cầu." },
  // The form says which of the three it was: sent, scheduled, or waiting for the second person; a saved draft too.
  { test: /announcements:publish-confirm|announcements\/drafts$/, message: null },
  { test: /\/drafts$/, message: "Đã lưu bản nháp." },
  { test: /procedures\/runs:submit-confirm/, message: "Đã gửi hồ sơ thủ tục." },
  { test: /procedures\/runs\/[^/]+:cancel/, message: "Đã hủy thủ tục." },
  { test: /procedures\/runs\/[^/]+\/fields$/, message: "Đã lưu thông tin thủ tục." },
  // ---- rooms
  // The dialog itself says "Đã đặt phòng" or "Đã gửi yêu cầu" with the code; from here the two look alike.
  { test: /\/rooms\/book$/, message: null },
  { test: /\/rooms\/bookings\/[^/]+\/cancel$/, message: "Đã hủy lượt đặt phòng." },
  { test: /\/rooms\/requests\/[^/]+\/decision$/, message: "Đã báo kết quả cho người gửi yêu cầu phòng." },

  // ---- today's tasks
  { test: /\/nudges\/[^/]+\/(done|snooze|restore)$/, message: null }, // the list itself says what was put away, with "Hoàn tác"
  // ---- announcements
  { test: /policy-impact\/announcement-draft$/, message: "Đã tạo bản nháp thông báo." },
  { method: "DELETE", test: /announcements\/duty\/[^/]+$/, message: "Đã bỏ lịch trực." },
  { test: /announcements\/duty$/, message: "Đã phân công người trực." },
  { method: "DELETE", test: /announcements\/[^/]+\/draft$/, message: "Đã xóa bản nháp thông báo." },
  { test: /announcements\/[^/]+\/draft$/, message: null },
  { test: /announcements\/[^/]+:unschedule$/, message: "Đã hủy lịch gửi. Thông báo trở lại thành bản nháp." },
  { test: /announcements:withdraw-confirm/, message: "Đã thu hồi thông báo." },
  { test: /announcements:revision-confirm/, message: "Đã lưu bản sửa." },
  { test: /announcements\/[^/]+:approve/, message: "Đã duyệt thông báo." },
  { test: /announcements\/[^/]+:reject/, message: "Đã từ chối thông báo." },
  { test: /announcements\/[^/]+\/ack$/, message: "Đã xác nhận đã đọc." },
  // ---- learning
  // An open exit ticket says each result itself, next to the receipt.
  { test: /\/exit-tickets\/[^/]+/, message: null },
  { test: /\/exit-tickets$/, message: "Đã lưu bản nháp phiếu ra lớp." },
  { test: /\/sessions\/[^/]+\/practice-sets$/, message: "Đã tạo bộ câu hỏi." },
  { test: /\/practice-sets\/[^/]+\/items$/, message: "Đã lưu câu hỏi." },
  { test: /\/practice-sets\/[^/]+\/publication$/, message: "Đã công bố bộ câu hỏi." },
  { test: /\/mastery\/(offerings\/[^/]+\/)?concepts/, message: "Đã lưu khái niệm." },
  { test: /\/practice-sets\/[^/]+\/retirement$/, message: "Đã thu hồi bộ câu hỏi." },
  { test: /\/practice-items\/[^/]+\/removal$/, message: "Đã gỡ câu hỏi khỏi bản nháp." },
  { test: /\/practice-sets\/[^/]+\/draft-questions$|\/study-reports$/, message: null }, // proposed questions are saved one by one; the reply says the report went
  { test: /\/practice-items\/[^/]+\/(attempts|hints)$/, message: null }, // the answer itself is shown under the question
  { test: /\/versions\/[^/]+\/publish$/, message: "Đã công bố học liệu." },
  { test: /\/versions\/[^/]+\/(withdraw|unpublish|revoke)$/, message: "Đã thu hồi học liệu." },
  { test: /\/upload-intents\/[^/]+\/complete$/, message: "Đã tải học liệu lên." },
  { test: /\/upload-intents\/[^/]+\/abort$/, message: "Đã hủy tải lên." },
  { test: /\/replies\/[^/]+\/endorse$/, message: "Đã xác nhận câu trả lời." },
  { test: /\/replies\/[^/]+$/, message: null }, // the discussion says whether it was withdrawn or taken down
  { test: /\/questions\/[^/]+\/replies$/, message: "Đã gửi trả lời." },
  { test: /\/questions$/, message: "Đã gửi câu hỏi." },
  { test: /\/questions\/[^/]+$/, message: "Đã cập nhật câu hỏi." },
  { test: /\/annotations\/[^/]+\/share$/, message: "Đã chia sẻ ghi chú." },
  { test: /\/annotations\/[^/]+$/, message: "Đã cập nhật ghi chú." }, // changed or deleted; the notes panel says which
  { test: /\/annotations/, message: "Đã lưu ghi chú." },
  { test: /\/bookmarks/, message: "Đã cập nhật đánh dấu trang." },
  { test: /reading-instructions/, message: "Đã lưu chỉ dẫn đọc." },
  { test: /\/offerings\/[^/]+\/members/, message: "Đã cập nhật thành viên lớp." },
  { test: /\/offerings\/[^/]+\/archive$/, message: "Đã lưu trữ lớp học phần." },
  { test: /\/offerings\/[^/]+\/restore$/, message: "Đã mở lại lớp học phần." },
  { test: /\/learning\/offerings\/[^/]+$/, message: "Đã lưu cài đặt lớp." },
  { method: "POST", test: /\/offerings\/[^/]+\/sessions$/, message: "Đã thêm buổi học." },
  { test: /\/offerings\/[^/]+\/sessions|\/sessions\/[^/]+$|session-order/, message: "Đã cập nhật buổi học." },
  { test: /material-links/, message: "Đã gắn học liệu vào buổi." },
  { test: /idea-(cards|topics|shares)/, message: "Đã lưu phiếu ý tưởng." },
  { test: /tutor\/offerings\/[^/]+\/settings/, message: "Đã lưu cài đặt trợ giảng." },
  // ---- knowledge and policy
  { test: /\/answer-gap-reports$/, message: "Đã gửi báo thiếu thông tin." },
  { test: /\/answer-gap-reports\/delete$/, message: "Đã xóa báo cáo." },
  { test: /\/(gaps\/[^/]+|gap-reports)\/decision$/, message: "Đã ghi nhận cách xử lý." },
  { test: /\/freshness\/[^/]+\/reviewed$/, message: "Đã ghi nhận nguồn đã được rà soát." },
  { test: /\/platform\/documents$/, message: "Đã nhận tài liệu, hệ thống đang kiểm tra." },
  { test: /\/platform\/documents\/[^/]+\/approve$/, message: "Đã duyệt tài liệu." },
  { test: /\/platform\/documents\/[^/]+\/reject$/, message: "Đã từ chối tài liệu." },
  { test: /\/platform\/documents\/[^/]+\/revoke$/, message: "Đã thu hồi tài liệu." },
  { test: /\/platform\/(documents|jobs)\/[^/]+\/retry$/, message: "Đã chạy lại." },
  { test: /\/platform\/crawl-sources$/, message: "Đã thêm nguồn tự động." },
  { test: /\/platform\/schedules\/[^/]+\/cancel$/, message: "Đã hủy lịch." },
  { test: /\/(versions|corrections|drafts)\/[^/]+\/reviews?$/, message: "Đã ghi kết quả duyệt." },
  { test: /policy-impact\/(analyze|snapshot)$/, message: "Đã phân tích bản đang phát hành." },
  { test: /knowledge\/platform\/(uploads|url-intakes)|knowledge-operations\/sources/, message: "Đã tiếp nhận tài liệu." },
  { test: /\/confirmations$|\/versions\/[^/]+\/confirm$/, message: "Đã xác nhận thao tác." },
  { test: /\/jobs\/[^/]+\/retry$/, message: "Đã chạy lại tác vụ." },
  { test: /policy-rules\/confirm/, message: "Đã ghi thay đổi luật." },
  // ---- admin, privacy, preferences
  { test: /\/admin\/accounts\/[^/]+\/lock$/, message: "Đã cập nhật khóa tài khoản." },
  { test: /\/admin\/features\//, message: "Đã cập nhật tính năng." },
  { test: /\/admin\/records\/.+:delete$/, message: "Đã xóa bản ghi." },
  { test: /\/admin\/records\/.+:restore$/, message: "Đã khôi phục bản ghi." },
  { test: /\/privacy\/requests\/[^/]+:cancel$/, message: "Đã hủy yêu cầu." },
  { test: /\/privacy\/requests$/, message: "Đã gửi yêu cầu." },
  { test: /\/privacy\/desk\//, message: "Đã cập nhật yêu cầu." },
  { test: /\/privacy\//, message: "Đã ghi nhận lựa chọn quyền riêng tư." },
  { test: /preferences|consents|grants|memory\/confirm|tracking\/confirm/, message: "Đã lưu cài đặt." },
];

/** Toast of a confirmed training, registration, class, grade or account write, by the `action` its confirmation returns. */
export const TRAINING_ACTION_MESSAGES: Record<string, string> = {
  "year.create": "Đã tạo kế hoạch năm học.", "year.update": "Đã lưu kế hoạch năm học.", "year.delete": "Đã bỏ kế hoạch năm học.",
  "year.submit": "Đã trình kế hoạch năm học lên Ban Giám hiệu.", "year.amend": "Đã mở lại kế hoạch năm học để điều chỉnh.",
  "year.approve": "Đã duyệt kế hoạch năm học.", "year.return": "Đã trả lại kế hoạch năm học.", "decision.create": "Đã ghi quyết định.",
  "term.create": "Đã thêm học kỳ.", "term.update": "Đã lưu học kỳ.", "term.delete": "Đã bỏ học kỳ khỏi kế hoạch.", "round.create": "Đã thêm đợt.", "round.update": "Đã sửa đợt.", "round.delete": "Đã bỏ đợt khỏi kế hoạch.",
  "round.open": "Đã mở đợt.", "round.close": "Đã đóng đợt.", "department.create": "Đã thêm bộ môn.",
  "course.create": "Đã thêm học phần.", "course.update": "Đã lưu học phần.", "course.delete": "Đã xóa học phần.",
  "curriculum.import": "Đã nhập chương trình đào tạo.", "curriculum.delete": "Đã xóa chương trình đào tạo.", "curriculum.item_update": "Đã lưu quan hệ học phần.",
  "section.create": "Đã mở lớp học phần.", "section.update": "Đã lưu lớp học phần.", "section.cancel": "Đã hủy lớp học phần.",
  "section.enrol_class": "Đã ghi danh lớp hành chính.", "section.assign": "Đã phân công giảng viên.",
  "meeting.create": "Đã xếp buổi học.", "meeting.update": "Đã sửa buổi học.", "meeting.delete": "Đã xóa buổi học.",
  "exam.create": "Đã xếp lịch thi.", "exam.update": "Đã sửa lịch thi.", "exam.delete": "Đã xóa lịch thi.",
  "term.publish": "Đã công bố thời khóa biểu.", "term.finalize": "Đã chốt danh sách lớp.", "meeting.change": "Đã điều chỉnh buổi học.", "wishes.open_section": "Đã mở lớp theo nguyện vọng.",
  "wishes.decline": "Đã báo không mở lớp cho sinh viên.", "withdrawal.retract": "Đã rút lại yêu cầu rút bớt.", "wish.retract": "Đã rút lại nguyện vọng.",
  "withdrawal.decide": "Đã xử lý yêu cầu rút bớt.", "enrol.create": "Đã lưu đăng ký.", "enrol.cancel": "Đã hủy đăng ký.",
  "enrol.swap": "Đã đổi lớp.", "queue.join": "Đã vào danh sách chờ.", "queue.leave": "Đã rời danh sách chờ.",
  "withdrawal.create": "Đã gửi yêu cầu rút bớt.", "wish.create": "Đã gửi nguyện vọng.",
  "advising.assign": "Đã phân công cố vấn học tập.",
  "advising.end": "Đã thôi phân công cố vấn.",
  "advising.contact": "Đã lưu cách liên hệ.",
  "assignment.save": "Đã lưu bài tập.",
  "assignment.cancel": "Đã hủy bài tập.",
  "assignment.submit": "Đã nộp bài.",
  "assignment.mark": "Đã lưu điểm bài tập.",
  "assignment.return": "Đã trả bài.",
  "exam_list.build": "Đã lập danh sách dự thi.",
  "exam_list.move": "Đã chuyển phòng thi.",
  "exam_list.proctors": "Đã phân công giám thị.",
  "exam_list.publish": "Đã công bố danh sách dự thi.",
  "exam_list.presence": "Đã ghi vắng thi.",
  "exam_request.create": "Đã gửi đơn hoãn thi.",
  "exam_request.cancel": "Đã hủy đơn hoãn thi.",
  "exam_request.decide": "Đã trả lời đơn hoãn thi.",
  "grades.appeal_assign": "Đã phân công người chấm phúc khảo.",
  "grades.appeal_change": "Đã gửi đề nghị sửa điểm.",
  "grades.appeal_keep": "Đã gửi đề nghị giữ nguyên điểm.",
  "grades.appeal_confirm": "Đã trả lời đề nghị giữ nguyên điểm.",
  "teaching.request": "Đã gửi đơn xin nghỉ dạy.",
  "teaching.retract": "Đã rút đơn xin nghỉ dạy.",
  "teaching.decide": "Đã trả lời đơn xin nghỉ dạy.",
  "makeup.set": "Đã xếp buổi dạy bù.",
  "makeup.cancel": "Đã hủy buổi dạy bù.",
  "attendance.save": "Đã lưu điểm danh.", "leave.create": "Đã gửi đơn xin nghỉ.", "leave.cancel": "Đã hủy đơn xin nghỉ.", "leave.decide": "Đã trả lời đơn xin nghỉ.",
  "grades.scheme": "Đã lưu cơ cấu điểm.", "grades.save": "Đã lưu điểm.", "grades.share": "Sinh viên đã xem được điểm quá trình.", "grades.recognise": "Đã ghi công nhận tín chỉ.",
  "grades.submit": "Đã gửi duyệt bảng điểm.", "grades.approve": "Đã duyệt bảng điểm.", "grades.return": "Đã trả lại bảng điểm.", "grades.publish": "Đã công bố điểm.", "grades.publish_many": "Đã công bố điểm các lớp đã chọn.",
  "grades.due": "Đã đặt hạn gửi điểm.", "grades.change_propose": "Đã gửi đề nghị sửa điểm.", "grades.change_decide": "Đã trả lời đề nghị sửa điểm.", "grades.change_apply": "Đã áp dụng điểm đã sửa.", "grades.change_withdraw": "Đã rút đề nghị sửa điểm.",
  "account.create": "Đã tạo tài khoản.", "account.import": "Đã tạo các tài khoản.", "account.update": "Đã lưu tài khoản.", "account.reset_second_step": "Đã gỡ xác thực hai bước.", "account.reset_password": "Đã cấp mật khẩu tạm.", "account.clear_contact": "Đã xóa thông tin liên hệ.",
};

const CONFIRMATION = /\/previews\/[^/]+:confirm$|\/training\/curricula:import$/;

/** The toast of a successful write, from the action a training confirmation reports when there is one. */
async function outcomeMessage(method: string, url: string, response: Response): Promise<string> {
  const fallback = successMessage(method, url) as string;
  try {
    const { action, message } = await response.clone().json() ?? {};
    if (action === "assignment.save" && message === "Đã giao bài tập") return "Đã giao bài tập cho lớp."; // the same step saves a draft and gives the work out
    return (typeof action === "string" && TRAINING_ACTION_MESSAGES[action]) || fallback;
  } catch { return fallback; }
}

/** What to tell a person after a write; null = say nothing (a read, a preview, a stream). */
export function successMessage(method: string, url: string): string | null {
  const path = pathOf(url);
  for (const rule of RULES) if ((!rule.method || rule.method === method.toUpperCase()) && rule.test.test(path)) return rule.message;
  return method.toUpperCase() === "DELETE" ? "Đã xóa." : "Đã lưu thay đổi.";
}

export function isSilent(method: string, url: string): boolean {
  return successMessage(method, url) === null;
}

function pathOf(url: string): string {
  try { return new URL(url, "http://local").pathname; } catch { return url.split("?")[0]; }
}

/** The problem detail of an error response, in the words the API already uses for people. */
export async function errorMessage(response: Response): Promise<string> {
  if (response.status === 401) return say("Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.", "Your session has ended. Please sign in again.");
  try {
    const body = await response.clone().json();
    if (response.status === 429) return limitMessage(body?.detail);
    if (typeof body?.detail === "string" && body.detail.trim()) return body.detail;
    if (typeof body?.message === "string" && body.message.trim()) return body.message;
  } catch { /* not JSON */ }
  if (response.status === 429) return rateLimited();
  if (response.status === 403) return say("Bạn không có quyền thực hiện thao tác này.", "Your account may not do this.");
  if (response.status === 404) return say("Không tìm thấy nội dung hoặc tính năng đang tắt.", "Nothing was found, or this feature is switched off.");
  if (response.status === 409) return say("Dữ liệu vừa thay đổi. Hãy tải lại rồi thử lại.", "This has just changed. Reload, then try again.");
  if (response.status >= 500) return say("Máy chủ gặp lỗi. Hãy thử lại sau ít phút.", "The server ran into a problem. Please try again in a few minutes.");
  return say("Chưa thực hiện được. Hãy kiểm tra lại.", "This was not done. Please check and try again.");
}

const WRITE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
let installed: ((outcome: MutationOutcome) => void) | null = null;

type Went = (text: string) => boolean;
const savedListeners = new Set<(went: Went) => void>();
/** What each preview sent, with the numbers it was answered with: the confirmation carries only such a number. */
interface Sent { sent: string; values: Set<string>; json: string }
interface Preview extends Sent { ids: string[]; by: object }
let previewed: Preview[] = [];

/** Told of every write that went through, with a way to ask whether a text was part of it. */
export function onSaved(listener: (went: Went) => void): () => void {
  savedListeners.add(listener);
  return () => { savedListeners.delete(listener); };
}

const flat = (text: string) => text.normalize("NFC").replace(/[|\s]+/g, " ").trim(); // a table is typed with bars between its cells
function strings(value: unknown): string[] {
  if (typeof value === "string") {
    if (/^\s*[[{]/.test(value)) try { return strings(JSON.parse(value)); } catch { /* words that begin with a bracket */ }
    return [value];
  }
  if (value instanceof FormData || value instanceof URLSearchParams) return [...value.values()].flatMap(strings);
  return value && typeof value === "object" && !(value instanceof Blob) ? Object.values(value).flatMap(strings) : [];
}
/** A rule is typed as JSON and goes out as what it says: compared without its line breaks. */
function asJson(text: unknown): string {
  if (typeof text === "string" && /^\s*[[{]/.test(text)) try { return JSON.stringify(JSON.parse(text)); } catch { /* words that begin with a bracket */ }
  return "";
}
const sentBy = (body: unknown): Sent => { const all = strings(body); return { sent: flat(all.join("\n")), values: new Set(all.flatMap(value => value.split("\n")).map(flat)), json: asJson(body) }; };
const LETTER = /[\p{L}\p{N}]/u;
/** Whether a line went out, whole and not as a part of other words; one as short as "1" only when it was a value of its own. */
function holds(one: Sent, line: string): boolean {
  if (line.length < 4) return one.values.has(line) || line.split(" ").every(word => one.values.has(word));
  for (let at = one.sent.indexOf(line); at >= 0; at = one.sent.indexOf(line, at + 1))
    if (!LETTER.test(one.sent[at - 1] ?? "") && !LETTER.test(one.sent[at + line.length] ?? "")) return true;
  return false;
}
/** Silent writes that keep what was typed all the same: a draft, an answer; the other silent ones only look at it. */
const KEEPS_QUIETLY = /\/drafts?$|:publish-confirm$|\/student-preparations\/save$|\/rooms\/book$|\/exit-tickets\/|\/attempts$|\/replies\/[^/]+$|\/snooze$/;

/** The numbers a preview is confirmed by, wherever they stand in its answer. */
function numbers(answer: unknown): string[] {
  if (!answer || typeof answer !== "object") return [];
  return Object.entries(answer).flatMap(([key, value]) => typeof value === "string" ? (/^preview_id$|(^|_)token$/.test(key) ? [value] : []) : numbers(value));
}

function tellSaved(url: string, body: unknown, silent: boolean, response: Response, by: object) {
  if (silent && !KEEPS_QUIETLY.test(pathOf(url))) {
    const seen: Preview = { ...sentBy(body), ids: [], by };
    previewed = [...previewed.slice(-19), seen];
    if (response.headers.get("content-type")?.includes("json"))
      void response.clone().json().then(answer => { seen.ids = numbers(answer); }, () => {});
    return;
  }
  const { went, mine } = carries(url, body);
  previewed = previewed.filter(one => !mine.includes(one));
  savedListeners.forEach(listener => listener(went));
}

/** What this write carries of what stands on the page: its own words, and those of the preview it confirms. */
function carries(url: string, body: unknown): { went: Went; mine: typeof previewed } {
  const own = sentBy(body);
  // Only the preview this confirmation is for: one that was closed again wrote nothing.
  const said = `${url}\n${own.sent}`, mine = previewed.filter(one => one.ids.some(id => said.includes(id)));
  const all = [...mine, own], whole = (json: string) => !!json && all.some(one => one.json.includes(json));
  // A box of several lines may go out as a list, one entry a line.
  return { mine, went: text => whole(asJson(text)) || text.split("\n").map(flat).filter(Boolean).every(line => all.some(one => holds(one, line))) };
}

type OnSending = (went: Went, sending: object, confirms: object[]) => () => void;
const sendingListeners = new Set<OnSending>();
/**
 * Told when something that keeps what was typed is on its way, with the same way to ask, a mark of its own and the marks of the previews it
 * confirms; what the listener gives back is called once the answer is there.
 */
export function onSending(listener: OnSending): () => void {
  sendingListeners.add(listener);
  return () => { sendingListeners.delete(listener); };
}
/** The first of two steps sends what is on the form as well (in the training office every write is one); counting the people reached and trying a search only look something up. */
const FIRST_STEP = /^(?!.*(:audience-preview|\/search-preview)$).*preview|\/v1\/(training|registration)\//;
const keeps = (url: string, silent: boolean) => !silent || KEEPS_QUIETLY.test(pathOf(url)) || FIRST_STEP.test(pathOf(url));

/** For a page that found out by itself that something went through although no answer came. */
export const tellDone = (message: string) => installed?.({ kind: "success", message });

const words = new Set<{ id: string; done: string; outcome?: Promise<MutationOutcome> }>();
/**
 * Keeps the toast for one thing back until its caller knows what the answer means. The function it gives is called with that: `true` tells of
 * the thing as done, `false` tells what the server said.
 */
export function wordOn(id: string): (done: boolean) => void {
  const word: { id: string; done: string; outcome?: Promise<MutationOutcome> } = { id: encodeURIComponent(id), done: "" };
  words.add(word);
  return done => {
    words.delete(word);
    if (done) { if (word.done) installed?.({ kind: "success", message: word.done }); } else void word.outcome?.then(outcome => installed?.(outcome));
  };
}

/** Watches writes to the campus API and reports each outcome. Returns a function that stops watching. */
export function installMutationObserver(report: (outcome: MutationOutcome) => void): () => void {
  if (typeof window === "undefined") return () => {};
  installed = report;
  const original = window.fetch;
  if ((original as { __campusObserved?: boolean }).__campusObserved) return () => { installed = null; };
  const observed: typeof fetch = async (input, init) => {
    const method = (init?.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const write = WRITE.has(method) && sameOriginApi(url);
    if (write) init = { ...init, headers: asThisActor(init?.headers ?? (input instanceof Request ? input.headers : undefined)) };
    if (!write) return original(input, init);
    const silent = isSilent(method, url), mark = {}, sending = keeps(url, silent) && sendingListeners.size ? carries(url, init?.body) : null;
    const letGo = sending ? [...sendingListeners].map(listener => listener(sending.went, mark, sending.mine.map(one => one.by))) : [];
    const answered = () => letGo.forEach(go => go());
    if (silent) {
      try {
        const response = await original(input, init);
        if (response.ok) tellSaved(url, init?.body, true, response, mark);
        return response;
      } finally { answered(); }
    }
    const word = [...words].find(one => pathOf(url).includes(one.id));
    if (word) word.done = successMessage(method, url) ?? "";
    try {
      const response = await original(input, init);
      if (response.ok) tellSaved(url, init?.body, false, response, mark);
      const report = installed;
      if (word) { if (!response.ok) word.outcome = errorMessage(response).then(message => ({ kind: "error", message })); }
      else if (report) {
        if (response.ok && CONFIRMATION.test(pathOf(url))) void outcomeMessage(method, url, response).then(message => report({ kind: "success", message }));
        else if (response.ok) report({ kind: "success", message: successMessage(method, url) as string });
        else void errorMessage(response).then(message => report({ kind: "error", message }));
      }
      return response;
    } catch (error) {
      if ((error as { name?: string })?.name !== "AbortError") {
        const outcome: MutationOutcome = { kind: "error", message: isTimeout(error) ? unanswered(method) : noConnection() };
        if (word) word.outcome = Promise.resolve(outcome); else installed?.(outcome);
      }
      throw error;
    } finally { answered(); }
  };
  (observed as { __campusObserved?: boolean }).__campusObserved = true;
  window.fetch = observed;
  return () => { installed = null; };
}

function sameOriginApi(url: string): boolean {
  try {
    const parsed = new URL(url, window.location.href);
    return parsed.origin === window.location.origin && parsed.pathname.startsWith("/v1/");
  } catch { return false; }
}
