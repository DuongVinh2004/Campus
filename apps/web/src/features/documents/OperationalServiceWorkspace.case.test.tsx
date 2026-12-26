import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";

// Core feature 2 end to end inside the case form: the chat's question opens the right form, the student previews and confirms
// once, the case reaches the one-stop queue with its deadline. OPS_ENABLED as on runtime 8015 and the cloud.
const submit = vi.hoisted(() => vi.fn());
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/lib/campus-ops-api", async importOriginal => ({ ...(await importOriginal<object>()), OPS_ENABLED: true, ticketsApi: { submit, mine: async () => ({ items: [] }) } }));
vi.mock("../tickets/SubmittedTickets", () => ({ SubmittedTickets: () => <section data-testid="submitted-tickets" /> }));
import { OperationalServiceWorkspace } from "./OperationalServiceWorkspace";
import { leaveHandover } from "../chat/case-intent";

const old = { kind: "STUDENT_CERTIFICATE", reason: "Nháp cũ", purpose: "", course: "", recipient: "" };
const oldDraft = { id: "old-draft", version: 1, form: old, status: "DRAFT", sent_to_university: false, updated_at: "2026-11-01T00:00:00Z" };
let saved: Record<string, unknown> | null = null;
const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");

function mockApi() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    const path = String(url);
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    let value: unknown = { items: [oldDraft] };
    if (path.endsWith("/users/me")) value = { display_name: "Sinh viên thử", roles: ["STUDENT"] };
    if (path.endsWith("/preview")) {
      saved = { id: "new-draft", version: 1, form: body.form, status: "DRAFT", sent_to_university: false, updated_at: "2026-12-15T12:00:00Z" };
      value = { preview_id: "p1", confirmation_token: "c1", expires_at: "2099-01-01T00:00:00Z", payload: { id: "new-draft", form: body.form } };
    }
    if (path.endsWith("/save")) value = { effect: "draft_saved", document: saved, receipt_id: "r1" };
    return new Response(JSON.stringify(value), { headers: { "content-type": "application/json" } });
  });
}
beforeEach(() => {
  window.localStorage.clear(); window.sessionStorage.clear(); saved = null;
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
  submit.mockResolvedValue({ id: "t9", code: "HS-2026-000999", due_at: "2026-12-18T09:00:00Z", sla_basis: "WORKING_DAYS_DEMO" });
});
afterEach(() => {
  cleanup(); vi.restoreAllMocks(); submit.mockReset(); window.history.replaceState(null, "", "/");
  if (originalScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", originalScroll);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
});
const reason = () => screen.getByRole("textbox", { name: "Nội dung / lý do" }) as HTMLTextAreaElement;

describe("a case opened from the chat", () => {
  it("opens the grade appeal form with the answered question, without the drafts and sent cases around it", async () => {
    mockApi();
    leaveHandover({ question: "Tôi muốn phúc khảo điểm môn Giải tích 1", answered: true });
    window.history.replaceState(null, "", "/tickets?kind=GRADE_APPEAL");
    render(<OperationalServiceWorkspace history />);
    await waitFor(() => expect(reason().value).toContain("Tôi muốn phúc khảo điểm môn Giải tích 1"));
    expect(reason().value).not.toContain("chưa có câu trả lời");
    expect(screen.getByRole("heading", { name: "Phúc khảo kết quả học tập" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Học phần bạn muốn hỏi" })).toBeInTheDocument();
    // The form has the page to itself; the drafts and sent cases come back when it is closed.
    expect(screen.queryByTestId("submitted-tickets")).toBeNull();
    expect(submit).not.toHaveBeenCalled();
  });

  it("sends after one preview and one confirmation, then shows the case code and its deadline", async () => {
    const fetcher = mockApi();
    leaveHandover({ question: "Em cần giấy xác nhận sinh viên để vay vốn", answered: true });
    window.history.pushState(null, "", "/"); window.history.pushState(null, "", "/tickets"); window.history.pushState({ opened: "form" }, "", "/tickets?kind=STUDENT_CERTIFICATE");
    render(<OperationalServiceWorkspace history />);
    await waitFor(() => expect(reason().value).toContain("vay vốn"));
    fireEvent.change(screen.getByRole("textbox", { name: "Mục đích sử dụng" }), { target: { value: "Vay vốn sinh viên" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    const send = await screen.findByTestId("preview-send");
    expect(send).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Tôi đã đọc lại và nội dung trên là đúng"));
    fireEvent.click(send);
    const result = await screen.findByTestId("draft-submit-result");
    expect(result).toHaveTextContent("HS-2026-000999");
    expect(screen.getByTestId("draft-submit-due")).toHaveTextContent("thứ Sáu 18/12");
    expect(screen.getByTestId("draft-submit-due")).toHaveTextContent("chưa được đơn vị duyệt");
    expect(submit).toHaveBeenCalledTimes(1);
    const [payload, key] = submit.mock.calls[0];
    expect(payload).toMatchObject({ service_kind: "STUDENT_CERTIFICATE", fields: { purpose: "Vay vốn sinh viên" } });
    expect(key).toBe("draft-new-draft-v1");
    const order = fetcher.mock.calls.map(([url]) => String(url)).filter(url => /preview|save/.test(url));
    expect(order.map(url => url.split("/").pop())).toEqual(["preview", "save"]);
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Nội dung / lý do" })).toBeNull());
    // The lists are on show again, and one step back from them leaves the page.
    expect(window.location.pathname + window.location.search).toBe("/tickets");
    window.history.back(); await waitFor(() => expect(window.location.pathname).toBe("/"));
  });

  it("keeps a draft without sending when the student chooses to", async () => {
    mockApi();
    window.history.replaceState(null, "", "/tickets?kind=GENERAL_SUPPORT");
    render(<OperationalServiceWorkspace history />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Nội dung / lý do" }), { target: { value: "Em cần hỗ trợ đăng ký học phần" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    fireEvent.click(await screen.findByLabelText("Tôi đã đọc lại và nội dung trên là đúng"));
    fireEvent.click(screen.getByTestId("preview-save"));
    expect(await screen.findByText(/Đã lưu bản nháp\. .*Mã biên nhận: r1\./)).toBeInTheDocument();
    expect(submit).not.toHaveBeenCalled();
  });

  it("keeps the saved draft and says so when sending fails", async () => {
    mockApi();
    submit.mockRejectedValue(new Error("network"));
    window.history.replaceState(null, "", "/tickets?kind=GENERAL_SUPPORT");
    render(<OperationalServiceWorkspace history />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Nội dung / lý do" }), { target: { value: "Em cần hỗ trợ đăng ký học phần" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem lại trước khi gửi" }));
    fireEvent.click(await screen.findByLabelText("Tôi đã đọc lại và nội dung trên là đúng"));
    fireEvent.click(screen.getByTestId("preview-send"));
    expect(await screen.findByTestId("draft-submit-result")).toHaveTextContent("Bản nháp của bạn vẫn được giữ nguyên");
    expect(screen.getByTestId("draft-submit-new-draft")).toBeInTheDocument();
  });
});
