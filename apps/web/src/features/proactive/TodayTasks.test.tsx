import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NudgePreferences, TodayTasks, nudgeKindsFor } from "./TodayTasks";
import { ApiClientError } from "../../lib/api/client";
import { nudgesApi } from "../../lib/nudges-api";

vi.mock("../../lib/nudges-api", () => ({ nudgesApi: { today: vi.fn(), done: vi.fn(), snooze: vi.fn(), restore: vi.fn(), preferences: vi.fn(), setPreferences: vi.fn() } }));
vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));
const api = vi.mocked(nudgesApi);

const item = { key: "ann:1", kind: "ANNOUNCEMENT_ACK", title: "Lịch thi cuối kỳ", reason: "Hạn xác nhận ngày mai", due_at: null, urgency: "HIGH", link: "/announcements?id=1" };

describe("TodayTasks", () => {
  beforeEach(() => {
    Object.values(api).forEach(m => m.mockReset());
    api.preferences.mockResolvedValue({ preferences: { EXAM: true, PRACTICE_DUE: false, DIGEST: false } });
  });
  afterEach(() => cleanup());

  it("lists tasks with a word for urgency and reloads after one is hidden", async () => {
    api.today.mockResolvedValueOnce({ items: [item] }).mockResolvedValueOnce({ items: [] });
    api.done.mockResolvedValue({ key: "ann:1", state: "DONE" });
    render(<TodayTasks />);
    expect(await screen.findByText("Gấp")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lịch thi cuối kỳ" }).getAttribute("href")).toBe("/announcements?id=1");
    fireEvent.click(screen.getByRole("button", { name: "Ẩn việc này : Lịch thi cuối kỳ" }));
    await waitFor(() => expect(api.done).toHaveBeenCalledWith("ann:1"));
    expect(await screen.findByText(/không có việc nào/)).toBeTruthy();
  });

  it("snoozes for a day and shows a failure instead of crashing", async () => {
    api.today.mockResolvedValueOnce({ items: [item] });
    api.snooze.mockRejectedValue(new ApiClientError({ type: "x", title: "t", status: 409, detail: "Không hoãn được.", code: "X" }));
    render(<TodayTasks />);
    fireEvent.click(await screen.findByRole("button", { name: /^Nhắc lại ngày mai/ }));
    await waitFor(() => expect(api.snooze).toHaveBeenCalledWith("ann:1", 24));
    expect((await screen.findByRole("alert")).textContent).toContain("Không hoãn được");
  });

  it("keeps the list after a failure, and takes a task pressed away by mistake back", async () => {
    api.today.mockResolvedValueOnce({ items: [item] }).mockResolvedValueOnce({ items: [] }).mockResolvedValueOnce({ items: [item] });
    api.done.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ key: "ann:1", state: "DONE" });
    api.restore.mockResolvedValue({ key: "ann:1", state: "RESTORED" });
    render(<TodayTasks quiet />);
    fireEvent.click(await screen.findByRole("button", { name: /^Ẩn việc này/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Chưa lưu được. Hãy thử lại.");
    fireEvent.click(await screen.findByRole("button", { name: /^Ẩn việc này/ }));
    expect(await screen.findByText("Đã ẩn: Lịch thi cuối kỳ")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hoàn tác" }));
    await waitFor(() => expect(api.restore).toHaveBeenCalledWith("ann:1"));
    expect(await screen.findByRole("link", { name: "Lịch thi cuối kỳ" })).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Hoàn tác" })).toBeNull());
  });

  it("shows every task kind in words, never its code", async () => {
    api.today.mockResolvedValueOnce({ items: [{ ...item, key: "p:1", kind: "PRACTICE_DUE", urgency: "LOW", title: "Bộ câu hỏi 1" }] });
    render(<TodayTasks />);
    await screen.findByText("Bộ câu hỏi 1");
    expect(document.querySelector(".today-task-kind")).toHaveTextContent("Câu ôn tập đến hạn");
    expect(screen.queryByText(/PRACTICE_DUE/)).toBeNull();
  });

  it("words the four levels the engine sends, and gives the deadline the reason leaves out", async () => {
    const due_at = "2030-05-15T10:00:00Z";
    api.today.mockResolvedValueOnce({ items: [
      { ...item, key: "1", kind: "EXAM", title: "Thi Toán", urgency: "CRITICAL", due_at },
      { ...item, key: "2", title: "Xác nhận quy chế", urgency: "HIGH", due_at },
      { ...item, key: "3", kind: "PROCEDURE_DRAFT", title: "Xin bảng điểm", urgency: "NORMAL", due_at },
      { ...item, key: "4", kind: "PRACTICE_DUE", title: "Ôn chương 1", urgency: "LOW" },
    ] });
    render(<TodayTasks />);
    await screen.findByText("Thi Toán");
    expect([...document.querySelectorAll(".today-task-kind strong")].map(node => node.textContent)).toEqual(["Làm ngay", "Gấp", "Nên làm sớm", "Nhắc nhẹ"]);
    expect([...document.querySelectorAll(".today-task-due")].map(node => node.textContent)).toEqual(["Hạn 15/05/2030, 17:00", "Hạn 15/05/2030, 17:00"]);
  });

  it("offers the reminders of student work to students only", () => {
    expect(nudgeKindsFor(["LECTURER"])).toEqual(["ANNOUNCEMENT_ACK", "ANNOUNCEMENT_URGENT_UNREAD"]);
    expect(nudgeKindsFor(["STUDENT"])).toContain("EXAM");
    expect(nudgeKindsFor(undefined)).toEqual(nudgeKindsFor(["STUDENT"]));
  });

  it("saves one reminder preference at a time and puts it back when saving fails", async () => {
    api.setPreferences.mockResolvedValueOnce({ preferences: { EXAM: true, PRACTICE_DUE: true, DIGEST: false } })
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<NudgePreferences />);
    const practice = await screen.findByRole("switch", { name: "Câu ôn tập đến hạn" });
    expect((practice as HTMLInputElement).checked).toBe(false);
    expect(screen.queryByRole("switch", { name: /Bản tin/ })).toBeNull();  // the digest switch only while proactive.digest is on
    fireEvent.click(practice);
    await waitFor(() => expect(api.setPreferences).toHaveBeenCalledWith({ PRACTICE_DUE: true }));
    expect(await screen.findByText("Đã lưu.")).toBeTruthy();
    const exam = screen.getByRole("switch", { name: "Lịch thi" });
    fireEvent.click(exam);
    expect((await screen.findByRole("alert")).textContent).toContain("Chưa lưu được cài đặt");
    expect((screen.getByRole("switch", { name: "Lịch thi" }) as HTMLInputElement).checked).toBe(true);
  });

  it("two switches turned one after the other each show what the server has of them", async () => {
    const answers: { ok: (value: { preferences: Record<string, boolean> }) => void; fail: (error: Error) => void }[] = [];
    api.setPreferences.mockImplementation(() => new Promise((ok, fail) => { answers.push({ ok, fail }); }));
    render(<NudgePreferences />);
    const practice = await screen.findByRole("switch", { name: "Câu ôn tập đến hạn" }), exam = screen.getByRole("switch", { name: "Lịch thi" });
    fireEvent.click(practice); fireEvent.click(exam);
    expect([practice, exam].map(one => (one as HTMLInputElement).checked)).toEqual([true, false]);
    await waitFor(() => expect(answers).toHaveLength(2)); // both are on their way: nothing is lost by leaving the page now
    answers[1].ok({ preferences: { EXAM: false, PRACTICE_DUE: false, DIGEST: false } });
    await waitFor(() => expect(api.setPreferences).toHaveBeenCalledTimes(2));
    expect(screen.queryByText("Đã lưu.")).toBeNull(); // not all of them yet
    expect(practice).toBeChecked(); // its own answer is not there yet
    answers[0].fail(new Error("mạng"));
    await waitFor(() => expect(practice).not.toBeChecked());
    expect(exam).not.toBeChecked();
    expect(screen.getByRole("alert")).toBeInTheDocument(); // one of them was not saved: the page does not say "saved"
    expect(screen.queryByText("Đã lưu.")).toBeNull();
    // Turned on and off again at once: one after the other, and the first answer does not turn it back.
    fireEvent.click(practice); fireEvent.click(practice);
    await waitFor(() => expect(answers).toHaveLength(3)); answers[2].ok({ preferences: { EXAM: false, PRACTICE_DUE: true } });
    await waitFor(() => expect(answers).toHaveLength(4)); expect(practice).not.toBeChecked();
    answers[3].ok({ preferences: { EXAM: false, PRACTICE_DUE: false } });
    expect(await screen.findByText("Đã lưu.")).toBeInTheDocument();
    expect(practice).not.toBeChecked();
    // Closed while one is being saved and opened again: it waits for that one, and does not show what was there before it.
    fireEvent.click(exam); await waitFor(() => expect(answers).toHaveLength(5)); cleanup();
    const loads = api.preferences.mock.calls.length;
    api.preferences.mockResolvedValue({ preferences: { EXAM: true, PRACTICE_DUE: false } });
    render(<NudgePreferences />);
    expect(api.preferences).toHaveBeenCalledTimes(loads);
    answers[4].ok({ preferences: { EXAM: true, PRACTICE_DUE: false } });
    expect(await screen.findByRole("switch", { name: "Lịch thi" })).toBeChecked();
  });

  it("quiet (chat welcome) shows nothing without tasks or on failure, and the list when there are tasks", async () => {
    api.today.mockResolvedValueOnce({ items: [] });
    const { container } = render(<TodayTasks quiet />);
    await waitFor(() => expect(api.today).toHaveBeenCalled());
    expect(container.textContent).toBe("");
    cleanup();
    api.today.mockRejectedValueOnce(new Error("Bạn cần đăng nhập."));
    const second = render(<TodayTasks quiet />);
    await waitFor(() => expect(api.today).toHaveBeenCalledTimes(2));
    expect(second.container.textContent).toBe("");
    cleanup();
    api.today.mockResolvedValueOnce({ items: [item] });
    render(<TodayTasks quiet />);
    expect(await screen.findByText("Gấp")).toBeTruthy();
    expect(screen.queryByText("Chọn loại nhắc")).toBeNull();
  });
});
