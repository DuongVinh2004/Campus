import type { Language } from "@/lib/i18n";

/** What the help page says. Kept with the page and not in the shared texts, so no other page downloads it. */
export interface Step { title: string; text: string; href?: string }
type Text = Record<Language, string>;
type Entry = { title: Text; text: Text; href?: string };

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
    { href: "/registration", title: both("Đăng ký học phần", "Register for courses"),
      text: both("Trang này chỉ hiện khi đợt đăng ký đang mở. Hệ thống báo trùng lịch, thiếu điều kiện và lớp đã đầy trước khi ghi.",
        "This page appears while registration is open. Clashes, missing requirements and full classes are reported before anything is saved.") },
    ROOMS,
    { href: "/learning", title: both("Học với bài giảng", "Study with the lectures"),
      text: both("Đọc bài giảng của lớp, đánh dấu, ghi chú, hỏi ngay trên trang và làm bài luyện tập.",
        "Read your class's lectures, bookmark, take notes, ask about a page and practise.") },
  ],
  lecturer: [
    SCHEDULE,
    { href: "/learning", title: both("Đưa bài giảng lên", "Publish a lecture"),
      text: both("Chọn lớp và buổi học, tải tệp PDF hoặc PPTX. Tệp được quét mã độc rồi mới hiện cho sinh viên.",
        "Choose the class and the session, then upload a PDF or PPTX. The file is scanned for malware before students see it.") },
    ROOMS, ANNOUNCE,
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
      text: both("Khóa, mở khóa và xem các lần đăng nhập. Mật khẩu được đổi bằng công cụ trên máy chủ, không đổi trên trang.",
        "Lock, unlock and read the sign-ins. Passwords are changed with a tool on the server, not on a page.") },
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
  { title: both("Kiểm tra câu trả lời", "Check an answer"),
    text: both("Bấm vào số nguồn để đọc đúng đoạn văn bản. Trợ lý có thể sai: việc quan trọng thì đọc văn bản gốc hoặc hỏi phòng ban.",
      "Press a source number to read the exact passage. The assistant can be wrong: for anything important, read the original or ask the office.") },
  { title: both("Khi trợ lý không trả lời được hoặc trả lời sai", "When it cannot answer or gets it wrong"),
    text: both("Bấm “Báo thiếu thông tin” hoặc đánh giá ngay dưới câu trả lời. Cán bộ đọc các báo cáo này để bổ sung tài liệu.",
      "Press “Report missing information” or rate the answer right below it. Staff read these reports to add documents.") },
];

export const ACCOUNT: Entry[] = [
  { title: both("Quên mật khẩu", "Forgotten password"),
    text: both("Liên hệ người đã cấp tài khoản cho bạn để được đặt mật khẩu mới. Campus 24/7 không gửi mật khẩu qua thư điện tử và không bao giờ hỏi mật khẩu của trường.",
      "Contact the person who gave you the account to have a new password set. Campus 24/7 never e-mails passwords and never asks for your university password.") },
  { title: both("Tài khoản bị khóa hoặc thử sai nhiều lần", "Locked account or too many attempts"),
    text: both("Thử sai nhiều lần thì đợi vài phút rồi thử lại. Nếu màn hình báo tài khoản đã bị khóa, chỉ quản trị hệ thống mở lại được.",
      "After too many wrong attempts, wait a few minutes and try again. If the page says the account is locked, only the system administrator can unlock it.") },
  { href: "/privacy", title: both("Dữ liệu của bạn", "Your data"),
    text: both("Xem dữ liệu nào được dùng, câu hỏi của bạn đi đâu, tải bản sao hoặc yêu cầu sửa, xóa.",
      "See which data is used and where your questions go, download a copy, or ask for a correction or deletion.") },
  { title: both("Khi trang báo lỗi", "When a page shows an error"),
    text: both("Bấm thử lại sau ít phút. Nếu vẫn lỗi, gửi cho quản trị hệ thống mã lỗi hiện trên trang và giờ xảy ra: mã đó giúp tìm đúng dòng nhật ký.",
      "Try again after a few minutes. If it still fails, send the system administrator the error code on the page and the time: the code finds the right log line.") },
];

export const read = (entries: Entry[], language: Language): Step[] =>
  entries.map(entry => ({ title: entry.title[language], text: entry.text[language], href: entry.href }));
