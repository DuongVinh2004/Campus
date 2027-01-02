import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { privacyApi, type MyPrivacyRequest } from "@/lib/privacy-api";
import { DataCopy, MyDataRequests } from "./MyDataRequests";

vi.mock("@/lib/privacy-api", async (load) => {
  const actual = await load<typeof import("@/lib/privacy-api")>();
  return { ...actual, privacyApi: { ...actual.privacyApi, mine: vi.fn(), file: vi.fn(), cancel: vi.fn() } };
});

const request = (over: Partial<MyPrivacyRequest> = {}): MyPrivacyRequest => ({
  request_id: "r1", request_type: "CORRECTION", status: "RECEIVED", received_at: "2026-12-23T01:00:00+00:00", updated_at: "2026-12-23T01:00:00+00:00",
  next_action: "Đã chuyển tới quản trị hệ thống.", correction_summary: "Sai họ tên", requester_note: null, answer: null, ...over });
const open = () => render(<ConfirmProvider><MyDataRequests /></ConfirmProvider>);

beforeEach(() => {
  vi.mocked(privacyApi.mine).mockReset().mockResolvedValue({ items: [] });
  vi.mocked(privacyApi.file).mockReset().mockResolvedValue({ request_id: "r1" });
  vi.mocked(privacyApi.cancel).mockReset().mockResolvedValue({ id: "r1", status: "CANCELLED" });
});
afterEach(cleanup);

describe("a person's own data", () => {
  it("offers the copy as a download", () => {
    render(<DataCopy />);
    const link = screen.getByRole("link", { name: "Tải dữ liệu của tôi" });
    expect(link).toHaveAttribute("href", expect.stringMatching(/\/v1\/privacy\/export$/));
  });

  it("sends a correction once: a retry after a lost answer carries the same id", async () => {
    vi.mocked(privacyApi.file).mockRejectedValueOnce(new Error("offline"));
    open();
    fireEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ít nhất 8 ký tự");
    expect(privacyApi.file).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Thông tin nào sai, đúng là gì"), { target: { value: "Họ tên phải là Nguyễn Văn An" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Chưa gửi được yêu cầu");
    fireEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Đã gửi yêu cầu.");
    const [first, second] = vi.mocked(privacyApi.file).mock.calls;
    expect(second).toEqual(first);
    expect(first.slice(1)).toEqual(["CORRECTION", "Họ tên phải là Nguyễn Văn An"]);
  });

  it("asks before sending a deletion and says that nothing is deleted yet", async () => {
    open();
    fireEvent.change(screen.getByLabelText("Bạn muốn"), { target: { value: "DELETION" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi yêu cầu" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Chưa có gì bị xóa ngay");
    expect(privacyApi.file).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole("button", { name: "Gửi yêu cầu" }).at(-1)!);
    await waitFor(() => expect(privacyApi.file).toHaveBeenCalledWith(expect.any(String), "DELETION", ""));
  });

  it("shows the answer, and offers to cancel only what nobody has taken", async () => {
    vi.mocked(privacyApi.mine).mockResolvedValue({ items: [
      request(), request({ request_id: "r2", request_type: "DELETION", status: "REJECTED", correction_summary: null, next_action: null, answer: "Hồ sơ học vụ phải giữ." }),
      request({ request_id: "r3", status: "UNDER_REVIEW" })] });
    open();
    expect(await screen.findByText("Trả lời: Hồ sơ học vụ phải giữ.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Hủy yêu cầu" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Hủy yêu cầu" }));
    await screen.findByRole("dialog");
    fireEvent.click(screen.getAllByRole("button", { name: "Hủy yêu cầu" }).at(-1)!);
    await waitFor(() => expect(privacyApi.cancel).toHaveBeenCalledWith("r1"));
  });
});
