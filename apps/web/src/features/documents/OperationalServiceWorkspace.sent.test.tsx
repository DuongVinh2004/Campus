import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import "@testing-library/jest-dom";

const submit = vi.hoisted(() => vi.fn());
const mine = vi.hoisted(() => vi.fn());
vi.mock("@/components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/lib/campus-ops-api", async importOriginal => ({ ...(await importOriginal<object>()), OPS_ENABLED: true, ticketsApi: { submit, mine } }));
vi.mock("../tickets/SubmittedTickets", () => ({ SubmittedTickets: () => null }));
import { OperationalServiceWorkspace } from "./OperationalServiceWorkspace";

const form = { kind: "STUDENT_CERTIFICATE", reason: "Cần giấy xác nhận đang học", purpose: "Xin visa", course: "", recipient: "Đại sứ quán" };
const draft = { id: "sent-draft", version: 1, form, status: "DRAFT", sent_to_university: false, updated_at: "2026-11-01T00:00:00Z" };
beforeEach(() => {
  window.localStorage.clear();
  vi.spyOn(globalThis, "fetch").mockImplementation(async url => new Response(JSON.stringify(String(url).endsWith("/users/me")
    ? { display_name: "Sinh viên thử", roles: ["STUDENT"] } : { items: [draft] }), { headers: { "content-type": "application/json" } }));
  mine.mockResolvedValue({ items: [] });
  submit.mockResolvedValue({ id: "t1", code: "HS-2026-000999" });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, "", "/"); });

it("marks a draft as sent after submission and removes its Submit button, also after a reload", async () => {
  const first = render(<ConfirmProvider><OperationalServiceWorkspace history /></ConfirmProvider>);
  fireEvent.click(await screen.findByTestId("draft-submit-sent-draft"));
  const card = await screen.findByRole("dialog", { name: "Gửi hồ sơ?" });
  expect(within(card).getByText("Đại sứ quán")).toBeInTheDocument();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.click(within(card).getByRole("button", { name: "Xác nhận gửi" }));
  expect(await screen.findByTestId("draft-sent-sent-draft")).toHaveTextContent("HS-2026-000999");
  expect(screen.queryByTestId("draft-submit-sent-draft")).toBeNull();
  first.unmount();
  render(<OperationalServiceWorkspace history />);
  await waitFor(() => expect(screen.getByTestId("draft-sent-sent-draft")).toHaveTextContent("HS-2026-000999"));
  expect(submit).toHaveBeenCalledTimes(1);
});

it("knows on another device that a draft was sent, from the case with the same words", async () => {
  const sent = { id: "t1", code: "HS-2026-000999", service_kind: "STUDENT_CERTIFICATE", created_at: "2026-11-01T07:05:00+07:00",
    summary: "Mục đích: Xin visa\nĐơn vị nhận: Đại sứ quán\nNội dung: Cần giấy xác nhận đang học" };
  mine.mockResolvedValue({ items: [sent] });
  const first = render(<OperationalServiceWorkspace history />);
  expect(await screen.findByTestId("draft-sent-sent-draft")).toHaveTextContent("HS-2026-000999");
  expect(screen.queryByTestId("draft-submit-sent-draft")).toBeNull();
  first.unmount();

  // Sent straight after saving: the case has whole seconds, so it looks half a second older than its draft.
  mine.mockResolvedValue({ items: [{ ...sent, created_at: "2026-10-31T23:59:59.500Z" }] });
  const second = render(<OperationalServiceWorkspace history />);
  expect(await screen.findByTestId("draft-sent-sent-draft")).toHaveTextContent("HS-2026-000999");
  second.unmount();

  // The same words sent before the draft was last saved are an older case, not this draft.
  mine.mockResolvedValue({ items: [{ ...sent, created_at: "2026-10-31T23:59:00Z" }] });
  render(<OperationalServiceWorkspace history />);
  expect(await screen.findByTestId("draft-submit-sent-draft")).toBeInTheDocument();
});

it("returns from a draft to the lists with a step back, opens it again with a step forward, and leaves no dead step after it was sent", async () => {
  Element.prototype.scrollIntoView = vi.fn();
  window.history.pushState(null, "", "/"); window.history.pushState(null, "", "/tickets");
  render(<ConfirmProvider><OperationalServiceWorkspace history /></ConfirmProvider>);
  const open = async () => fireEvent.click((await screen.findByText("Cần giấy xác nhận đang học")).closest("button")!);
  await open();
  expect(await screen.findByRole("region", { name: "Biểu mẫu hồ sơ" })).toBeInTheDocument();
  expect(window.location.search).toBe("?request=sent-draft");
  window.history.back();
  expect(await screen.findByTestId("draft-submit-sent-draft")).toBeInTheDocument(); expect(window.location.pathname + window.location.search).toBe("/tickets");
  window.history.forward();
  expect(await screen.findByRole("region", { name: "Biểu mẫu hồ sơ" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Hồ sơ của tôi" }));
  await screen.findByTestId("draft-submit-sent-draft"); await waitFor(() => expect(window.location.search).toBe(""));
  window.history.back(); await waitFor(() => expect(window.location.pathname).toBe("/"));
});
