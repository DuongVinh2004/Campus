// Error codes of the knowledge pipeline in words for the administrator (the 2026-12-15 audit found bare codes such as
// PROCESSOR_DEPENDENCY_FAILURE and RELEASE_PREPARE_FAILED as the only text of an alert). The code stays next to the words
// so an operator can still look it up in the logs. Grouped by what the code says, not listed one by one: new codes of the
// same family read correctly without a change here.

const EXACT: Record<string, string> = {
  FORMAT_INVALID: "Định dạng tệp không đọc được",
  UPLOAD_TOO_LARGE: "Tệp vượt dung lượng cho phép",
  UPLOAD_EXPIRED: "Phiên tải lên đã hết hạn, hãy tải lại tệp",
  SIGNATURE_INVALID: "Chữ ký của yêu cầu không hợp lệ",
  TOKEN_EXPIRED: "Phiên xác nhận đã hết hạn",
};

const FAMILIES: [RegExp, string][] = [
  [/(DEPENDENCY|UNAVAILABLE|TIMEOUT|WORKER)/, "Một thành phần xử lý chưa sẵn sàng; hãy thử lại sau"],
  [/^(SCAN|MALWARE)|INFECTED|QUARANTINE/, "Tệp không qua được bước quét an toàn"],
  [/^RELEASE_/, "Chưa phát hành được bản chỉ mục mới"],
  [/^OCR_/, "Bước nhận dạng chữ (OCR) gặp lỗi"],
  [/^UPLOAD_/, "Tải lên chưa thành công"],
  [/(INTEGRITY|MISMATCH|HASH)/, "Kiểm tra toàn vẹn dữ liệu không đạt"],
  [/^SOURCE_/, "Nguồn tài liệu có vấn đề cần kiểm tra"],
  [/^INDEX_/, "Chỉ mục tìm kiếm có vấn đề cần kiểm tra"],
];

/** The server's own explanation when it wrote one; it sometimes repeats the bare code there, which is not one. */
export function knowledgeErrorText(detail: string | null | undefined, code: string | null | undefined): string {
  return detail && !/^[A-Z0-9_:]+$/.test(detail.trim()) ? detail : knowledgeErrorLabel(code || detail?.trim());
}

/** For a line in a list: the words alone. The code is on the page of the one document, where it can be looked up. */
export function knowledgeErrorWords(code: string | null | undefined): string {
  if (!code) return "";
  return EXACT[code] ?? FAMILIES.find(([pattern]) => pattern.test(code))?.[1] ?? "Xử lý gặp lỗi";
}

export function knowledgeErrorLabel(code: string | null | undefined): string {
  return code ? `${knowledgeErrorWords(code)} (mã ${code})` : "";
}

// One table for every state code the knowledge pages show (the 2026-12-17 audit found bare DRAFT and NEEDS_REVIEW in the
// document list): review, publication, edition decision, automatic publication and processing job. A code not listed here is
// shown as it is rather than with the wrong words.
const STATES: Record<string, string> = {
  DRAFT: "Bản nháp", NEEDS_REVIEW: "Cần duyệt", APPROVED: "Đã duyệt", REJECTED: "Bị từ chối",
  PUBLISHED: "Đã phát hành", SCHEDULED: "Đã hẹn phát hành", RETRACTED: "Đã rút", REVOKED: "Đã thu hồi",
  PROPOSED: "Đề xuất", VERIFIED: "Đã xác minh",
  PROCESSING: "Đang xử lý", AWAITING_REVIEW: "Chờ duyệt", READY_TO_PUBLISH: "Sẵn sàng phát hành",
  WAITING_EFFECTIVE: "Chờ ngày hiệu lực", INDEXING: "Đang cập nhật chỉ mục", ACTIVE: "Đang phục vụ", NEEDS_ATTENTION: "Cần xử lý",
  QUEUED: "Đang chờ", RUNNING: "Đang chạy", SUCCEEDED: "Xong", COMPLETED: "Xong", FAILED: "Lỗi", CANCELLED: "Đã hủy",
  PAUSED: "Tạm dừng",
};

export function knowledgeStateLabel(state: string | null | undefined): string {
  if (!state) return "";
  return STATES[state] ?? state;
}

export const jobStateLabel = knowledgeStateLabel;

// The step a processing job is at. An unknown step stays as its code, which the operator can look up in the logs.
const STAGES: Record<string, string> = {
  FETCH: "Tải nguồn", EXTRACT: "Đọc nội dung tệp", METADATA: "Đọc thông tin văn bản", METADATA_RESOLVED: "Đã xác định thông tin văn bản",
  LINKED_EXISTING: "Trùng tài liệu đã có", DUPLICATE_REVIEW: "Chờ xét trùng lặp", CHUNK_EMBED: "Chuẩn bị nội dung để tìm kiếm",
  EMBED: "Chuẩn bị nội dung để tìm kiếm", INDEXING: "Cập nhật kho tìm kiếm", DONE: "Xong",
};

export function jobStageLabel(stage: string | null | undefined): string {
  if (!stage) return "";
  return STAGES[stage] ?? stage;
}
