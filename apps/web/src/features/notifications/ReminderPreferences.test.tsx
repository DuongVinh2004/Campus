import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ReminderPreferences, ReminderPreferencesForMe, reminderKindsFor } from "./ReminderPreferences";

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const problem = (status: number, detail: string) => json(status, { type: "x", title: "t", status, detail, code: "X" });

describe("ReminderPreferences", () => {
  it("shows a switch per kind with its current state", async () => {
    fetchMock.mockResolvedValue(json(200, { exam: true, sources: false }));
    render(<ReminderPreferences kinds={["exam", "sources"]} />);
    const exam = await screen.findByRole("switch", { name: "Nhắc lịch thi" });
    expect(exam.getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("switch", { name: "Nhắc rà soát nguồn tài liệu" }).getAttribute("aria-checked")).toBe("false");
    expect(exam.getAttribute("aria-describedby")).toBe("pref-exam-help");
  });

  it("shows only the kinds asked for", async () => {
    fetchMock.mockResolvedValue(json(200, { exam: true, sources: true }));
    render(<ReminderPreferences />);
    await screen.findByRole("switch", { name: "Nhắc lịch thi" });
    expect(screen.queryByRole("switch", { name: /nguồn/ })).toBeNull();
  });

  it("sends only the changed kind and shows what the server answers", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { exam: true, sources: true }));
    fetchMock.mockResolvedValueOnce(json(200, { exam: false, sources: true }));
    render(<ReminderPreferences />);
    fireEvent.click(await screen.findByRole("switch", { name: "Nhắc lịch thi" }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Nhắc lịch thi" }).getAttribute("aria-checked")).toBe("false"));
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/v1/notifications/preferences");
    expect((init as RequestInit).method).toBe("PUT");
    expect(JSON.parse((init as RequestInit).body as string)).toEqual({ exam: false });
  });

  it("undoes the change and says so when the server refuses it", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { exam: true, sources: true }));
    fetchMock.mockResolvedValueOnce(problem(500, "Máy chủ lỗi."));
    render(<ReminderPreferences />);
    fireEvent.click(await screen.findByRole("switch", { name: "Nhắc lịch thi" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Máy chủ lỗi");
    expect(screen.getByRole("switch", { name: "Nhắc lịch thi" }).getAttribute("aria-checked")).toBe("true");
  });

  it("explains when the settings cannot be loaded", async () => {
    fetchMock.mockRejectedValue(new Error("offline"));
    render(<ReminderPreferences />);
    expect((await screen.findByRole("alert")).textContent).toContain("Chưa tải được");
  });

  it("ignores a second click while the first is being saved", async () => {
    let release: (value: Response) => void = () => undefined;
    fetchMock.mockResolvedValueOnce(json(200, { exam: true, sources: true }));
    fetchMock.mockReturnValueOnce(new Promise<Response>((resolve) => (release = resolve)));
    render(<ReminderPreferences />);
    const toggle = await screen.findByRole("switch", { name: "Nhắc lịch thi" });
    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect(fetchMock).toHaveBeenCalledTimes(2); // the load and one save
    release(json(200, { exam: false, sources: true }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Nhắc lịch thi" }).getAttribute("aria-checked")).toBe("false"));
  });
});

describe("reminders by role", () => {
  it("offers the source reminder only to people who manage knowledge", () => {
    expect(reminderKindsFor(["STUDENT"])).toEqual(["exam", "exit_tickets"]);
    // The exam and exit-ticket jobs only ever reach students (application/campus_ops/reminders.py).
    expect(reminderKindsFor(["SUPPORT_OFFICER"])).toEqual([]);
    expect(reminderKindsFor(["LECTURER", "KNOWLEDGE_CONTRIBUTOR"])).toEqual([]);
    expect(reminderKindsFor(["KNOWLEDGE_ADMIN"])).toEqual(["sources"]);
    expect(reminderKindsFor(["SYSTEM_ADMIN"])).toEqual(["sources"]);
    expect(reminderKindsFor(["STUDENT", "KNOWLEDGE_ADMIN"])).toEqual(["exam", "exit_tickets", "sources"]);
    expect(reminderKindsFor(undefined)).toEqual(["exam"]);
  });

  it("leaves out the switches the proactive reminders have taken over", () => {
    expect(reminderKindsFor(["STUDENT"], true)).toEqual([]);
    expect(reminderKindsFor(["STUDENT", "KNOWLEDGE_ADMIN"], true)).toEqual(["sources"]);
    expect(reminderKindsFor(undefined, true)).toEqual([]);
  });

  it("puts class news under its own heading when the proactive reminders have the first one", async () => {
    fetchMock.mockImplementation(async () => json(200, { learning: true }));
    render(<ReminderPreferences kinds={["learning"]} />);
    await screen.findByRole("switch", { name: "Tin từ lớp học" });
    expect(screen.getByRole("heading", { name: "Học liệu" })).toBeTruthy();
  });

  it("says so when a role has nothing to switch", async () => {
    fetchMock.mockImplementation(async (url: string) =>
      String(url).includes("/v1/users/me") ? json(200, { roles: ["SUPPORT_OFFICER"] }) : json(200, { exam: true, sources: true }));
    render(<ReminderPreferencesForMe />);
    expect(await screen.findByText("Tài khoản của bạn chưa có loại nhắc nào để bật hoặc tắt.")).toBeTruthy();
    expect(screen.queryByRole("switch")).toBeNull();
  });

  it.each([
    ["STUDENT", false],
    ["KNOWLEDGE_ADMIN", true],
  ])("for a %s the source switch is shown: %s", async (role, shown) => {
    fetchMock.mockImplementation(async (url: string) =>
      String(url).includes("/v1/users/me") ? json(200, { roles: [role] }) : json(200, { exam: true, sources: true }));
    render(<ReminderPreferencesForMe />);
    await screen.findAllByRole("switch");
    expect(screen.queryByRole("switch", { name: "Nhắc rà soát nguồn tài liệu" }) !== null).toBe(shown);
    expect(screen.queryByRole("switch", { name: "Nhắc lịch thi" }) !== null).toBe(!shown);
  });

  it("falls back to the exam switch when the person cannot be identified", async () => {
    fetchMock.mockImplementation(async (url: string) =>
      String(url).includes("/v1/users/me") ? problem(401, "no session") : json(200, { exam: true, sources: true }));
    render(<ReminderPreferencesForMe />);
    await screen.findByRole("switch", { name: "Nhắc lịch thi" });
    expect(screen.queryByRole("switch", { name: /nguồn/ })).toBeNull();
  });
});
