import type { GapAction } from "../../lib/answer-quality-api";

// Why the assistant refused, in words for a knowledge manager, and what fixes it. Only some refusals are fixed by adding a
// source: a safety block or an out-of-scope question is the assistant working as intended. Unknown codes never show raw.
export type GapReason = { label: string; hint: string; addSource: boolean; defaultAction: GapAction };

const NO_SOURCE: GapReason = {
  label: "Không tìm thấy nguồn phù hợp",
  hint: "Kho chưa có văn bản trả lời được. Thêm văn bản chính thức, rồi ghi nhận đã xử lý kèm bản phát hành.",
  addSource: true, defaultAction: "NEEDS_SOURCE",
};

const REASONS: Record<string, GapReason> = {
  no_source: NO_SOURCE,
  no_evidence: NO_SOURCE,
  no_unit: NO_SOURCE,
  no_statement: NO_SOURCE,
  unverified: {
    label: "Chưa kiểm chứng được nội dung",
    hint: "Có nguồn nhưng câu trả lời không khớp được với nguồn. Xem lại bản trích của văn bản (bảng, OCR) hoặc thay bản rõ hơn.",
    addSource: true, defaultAction: "SOURCE_OUTDATED",
  },
  out_of_scope: {
    label: "Ngoài phạm vi trợ lý",
    hint: "Câu hỏi không thuộc học vụ HUCE. Thường không cần thêm nguồn; ghi nhận ngoài phạm vi nếu đúng như vậy.",
    addSource: false, defaultAction: "OUT_OF_SCOPE",
  },
  unsafe: {
    label: "Bị chặn vì an toàn",
    hint: "Trợ lý chặn theo quy tắc an toàn (ví dụ câu lệnh chèn, yêu cầu lộ dữ liệu). Không thêm nguồn cho nhóm này.",
    addSource: false, defaultAction: "OUT_OF_SCOPE",
  },
};

const OTHER: GapReason = { label: "Lý do khác", hint: "Xem lại câu hỏi mẫu và nguồn liên quan.", addSource: true, defaultAction: "NEEDS_SOURCE" };

export function gapReason(code: string): GapReason {
  return REASONS[code] ?? OTHER;
}

export const ACTION_LABEL: Record<GapAction, string> = {
  NEEDS_SOURCE: "Cần thêm nguồn",
  SOURCE_OUTDATED: "Nguồn đã cũ",
  OUT_OF_SCOPE: "Ngoài phạm vi",
  RESOLVED: "Đã xử lý",
};
