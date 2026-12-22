import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NudgePreferences, TodayTasks } from "./TodayTasks";
import { nudgesApi } from "../../lib/nudges-api";

vi.mock("../../lib/nudges-api", () => ({ nudgesApi: { today: vi.fn(), done: vi.fn(), snooze: vi.fn(), preferences: vi.fn(), setPreferences: vi.fn() } }));
vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href}>{children}</a> }));
const api = vi.mocked(nudgesApi);

const item = { key: "ann:1", kind: "ANNOUNCEMENT_ACK", title: "Lịch thi cuối kỳ", reason: "Hạn xác nhận ngày mai", due_at: null, urgency: "HIGH", link: "/announcements?id=1" };

describe("TodayTasks", () => {
  beforeEach(() => {
    Object.values(api).forEach(m => m.mockReset());
    api.preferences.mockResolvedValue({ preferences: { EXAM: true, PRACTICE_DUE: false, DIGEST: false } });
  });
  afterEach(() => cleanup());

  it("lists tasks with a word for urgency and reloads after Done", async () => {
    api.today.mockResolvedValueOnce({ items: [item] }).mockResolvedValueOnce({ items: [] });
    api.done.mockResolvedValue({ key: "ann:1", state: "DONE" });
    render(<TodayTasks />);
    expect(await screen.findByText("Gấp")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lịch thi cuối kỳ" }).getAttribute("href")).toBe("/announcements?id=1");
    fireEvent.click(screen.getByRole("button", { name: "Đã xong : Lịch thi cuối kỳ" }));
    await waitFor(() => expect(api.done).toHaveBeenCalledWith("ann:1"));
    expect(await screen.findByText(/không có việc nào/)).toBeTruthy();
  });

  it("snoozes for a day and shows a failure instead of crashing", async () => {
    api.today.mockResolvedValueOnce({ items: [item] });
    api.snooze.mockRejectedValue(new Error("Không hoãn được."));
    render(<TodayTasks />);
    fireEvent.click(await screen.findByRole("button", { name: /^Nhắc lại ngày mai/ }));
    await waitFor(() => expect(api.snooze).toHaveBeenCalledWith("ann:1", 24));
    expect((await screen.findByRole("alert")).textContent).toContain("Không hoãn được");
  });

  it("shows every task kind in words, never its code", async () => {
    api.today.mockResolvedValueOnce({ items: [{ ...item, key: "p:1", kind: "PRACTICE_DUE", urgency: "LOW", title: "Bộ câu hỏi 1" }] });
    render(<TodayTasks />);
    await screen.findByText("Bộ câu hỏi 1");
    expect(document.querySelector(".today-task-kind")).toHaveTextContent("Câu ôn tập đến hạn");
    expect(screen.queryByText(/PRACTICE_DUE/)).toBeNull();
  });

  it("saves one reminder preference at a time and puts it back when saving fails", async () => {
    api.setPreferences.mockResolvedValueOnce({ preferences: { EXAM: true, PRACTICE_DUE: true, DIGEST: false } })
      .mockRejectedValueOnce(new Error("Không lưu được."));
    render(<NudgePreferences />);
    const practice = await screen.findByRole("checkbox", { name: "Câu ôn tập đến hạn" });
    expect((practice as HTMLInputElement).checked).toBe(false);
    expect(screen.queryByRole("checkbox", { name: /Bản tin/ })).toBeNull();  // the digest switch only while proactive.digest is on
    fireEvent.click(practice);
    await waitFor(() => expect(api.setPreferences).toHaveBeenCalledWith({ PRACTICE_DUE: true }));
    expect(await screen.findByText("Đã lưu tùy chọn nhắc.")).toBeTruthy();
    const exam = screen.getByRole("checkbox", { name: "Lịch thi" });
    fireEvent.click(exam);
    expect((await screen.findByRole("alert")).textContent).toContain("Không lưu được");
    expect((screen.getByRole("checkbox", { name: "Lịch thi" }) as HTMLInputElement).checked).toBe(true);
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
    expect(screen.queryByText("Tùy chọn nhắc")).toBeNull();
  });
});
