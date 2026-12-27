// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MutationToaster } from "./MutationToaster";
import { ToastProvider } from "./Toast";
import { tellDone } from "@/lib/mutation-feedback";

const original = window.fetch;
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); window.fetch = original; });

const answer = (...replies: [number, string][]) => {
  window.fetch = vi.fn(async () => { const [status, detail] = replies.shift()!; return new Response(JSON.stringify({ detail }), { status }); }) as typeof fetch;
};
const page = (alert?: string) => render(<ToastProvider><MutationToaster />{alert && <p role="alert">{alert}</p>}</ToastProvider>);
const save = () => act(async () => { await window.fetch("/v1/rooms/requests/r1/decision", { method: "POST" }); await vi.advanceTimersByTimeAsync(400); });

it("tells an error once: the form's own sentence is not repeated in a toast", async () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 10, bottom: 40, height: 30 } as DOMRect);
  answer([409, "Phòng vừa có người đặt."]);
  page("Phòng vừa có người đặt.");
  await save();
  expect(screen.getAllByText("Phòng vừa có người đặt.")).toHaveLength(1);
});

it("shows the toast when the page says nothing, and a later success takes the error away", async () => {
  answer([409, "Phòng vừa có người đặt."], [200, ""]);
  page();
  await save();
  expect(screen.getByRole("alert")).toHaveTextContent("Phòng vừa có người đặt.");
  await save();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Đã báo kết quả cho người gửi yêu cầu phòng.")).toBeInTheDocument();
});

it("leaves a success to the page when the page has just told it in its own words", async () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 10, bottom: 40, height: 30 } as DOMRect);
  const reply = async () => new Response("{}", { status: 200 });
  window.fetch = vi.fn(reply) as typeof fetch;
  const view = (note?: string) => <ToastProvider><MutationToaster />{note && <p role="status" className="case-ok">{note}</p>}</ToastProvider>;
  const { rerender } = render(view());
  await act(async () => { await window.fetch("/v1/rooms/requests/r1/decision", { method: "POST" }); });
  rerender(view("Đã từ chối yêu cầu của lớp 66IT1."));
  await act(async () => { await vi.advanceTimersByTimeAsync(400); });
  expect(screen.queryByText("Đã báo kết quả cho người gửi yêu cầu phòng.")).toBeNull();
  // An old notice still on the page says nothing about the next write.
  await save();
  expect(screen.getByText("Đã báo kết quả cho người gửi yêu cầu phòng.")).toBeInTheDocument();
});

it("does not add a second story when the form has just told of a lost connection in its own words", async () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 10, bottom: 40, height: 30 } as DOMRect);
  window.fetch = vi.fn(async () => { throw new TypeError("Failed to fetch"); }) as typeof fetch;
  const view = (note?: string) => <ToastProvider><MutationToaster />{note && <p role="alert">{note}</p>}</ToastProvider>;
  const { rerender } = render(view());
  await act(async () => { await window.fetch("/v1/rooms/requests/r1/decision", { method: "POST" }).catch(() => {}); });
  rerender(view("Mất kết nối nên chưa rõ đã ghi hay chưa."));
  await act(async () => { await vi.advanceTimersByTimeAsync(400); });
  expect(screen.getAllByRole("alert")).toHaveLength(1);
});

it("takes an error toast away when the page tells in its own words that it went through", async () => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 10, bottom: 40, height: 30 } as DOMRect);
  const view = (note?: string) => <ToastProvider><MutationToaster />{note && <p role="status" data-tone="success">{note}</p>}</ToastProvider>;
  answer([409, "Phòng vừa có người đặt."]);
  const { rerender } = render(view());
  await save();
  expect(screen.getByRole("alert")).toHaveTextContent("Phòng vừa có người đặt.");
  act(() => tellDone("Đã tới nơi."));
  rerender(view("Đã tới nơi."));
  await act(async () => { await vi.advanceTimersByTimeAsync(400); });
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getAllByText("Đã tới nơi.")).toHaveLength(1);
});
