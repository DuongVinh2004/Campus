// From a question in the chat to a prefilled case (core feature 2): which case form the question asks for, and what the
// form opens with. Deterministic word matching on the student's own question, accents and case ignored; no model call.
// The student always reviews, edits and confirms before anything is sent.

export type CaseKind = "STUDENT_CERTIFICATE" | "GRADE_APPEAL" | "GENERAL_SUPPORT";

/** The chat leaves this for the case form (sessionStorage); the form reads it once and removes it. */
export const HANDOVER_KEY = "campus:handover-question";

export type Handover = { question: string; answered: boolean };

const fold = (text: string) => text.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();

// Conduct points (rèn luyện) are not grades; "xem lại điểm" alone is checking one's grades, so only a request to review
// the exam counts; internship, graduation and enrolment papers are not the student certificate.
const NOT_GRADE = "(?! ren luyen)";
const GRADE_APPEAL = [/phuc khao/g, /cham lai/g, /cham (sai|thieu|nham)/g, /xin xem lai (bai|diem)/g, /xem lai bai thi/g,
  new RegExp(`khieu nai (ve )?(diem|ket qua)${NOT_GRADE}`, "g"), new RegExp(`(sai|nham|thieu) diem${NOT_GRADE}`, "g"),
  /diem .{0,40}\b(bi )?(sai|nham)\b/g];
const CERTIFICATE = [/giay xac nhan(?! (thuc tap|tot nghiep|hoan thanh|nhap hoc|tam thoi))/g,
  /xac nhan (la )?(sinh vien|dang hoc)/g, /chung nhan (la )?(sinh vien|dang hoc)/g];
// "không muốn / không cần / chưa định ..." in the same clause, just before the words, takes the request back.
const NEGATION = /\b(khong|chua|chang) (muon|can|dinh|co y dinh|phai|xin)\b/;

function asks(patterns: RegExp[], text: string): boolean {
  return patterns.some((pattern) => [...text.matchAll(pattern)].some((match) => {
    const clause = text.slice(Math.max(0, match.index - 30), match.index).split(/[,.;!?]/).pop() ?? "";
    return !NEGATION.test(clause);
  }));
}

/** The case form a question asks for, or null when it reads as a plain information question. */
export function caseIntent(question: string): Exclude<CaseKind, "GENERAL_SUPPORT"> | null {
  const text = fold(question);
  if (asks(GRADE_APPEAL, text)) return "GRADE_APPEAL";
  if (asks(CERTIFICATE, text)) return "STUDENT_CERTIFICATE";
  return null;
}

/** Leave the question for the case form. Storage may be blocked: the form then opens empty, which is still correct. */
export function leaveHandover(handover: Handover): void {
  try {
    window.sessionStorage.setItem(HANDOVER_KEY, JSON.stringify({ question: handover.question.slice(0, 1500), answered: handover.answered }));
  } catch { /* storage blocked */ }
}

/** Read and remove what the chat left. An older plain-text value counts as an unanswered question. */
export function takeHandover(): Handover | null {
  try {
    const raw = window.sessionStorage.getItem(HANDOVER_KEY) || "";
    window.sessionStorage.removeItem(HANDOVER_KEY);
    if (!raw.trim()) return null;
    let value: unknown = raw;
    try { value = JSON.parse(raw); } catch { /* plain text from an older page */ }
    if (value && typeof value === "object" && typeof (value as Handover).question === "string") {
      const question = (value as Handover).question.trim().slice(0, 1500);
      return question ? { question, answered: (value as Handover).answered === true } : null;
    }
    return { question: raw.trim().slice(0, 1500), answered: false };
  } catch { return null; }
}

/** The reason the case form opens with: what was asked, whether the assistant answered, and where the student goes on. */
export function handoverReason({ question, answered }: Handover): string {
  return answered
    ? `Em đã hỏi trợ lý: “${question}”\nEm cần nhà trường hỗ trợ thêm: `
    : `Em đã hỏi trợ lý nhưng chưa có câu trả lời: “${question}”\nEm cần cán bộ hỗ trợ: `;
}
