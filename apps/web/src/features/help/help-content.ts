import type { FeatureKey } from "@/lib/feature-registry.generated";
import type { Language } from "@/lib/i18n";
import { CircleAlert, KeyRound, LockKeyhole, MessageSquareWarning, SearchCheck, type LucideIcon } from "lucide-react";

/** What the help page says. Kept with the page and not in the shared texts, so no other page downloads it. */
export interface Step { title: string; text: string; href?: string; icon?: LucideIcon }
type Text = Record<Language, string>;
/** `feature`: the switch behind the page; the entry is left out while it is off. `icon`: for an entry that opens no page. */
type Entry = { title: Text; text: Text; href?: string; icon?: LucideIcon; feature?: FeatureKey };

const both = (vi: string, en: string): Text => ({ vi, en });

const SCHEDULE: Entry = { href: "/schedule", title: both("Xem lịch", "See your timetable"),
  text: both("Lịch học, lịch dạy và lịch thi theo tuần. Có thể thêm việc riêng và tải lịch về điện thoại.",
    "Classes and exams week by week. You can add your own events and download the calendar to a phone.") };
const ROOMS: Entry = { href: "/rooms", title: both("Đặt phòng", "Book a room"),
  text: both("Chọn phòng, ngày và giờ, xem lại rồi xác nhận. Phòng cần duyệt sẽ ghi rõ là đang chờ. Hủy lượt đặt ở cùng trang này.",
    "Pick a room, a day and a time, check, then confirm. A room that needs approval says it is waiting. Cancel a booking on the same page.") };
const ANNOUNCE: Entry = { href: "/announcements/manage", title: both("Gửi thông báo", "Send an announcement"),
  text: both("Soạn, chọn người nhận, xem trước rồi gửi hoặc hẹn giờ. Thông báo gửi rộng cần một người khác duyệt.",
    "Write it, choose who receives it, preview, then send or schedule it. A wide announcement needs a second person to approve.") };

const PROFILE: Entry = { href: "/account", feature: "account.profile", title: both("Thông tin cá nhân và mật khẩu", "Your details and password"),
  text: both("Xem mã của bạn, sửa email và số điện thoại, đổi mật khẩu và đăng xuất thiết bị lạ. Mở từ tên của bạn ở cuối menu.",
    "See your code, edit your e-mail and phone, change your password and sign out unknown devices. Open it from your name at the bottom of the menu.") };

