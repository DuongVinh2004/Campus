import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { privacyApi, type PrivacyDeskRow } from "@/lib/privacy-api";
import { innerPages } from "@/lib/inner-pages";
import { PrivacyDeskPanel } from "./PrivacyDeskPanel";

vi.mock("@/lib/privacy-api", async (load) => {
  const actual = await load<typeof import("@/lib/privacy-api")>();
  return { ...actual, privacyApi: { ...actual.privacyApi, desk: vi.fn(), handle: vi.fn() } };
});

const row = (over: Partial<PrivacyDeskRow> = {}): PrivacyDeskRow => ({
  id: "r1", request_type: "CORRECTION", status: "RECEIVED", correction_summary: "Sai họ tên", requester_note: null, answer: null,
  received_at: "2026-12-23T01:00:00+00:00", updated_at: "2026-12-23T01:00:00+00:00", closed_at: null, row_version: 1,
  requester_name: "Nguyễn Văn An", requester_code: "SV001", requester_roles: ["STUDENT"], handler_name: null, mine: false, own_request: false, can_handle: true, ...over });

beforeEach(() => {
  vi.mocked(privacyApi.desk).mockReset().mockResolvedValue({ items: [row()], total: 1 });
  vi.mocked(privacyApi.handle).mockReset().mockResolvedValue({ id: "r1", status: "UNDER_REVIEW" });
});
afterEach(cleanup);

describe("requests about personal data", () => {
  it("shows who asked for what, and an answer is required to close one", async () => {
    render(<PrivacyDeskPanel />);
    expect(await screen.findByText("Sửa dữ liệu · Nguyễn Văn An (SV001)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Đã thực hiện/ }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Gửi trả lời" }));
    expect(dialog.getByRole("alert")).toHaveTextContent("ít nhất 8 ký tự");
    expect(privacyApi.handle).not.toHaveBeenCalled();
    fireEvent.change(dialog.getByLabelText("Đã làm gì"), { target: { value: " Đã sửa họ tên theo thẻ. " } });
    fireEvent.click(dialog.getByRole("button", { name: "Gửi trả lời" }));
    await waitFor(() => expect(privacyApi.handle).toHaveBeenCalledWith(expect.objectContaining({ id: "r1", row_version: 1 }), "COMPLETE", "Đã sửa họ tên theo thẻ."));
    expect(await screen.findByText("Đã trả lời Nguyễn Văn An.")).toBeInTheDocument();
  });

  it("takes one over, and leaves one's own request to somebody else", async () => {
    vi.mocked(privacyApi.desk).mockResolvedValue({ items: [row({ handler_name: "Quản trị Hai", status: "UNDER_REVIEW" }),
      row({ id: "r2", requester_name: "Quản trị Một", own_request: true, can_handle: false })], total: 2 });
    render(<PrivacyDeskPanel />);
    fireEvent.click(await screen.findByRole("button", { name: /^Nhận thay/ }));
    await waitFor(() => expect(privacyApi.handle).toHaveBeenCalledWith(expect.objectContaining({ id: "r1" }), "TAKE"));
    expect(screen.getByText("Đây là yêu cầu của bạn; một quản trị hệ thống khác sẽ xử lý.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Không thực hiện/ })).toHaveLength(1);
  });

  it("is offered to the system administrator only", () => {
    const labels = (roles: string[]) => innerPages("admin", roles).map((page) => page.label);
    expect(labels(["SYSTEM_ADMIN"])).toContain("Dữ liệu cá nhân");
    expect(labels(["KNOWLEDGE_ADMIN"])).not.toContain("Dữ liệu cá nhân");
  });
});
