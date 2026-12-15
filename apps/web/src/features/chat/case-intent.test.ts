import { afterEach, describe, expect, it } from "vitest";
import { HANDOVER_KEY, caseIntent, handoverReason, leaveHandover, takeHandover } from "./case-intent";

describe("caseIntent: which case form a question asks for", () => {
  it.each([
    ["Tôi muốn phúc khảo điểm thi môn Giải tích 1 thì làm thế nào?", "GRADE_APPEAL"],
    ["toi muon phuc khao diem mon vat ly", "GRADE_APPEAL"],
    ["Em bị chấm sai điểm cuối kỳ môn Cơ học, xin chấm lại được không?", "GRADE_APPEAL"],
    ["Điểm thi Kết cấu thép của em bị nhầm", "GRADE_APPEAL"],
    ["Em muốn khiếu nại về điểm học phần", "GRADE_APPEAL"],
    ["PHÚC KHẢO BÀI THI", "GRADE_APPEAL"],
    ["Em muốn xin giấy xác nhận sinh viên để vay vốn ngân hàng", "STUDENT_CERTIFICATE"],
    ["Làm sao lấy giấy xác nhận đang học để xin visa?", "STUDENT_CERTIFICATE"],
    ["xin xac nhan sinh vien o dau", "STUDENT_CERTIFICATE"],
    ["Cần chứng nhận là sinh viên để hoãn nghĩa vụ quân sự", "STUDENT_CERTIFICATE"],
  ])("%s → %s", (question, kind) => expect(caseIntent(question)).toBe(kind));

  it.each([
    "Điều kiện để được xét học bổng khuyến khích học tập là gì?",
    "Điểm trung bình bao nhiêu thì được học bổng?",
    "Xác nhận đăng ký học phần ở đâu?",
    "Sinh viên bị cảnh báo học tập mấy lần thì bị buộc thôi học?",
    "Lịch thi học kỳ 1 khi nào có?",
    "",
  ])("a plain information question asks for no case: %s", (question) => expect(caseIntent(question)).toBeNull());
});

describe("handover between the chat and the case form", () => {
  afterEach(() => window.sessionStorage.clear());

  it("is read once and removed, keeping whether the assistant answered", () => {
    leaveHandover({ question: "Em muốn phúc khảo môn Giải tích", answered: true });
    expect(takeHandover()).toEqual({ question: "Em muốn phúc khảo môn Giải tích", answered: true });
    expect(window.sessionStorage.getItem(HANDOVER_KEY)).toBeNull();
    expect(takeHandover()).toBeNull();
  });

  it("reads a plain-text value from an older page as an unanswered question", () => {
    window.sessionStorage.setItem(HANDOVER_KEY, "  Học bổng xét theo điểm nào?  ");
    expect(takeHandover()).toEqual({ question: "Học bổng xét theo điểm nào?", answered: false });
  });

  it("ignores empty or malformed values and caps the length", () => {
    window.sessionStorage.setItem(HANDOVER_KEY, JSON.stringify({ question: "   ", answered: true }));
    expect(takeHandover()).toBeNull();
    leaveHandover({ question: "x".repeat(4000), answered: false });
    expect(takeHandover()!.question).toHaveLength(1500);
  });

  it("never claims the assistant had no answer when it did", () => {
    expect(handoverReason({ question: "Q?", answered: true })).not.toContain("chưa có câu trả lời");
    expect(handoverReason({ question: "Q?", answered: true })).toContain('"Q?"');
    expect(handoverReason({ question: "Q?", answered: false })).toContain("chưa có câu trả lời");
  });
});