/** What each kind of account does most, in the order it is needed. */
export const BY_ROLE: Record<string, Entry[]> = {
  student: [
    { href: "/services", title: both("Làm giấy tờ", "Request a document"),
      text: both("Chọn loại yêu cầu, điền, xem lại rồi xác nhận gửi. Bản nháp được giữ lại nếu bạn dừng giữa chừng.",
        "Pick the kind of request, fill it in, check it, then confirm. A draft is kept if you stop halfway.") },
    { href: "/tickets", title: both("Theo dõi hồ sơ", "Follow a case"),
      text: both("Xem trạng thái, đọc trả lời của cán bộ và bổ sung khi được yêu cầu. Hồ sơ đã đóng có thể mở lại trong 14 ngày.",
        "See the status, read the staff's answers and add what they ask for. A closed case can be reopened within 14 days.") },
    SCHEDULE,
    { href: "/classes", feature: "classes.workspace", title: both("Xem lớp, điểm danh và điểm", "See your classes, attendance and marks"),
      text: both("Mở một lớp để xem bạn cùng lớp, các buổi đã vắng, gửi đơn xin nghỉ và xem điểm khi có. Kết quả học tập gộp điểm của mọi học kỳ.",
        "Open a class to see your classmates, the sessions you missed, ask to be excused and read your marks. My results gathers every term.") },
    { href: "/programme", feature: "grades.programme", title: both("Biết còn phải học gì", "See what is left to study"),
      text: both("Trang này so các học phần đã đạt với chương trình của khóa, cho biết ai là cố vấn, và số liệu của bạn so với điều kiện cảnh báo học tập trong quy chế. Trang không ra quyết định.",
        "This page compares what you passed with the programme of your cohort, names your advisor and shows your figures against the conditions for an academic warning. It decides nothing.") },
    { href: "/exams", feature: "exams.lists", title: both("Xem số báo danh, xin hoãn thi", "Find your exam number, ask to postpone"),
      text: both("Số báo danh và phòng hiện khi Phòng Đào tạo công bố danh sách. Có lý do chính đáng thì gửi đơn hoãn thi ở đây; chưa được duyệt thì vẫn phải dự thi.",
        "Your number and room appear once the Training Office publishes the list. With a good reason you can ask to sit the exam later; until it is approved you must still sit it.") },
    { href: "/registration", title: both("Đăng ký học phần", "Register for courses"),
      text: both("Trang này chỉ hiện khi đợt đăng ký đang mở. Hệ thống báo trùng lịch, thiếu điều kiện và lớp đã đầy trước khi ghi.",
        "This page appears while registration is open. Clashes, missing requirements and full classes are reported before anything is saved.") },
    ROOMS,
    { href: "/learning", title: both("Học với bài giảng", "Study with the lectures"),
      text: both("Đọc bài giảng của lớp, đánh dấu, ghi chú, hỏi ngay trên trang và làm bài luyện tập.",
        "Read your class's lectures, bookmark, take notes, ask about a page and practise.") },
    PROFILE,
  ],
  lecturer: [
    { href: "/classes", feature: "classes.workspace", title: both("Điểm danh và nhập điểm", "Take attendance and enter marks"),
      text: both("Mở lớp rồi chọn buổi học: mọi người được đánh dấu có mặt sẵn, bạn chỉ chạm vào người vắng. Bảng điểm lưu nháp được; gửi duyệt xong thì trưởng bộ môn duyệt và Phòng Đào tạo công bố.",
        "Open a class and choose a session: everyone starts as present, so you only tap those who are away. Marks can be saved as a draft; once handed in, the head of department approves and the Training Office publishes.") },
    { href: "/classes", feature: "classes.assignments", title: both("Giao và chấm bài tập", "Set and mark coursework"),
      text: both("Trong một lớp, mở thẻ Bài tập để giao bài, chấm lần nộp sau cùng rồi trả bài. Sinh viên chỉ thấy điểm khi bạn trả bài; điểm vào bảng điểm khi bạn bấm đưa vào.",
        "Inside a class, open Assignments to set work, mark the last attempt and give it back. Students see a mark only once it is returned; it reaches the mark sheet when you send it there.") },
    { href: "/teaching", feature: "training.teaching_changes", title: both("Xin nghỉ dạy, dạy bù", "Call off and make up a session"),
      text: both("Chọn buổi sắp tới, ghi lý do và đề xuất buổi bù. Phòng Đào tạo duyệt thì lịch của cả lớp đổi theo.", "Choose a coming session, say why and propose another day. Once the Training Office approves, the timetable of the whole class follows.") },
    SCHEDULE,
    { href: "/learning", title: both("Đưa bài giảng lên", "Publish a lecture"),
      text: both("Chọn lớp và buổi học, tải tệp PDF hoặc PPTX. Tệp được quét mã độc rồi mới hiện cho sinh viên.",
        "Choose the class and the session, then upload a PDF or PPTX. The file is scanned for malware before students see it.") },
    ROOMS, ANNOUNCE, PROFILE,
  ],
  staff: [
    { href: "/staff", title: both("Xử lý hồ sơ", "Handle cases"),
      text: both("Nhận hồ sơ trong hàng đợi, trả lời hoặc yêu cầu bổ sung. Hạn trả lời ghi trên từng hồ sơ. Bản nháp do trợ lý viết chỉ là gợi ý: đọc và sửa trước khi gửi.",
        "Take a case from the queue, answer it or ask for more. Each case shows its deadline. A draft written by the assistant is only a suggestion: read and edit it before sending.") },
    ANNOUNCE, ROOMS,
  ],
  training: [
    { href: "/training", title: both("Lập kế hoạch và xếp lịch", "Plan the year and the timetable"),
      text: both("Đi theo thứ tự các thẻ: kế hoạch năm, lớp học phần, phân công, thời khóa biểu, đăng ký, chốt kỳ. Kế hoạch gửi duyệt rồi thì muốn sửa phải tạo bản điều chỉnh.",
        "Follow the tabs in order: year plan, class sections, assignment, timetable, registration, closing the term. Once a plan is sent for approval, changes need an amendment.") },
    { href: "/grades/approvals", feature: "grades.book", title: both("Công bố điểm", "Publish marks"),
      text: both("Mở thẻ Chờ xử lý để công bố bảng điểm đã duyệt, đặt hạn nhập điểm và theo dõi lớp nào chưa gửi. Sinh viên thấy điểm ngay sau khi công bố.",
        "Open the waiting tab to publish approved sheets, set the day marks are due and see which classes are late. Students see marks as soon as they are published.") },
    { href: "/student-records", feature: "grades.student_record", title: both("Tra cứu sinh viên", "Look up a student"),
      text: both("Tìm bằng mã sinh viên hoặc họ tên. Mỗi lần mở hồ sơ được ghi vào nhật ký.",
        "Search by student code or name. Each time a record is opened, the log keeps it.") },
    ROOMS,
  ],
  board: [
    { href: "/training/approvals", title: both("Duyệt kế hoạch", "Approve plans"),
      text: both("Xem kế hoạch và phần thay đổi so với bản trước, rồi duyệt hoặc trả lại kèm lý do.",
        "Read the plan and what changed since the last version, then approve it or return it with a reason.") },
    ROOMS,
  ],
  contributor: [
    { href: "/knowledge/documents", title: both("Thêm tài liệu", "Add a document"),
      text: both("Tải văn bản công khai, điền nguồn và ngày hiệu lực. Trợ lý chỉ dùng tài liệu sau khi được duyệt.",
        "Upload a public document with its source and effective date. The assistant uses it only once it is approved.") },
  ],
  admin: [
    { href: "/admin?tab=accounts", title: both("Tài khoản", "Accounts"),
      text: both("Khóa, mở khóa, xem các lần đăng nhập. Khi bật quản lý tài khoản, bạn tạo tài khoản, sửa thông tin và cấp mật khẩu tạm ngay trên trang; mật khẩu tạm chỉ hiện một lần.",
        "Lock, unlock and read the sign-ins. With account management switched on you create accounts, edit them and issue temporary passwords here; a temporary password is shown once.") },
    { href: "/admin/features", title: both("Bật hoặc tắt tính năng", "Switch features on or off"),
      text: both("Tắt một tính năng là ẩn nó với mọi người và dừng việc nền của nó. Dữ liệu được giữ nguyên.",
        "Switching a feature off hides it from everyone and stops its background work. Its data stays.") },
    { href: "/knowledge/sources", title: both("Nguồn của trợ lý", "What the assistant reads"),
      text: both("Duyệt tài liệu mới, xem tài liệu sắp hết hiệu lực và các câu trợ lý chưa trả lời được.",
        "Approve new documents, see those about to expire and the questions the assistant could not answer.") },
    ANNOUNCE,
  ],
};

