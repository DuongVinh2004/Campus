// The server writes in Vietnamese. What a student reads from it on the records pages (what a confirmation will do, why something is
// refused) is said in English here when the page is in English; a sentence that is not in the list stays as it came.
import { say } from "@/lib/api/page-language";

type Say = string | ((...parts: string[]) => string);

const REQUEST: Record<string, string> = { "được hoãn thi": "approved", "không được hoãn thi": "refused", "đã hủy": "withdrawn" };
const WHAT: Record<string, string> = { "bài tập": "coursework", "tệp": "file", "lịch thi": "exam", "đơn hoãn thi": "request", "lớp học phần": "class" };

const SAID: [RegExp, Say][] = [
  // handing in
  [/^Nộp bài “(.+)”, lần (\d+) trong (\d+) lần(?:, gồm (\d+) tệp)?\.$/, (title, n, all, files) => `Hand in “${title}”, attempt ${n} of ${all}${files ? `, with ${files} file${files === "1" ? "" : "s"}` : ""}.`],
  [/^Giảng viên chấm lần nộp sau cùng\. .*$/, "The lecturer marks the last attempt. Earlier attempts are kept but are not merged into this one."],
  [/^Đã quá hạn nộp: bài bị ghi là nộp muộn(?: và trừ (\d+)% số điểm)?\.$/, pct => `The deadline has passed: this is recorded as late${pct ? ` and loses ${pct}% of the mark` : ""}.`],
  [/^Đây là lần nộp cuối cùng của bạn\.$/, "This is your last attempt."],
  [/^Bài tập đã hủy nên không nhận bài nộp\.$/, "This coursework was called off, so nothing can be handed in."],
  [/^Giảng viên đã trả bài nên không nộp lại được\.$/, "The lecturer has returned your work, so it cannot be handed in again."],
  [/^Đã hết hạn nộp\.$/, "The deadline has passed."],
  [/^Bạn đã nộp đủ (\d+) lần\.$/, n => `You have used all ${n} attempts.`],
  [/^Bài nộp đang trống: .*$/, "There is nothing to hand in yet: type your work or add at least one file."],
  [/^Bài tập này không nhận cách nộp đó\.$/, "This coursework cannot be handed in that way."],
  [/^Có tệp không còn trên hệ thống .*$/, "A file is no longer here (files that are not handed in are kept for 24 hours). Add it again, then hand in."],
  [/^Mỗi lần nộp có tối đa (\d+) tệp\..*$/, n => `Each attempt takes at most ${n} files. Remove one before adding another.`],
  [/^Bài tập này chỉ nhận bài gõ chữ, không nhận tệp\.$/, "This coursework takes typed text only, no files."],
  [/^Tệp rỗng\.$/, "The file is empty."],
  [/^Tệp quá (\d+) MB\.$/, n => `The file is larger than ${n} MB.`],
  [/^Chỉ nhận tệp (.+)\.$/, kinds => `Only these files are accepted: ${kinds.replace(" hoặc ", " or ").replace(" và ", " and ").replace("ảnh ", "")}.`],
  [/^Bạn đã gửi gần (\d+) MB tệp trong 24 giờ qua\..*$/, n => `You have sent close to ${n} MB of files in the last 24 hours. Continue tomorrow.`],
  [/^Tệp không qua được kiểm tra an toàn nên không được nhận\.$/, "The file did not pass the safety check, so it was not accepted."],
  [/^Chưa kiểm tra được tệp vì .*$/, "The file could not be checked because the malware scanner is busy. Try again later."],
  [/^Chưa nhận tệp vì .*$/, "Files cannot be accepted now because the malware scanner is not available. Try again later."],
  [/^Kết quả quét không khớp tệp đã gửi; hãy gửi lại\.$/, "The result of the check does not match the file you sent; send it again."],
  [/^Tệp không còn trên máy chủ\.$/, "The file is no longer on the server."],
  // sitting an exam later
  [/^Gửi đơn xin hoãn thi (giữa|cuối) kỳ (.+), (\d\d:\d\d–\d\d:\d\d) ngày ([\d/]+), tới Phòng Đào tạo\.$/, (kind, course, time, day) => `Ask the Training Office to postpone your ${kind === "cuối" ? "final" : "midterm"} exam ${course}, ${time} on ${day}.`],
  [/^Chỉ khi được duyệt bạn mới thi ở đợt khác .*\((.+)\)\. .*$/, basis => `Only once it is approved do you sit the exam at another time and have it counted as the first sitting (${basis}). Until there is an answer you must still sit it.`],
  [/^Đơn gửi sau giờ thi\..*$/, "This is sent after the exam started. The Training Office may ask you for papers that prove the reason."],
  [/^Hủy đơn hoãn thi này\..*$/, "Withdraw this request. You still sit the exam as planned."],
  [/^Đơn này không còn chờ trả lời \((.+)\)\.$/, state => `This request is no longer waiting for an answer (${REQUEST[state] ?? state}).`],
  [/^Bạn đã có đơn hoãn thi cho kỳ thi này\.$/, "You have already asked to postpone this exam."],
  [/^Đã quá (\d+) ngày sau buổi thi .*$/, n => `More than ${n} days have passed since the exam, so it cannot be asked for here. Contact the Training Office.`],
  [/^Bảng điểm của lớp đã gửi duyệt nên không nhận đơn ở đây\..*$/, "The marks of this class were already handed in, so it cannot be asked for here. Contact the Training Office."],
  // any write
  [/^Dữ liệu đã thay đổi từ lúc xem trước; .*$/, "Something changed since you looked at this; try again."],
  [/^Bản xem trước đã được dùng hoặc đã hết hạn; .*$/, "This confirmation was used already or has expired; try again."],
  [/^Không tìm thấy (.+)\.$/, what => `This ${WHAT[what] ?? "item"} was not found.`],
];

function english(text: string): string {
  for (const [form, answer] of SAID) {
    const found = form.exec(text);
    if (found) return typeof answer === "string" ? answer : answer(...found.slice(1));
  }
  return text;
}

export const serverText = (text: string): string => say(text, english(text));
