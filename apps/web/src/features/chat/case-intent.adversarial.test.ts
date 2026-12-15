// Strict audit 2026-12-15: phrasings a word matcher gets wrong easily (negation, "xem lại điểm" = checking one's grades,
// conduct points, internship or graduation papers, regrading words). Labels are the auditor's; a wrong card opens the wrong form.
import { describe, expect, it } from "vitest";
import { caseIntent } from "./case-intent";

describe("caseIntent under adversarial phrasings", () => {
  it.each([
    ["Bài thi cuối kỳ của em bị chấm thiếu câu 3, em phải làm gì?", "GRADE_APPEAL"],
    ["Cho em hỏi thủ tục đề nghị chấm lại bài thi cuối kỳ", "GRADE_APPEAL"],
    ["Điểm quá trình môn Cơ học đất của em bị nhập sai", "GRADE_APPEAL"],
    ["Hạn phúc khảo là bao lâu sau khi có điểm?", "GRADE_APPEAL"],
    ["em muon xin xem lai bai thi mon giai tich", "GRADE_APPEAL"],
    ["Em cần giấy xác nhận để hoãn nghĩa vụ quân sự", "STUDENT_CERTIFICATE"],
    ["Xin cấp giấy chứng nhận sinh viên ở phòng nào?", "STUDENT_CERTIFICATE"],
  ])("%s → %s", (question, kind) => expect(caseIntent(question)).toBe(kind));

  it.each([
    "Làm sao để xem lại điểm các học kỳ trước trên hệ thống?",
    "Em bị thiếu điểm rèn luyện thì có được xét học bổng không?",
    "Em không muốn phúc khảo, chỉ hỏi điểm C tương ứng bao nhiêu điểm số?",
    "Em không cần giấy xác nhận sinh viên, em hỏi về lịch thi thôi",
    "Giấy xác nhận thực tập lấy ở công ty hay ở trường?",
    "Giấy xác nhận tốt nghiệp tạm thời được cấp khi nào?",
    "Sinh viên có thể khiếu nại về kết quả rèn luyện không?",
  ])("asks for no grade appeal or certificate form: %s", (question) => expect(caseIntent(question)).toBeNull());
});
