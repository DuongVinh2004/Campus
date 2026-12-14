import { describe, expect, it } from "vitest";
import { jobStateLabel, knowledgeErrorLabel } from "./knowledge-errors";

describe("knowledgeErrorLabel", () => {
  it("puts words before the code, by family, for codes seen on the admin pages", () => {
    expect(knowledgeErrorLabel("PROCESSOR_DEPENDENCY_FAILURE")).toBe("Một thành phần xử lý chưa sẵn sàng; hãy thử lại sau (mã PROCESSOR_DEPENDENCY_FAILURE)");
    expect(knowledgeErrorLabel("RELEASE_PREPARE_FAILED")).toBe("Chưa phát hành được bản chỉ mục mới (mã RELEASE_PREPARE_FAILED)");
    expect(knowledgeErrorLabel("SOURCE_HASH_MISMATCH")).toContain("toàn vẹn");
    expect(knowledgeErrorLabel("FORMAT_INVALID")).toBe("Định dạng tệp không đọc được (mã FORMAT_INVALID)");
    expect(knowledgeErrorLabel("SOMETHING_ELSE")).toBe("Xử lý gặp lỗi (mã SOMETHING_ELSE)");
    expect(knowledgeErrorLabel(null)).toBe("");
  });
  it("names job states", () => {
    expect(jobStateLabel("RUNNING")).toBe("Đang chạy");
    expect(jobStateLabel("odd")).toBe("odd");
  });
});