export const ASSISTANT: Entry[] = [
  { href: "/chat", title: both("Hỏi thế nào cho đúng", "How to ask"),
    text: both("Hỏi một việc mỗi câu và nói rõ khóa, hệ đào tạo hoặc học kỳ nếu có. Ví dụ: “Khóa 69 cần bao nhiêu tín chỉ để tốt nghiệp ngành Kỹ thuật xây dựng?”",
      "Ask one thing at a time and name your intake, programme or term. For example: “How many credits does intake 69 need to graduate in Civil Engineering?”") },
  { icon: SearchCheck, title: both("Kiểm tra câu trả lời", "Check an answer"),
    text: both("Bấm vào số nguồn để đọc đúng đoạn văn bản. Trợ lý có thể sai: việc quan trọng thì đọc văn bản gốc hoặc hỏi phòng ban.",
      "Press a source number to read the exact passage. The assistant can be wrong: for anything important, read the original or ask the office.") },
  { icon: MessageSquareWarning, title: both("Khi trợ lý không trả lời được hoặc trả lời sai", "When it cannot answer or gets it wrong"),
    text: both("Bấm “Báo thiếu thông tin” hoặc đánh giá ngay dưới câu trả lời. Cán bộ đọc các báo cáo này để bổ sung tài liệu.",
      "Press “Report missing information” or rate the answer right below it. Staff read these reports to add documents.") },
];

export const ACCOUNT: Entry[] = [
  { icon: KeyRound, title: both("Quên mật khẩu", "Forgotten password"),
    text: both("Liên hệ người đã cấp tài khoản cho bạn để nhận mật khẩu tạm; lần đăng nhập sau bạn đặt mật khẩu mới của mình. Campus 24/7 không gửi mật khẩu qua thư điện tử và không bao giờ hỏi mật khẩu của trường.",
      "Contact the person who gave you the account for a temporary password; you choose your own at the next sign-in. Campus 24/7 never e-mails passwords and never asks for your university password.") },
  { icon: LockKeyhole, title: both("Tài khoản bị khóa hoặc thử sai nhiều lần", "Locked account or too many attempts"),
    text: both("Thử sai nhiều lần thì đợi vài phút rồi thử lại. Nếu màn hình báo tài khoản đã bị khóa, chỉ quản trị hệ thống mở lại được.",
      "After too many wrong attempts, wait a few minutes and try again. If the page says the account is locked, only the system administrator can unlock it.") },
  { href: "/privacy", title: both("Dữ liệu của bạn", "Your data"),
    text: both("Xem dữ liệu nào được dùng, câu hỏi của bạn đi đâu, tải bản sao hoặc yêu cầu sửa, xóa.",
      "See which data is used and where your questions go, download a copy, or ask for a correction or deletion.") },
  { icon: CircleAlert, title: both("Khi trang báo lỗi", "When a page shows an error"),
    text: both("Bấm thử lại sau ít phút. Nếu vẫn lỗi, gửi cho quản trị hệ thống mã lỗi hiện trên trang và giờ xảy ra: mã đó giúp tìm đúng dòng nhật ký.",
      "Try again after a few minutes. If it still fails, send the system administrator the error code on the page and the time: the code finds the right log line.") },
];

export const read = (entries: Entry[], language: Language, on: (feature: FeatureKey) => boolean = () => true): Step[] =>
  entries.filter(entry => !entry.feature || on(entry.feature)).map(entry => ({ title: entry.title[language], text: entry.text[language], href: entry.href, icon: entry.icon }));
