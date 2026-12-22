import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { OperationalServiceWorkspace } from "./OperationalServiceWorkspace";

vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
const form = { kind: "GENERAL_SUPPORT", reason: "Hỏi cách xin nghỉ học", purpose: "", course: "", recipient: "" };
const draft = { id: "fixture-draft", version: 1, form, status: "DRAFT", sent_to_university: false, updated_at: "2026-11-01T00:00:00Z" };
const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
beforeEach(() => Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() }));
afterEach(() => {
  cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, "", "/");
  if (originalScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", originalScroll);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
});
function mockApi(items = [draft]) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    const path = String(url);
    const value = path.endsWith("/users/me") ? { display_name: "Sinh viên thử", roles: ["STUDENT"] }
      : path.endsWith("/preview") ? { preview_id: "fixture-preview", confirmation_token: "fixture-confirmation", expires_at: "2099-01-01T00:00:00Z", payload: { id: draft.id, form } }
      : path.endsWith("/save") ? { effect: "draft_saved", document: draft, receipt_id: "fixture-receipt" }
      : { items };
    expect(init?.credentials).toBe("include");
    return new Response(JSON.stringify(value), { headers: { "content-type": "application/json" } });
  });
}
describe("saved preparation drafts", () => {
  it("distinguishes same-title drafts with a single excerpt of at most 80 characters", async () => {
    mockApi([draft, { ...draft, id: "other", form: { ...form, reason: "", purpose: "  Xin giấy xác nhận\nđể " + "học ".repeat(30) } }]);
    render(<OperationalServiceWorkspace history />);
    const reason = await screen.findByText(form.reason);
    const purpose = screen.getByText(/^Xin giấy xác nhận để/);
    expect(reason.closest("button")).not.toBe(purpose.closest("button"));
    expect(purpose.textContent!.length).toBeLessThanOrEqual(80);
    expect(purpose.textContent).not.toMatch(/\n/);
  });
  it("scrolls and focuses the form on every draft open, including switching from one draft to another", async () => {
    const scroll = vi.mocked(HTMLElement.prototype.scrollIntoView);
    mockApi([draft, { ...draft, id: "other", form: { ...form, reason: "Hỏi thủ tục thứ hai" } }]);
    render(<OperationalServiceWorkspace history />);
    const buttons = await screen.findAllByRole("button", { name: /Hỗ trợ thủ tục học vụ/ });
    fireEvent.click(buttons[0]);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("region", { name: "Biểu mẫu hồ sơ" })));
    expect(scroll).toHaveBeenCalledTimes(1);
    const open = (index: number) => {
      fireEvent.click(screen.getByRole("button", { name: "Hồ sơ của tôi" }));
      fireEvent.click(screen.getAllByRole("button", { name: /Hỗ trợ thủ tục học vụ/ })[index]);
    };
    open(1);
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(2));
    expect(screen.getByLabelText("Nội dung / lý do")).toHaveValue("Hỏi thủ tục thứ hai");
    open(1);
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(3));
  });
  it.each([true, false])("offers to try again, not to sign in, when the server fails (my cases: %s)", async (history) => {
    let down = true;
    const working = mockApi().getMockImplementation()!;
    vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => down
      ? new Response(JSON.stringify({ title: "Internal Server Error", status: 500 }), { status: 500 }) : working(url, init));
    render(<OperationalServiceWorkspace history={history} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Máy chủ gặp lỗi. Hãy thử lại sau ít phút.");
    expect(screen.queryByRole("link", { name: /Đăng nhập/ })).toBeNull();
    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText(form.reason)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
  it("still asks for a sign-in when the session has ended", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status: 401 }));
    render(<OperationalServiceWorkspace history />);
    expect(await screen.findByRole("link", { name: "Đăng nhập" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  });
  it("requires preview and explicit confirmation and reports only draft_saved", async () => {
    const fetcher = mockApi();
    render(<OperationalServiceWorkspace history />);
    fireEvent.click(await screen.findByRole("button", { name: /Hỗ trợ thủ tục học vụ/ }));
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    const save = await screen.findByRole("button", { name: "Lưu bản nháp" });
    expect(save).toBeDisabled();
    expect(fetcher.mock.calls.some(([url]) => String(url).endsWith("/save"))).toBe(false);
    fireEvent.click(screen.getByLabelText("Tôi đã đọc lại và nội dung trên là đúng")); fireEvent.click(save);
    expect(await screen.findByText(/Đã lưu bản nháp\. .*Mã biên nhận/)).toHaveTextContent("Chưa gửi đến trường.");
    const request = fetcher.mock.calls.find(([url]) => String(url).endsWith("/save"))!;
    expect(JSON.parse(String(request[1]?.body))).toMatchObject({ confirmed: true, confirmation_token: "fixture-confirmation", preview_id: "fixture-preview" });
  });
});
