import { describe, expect, it } from "vitest";
import { jobStageLabel, jobStateLabel, knowledgeErrorLabel, knowledgeErrorText, knowledgeStateLabel } from "./knowledge-errors";

describe("knowledgeErrorLabel", () => {
  it("puts words before the code, by family, for codes seen on the admin pages", () => {
    expect(knowledgeErrorLabel("PROCESSOR_DEPENDENCY_FAILURE")).toBe("Một thành phần xử lý chưa sẵn sàng; hãy thử lại sau (mã PROCESSOR_DEPENDENCY_FAILURE)");
    expect(knowledgeErrorLabel("RELEASE_PREPARE_FAILED")).toBe("Chưa phát hành được bản chỉ mục mới (mã RELEASE_PREPARE_FAILED)");
    expect(knowledgeErrorLabel("SOURCE_HASH_MISMATCH")).toContain("toàn vẹn");
    expect(knowledgeErrorLabel("FORMAT_INVALID")).toBe("Định dạng tệp không đọc được (mã FORMAT_INVALID)");
    expect(knowledgeErrorLabel("SOMETHING_ELSE")).toBe("Xử lý gặp lỗi (mã SOMETHING_ELSE)");
    expect(knowledgeErrorLabel(null)).toBe("");
  });
  it("does not show a bare code the server repeated as its explanation", () => {
    expect(knowledgeErrorText("PROCESSOR_DEPENDENCY_FAILURE", "PROCESSOR_DEPENDENCY_FAILURE")).toBe(knowledgeErrorLabel("PROCESSOR_DEPENDENCY_FAILURE"));
    expect(knowledgeErrorText("Tệp có mật khẩu.", "FORMAT_INVALID")).toBe("Tệp có mật khẩu.");
    expect(knowledgeErrorText(null, "FORMAT_INVALID")).toBe(knowledgeErrorLabel("FORMAT_INVALID"));
  });
  it("names job states", () => {
    expect(jobStateLabel("RUNNING")).toBe("Đang chạy");
    expect(jobStateLabel("odd")).toBe("odd");
  });
  it("names review, publication, decision and processing states and steps in words, and leaves an unknown code as it is", () => {
    expect(knowledgeStateLabel("NEEDS_REVIEW")).toBe("Cần duyệt");
    expect(knowledgeStateLabel("DRAFT")).toBe("Bản nháp");
    expect(knowledgeStateLabel("PUBLISHED")).toBe("Đã phát hành");
    expect(knowledgeStateLabel("PROPOSED")).toBe("Đề xuất");
    expect(knowledgeStateLabel("WAITING_EFFECTIVE")).toBe("Chờ ngày hiệu lực");
    expect(knowledgeStateLabel("NEW_STATE")).toBe("NEW_STATE");
    expect(knowledgeStateLabel(undefined)).toBe("");
    expect(jobStageLabel("CHUNK_EMBED")).toBe("Chuẩn bị nội dung để tìm kiếm");
    expect(jobStageLabel("REVIEW")).toBe("REVIEW");
  });
});
