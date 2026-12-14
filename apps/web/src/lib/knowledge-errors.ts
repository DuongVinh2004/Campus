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

export function knowledgeErrorLabel(code: string | null | undefined): string {
  if (!code) return "";
  const words = EXACT[code] ?? FAMILIES.find(([pattern]) => pattern.test(code))?.[1] ?? "Xử lý gặp lỗi";
  return `${words} (mã ${code})`;
}

const JOB_STATES: Record<string, string> = {
  QUEUED: "Đang chờ", RUNNING: "Đang chạy", SUCCEEDED: "Xong", COMPLETED: "Xong", FAILED: "Lỗi", CANCELLED: "Đã hủy",
  PAUSED: "Tạm dừng", NEEDS_REVIEW: "Cần duyệt",
};

export function jobStateLabel(state: string): string {
  return JOB_STATES[state] ?? state;
}
