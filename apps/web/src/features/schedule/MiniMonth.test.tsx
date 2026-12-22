import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MiniMonth } from "./MiniMonth";
import { SlotPicker } from "./SlotPicker";
import { scheduleApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, scheduleApi: { ...actual.scheduleApi, list: vi.fn() } };
});
const list = vi.mocked(scheduleApi.list);
const MONDAY = Date.parse("2027-01-04T00:00:00+07:00");

describe("MiniMonth", () => {
  let resized: () => void = () => undefined;
  beforeEach(() => {
    vi.stubGlobal("ResizeObserver", class { constructor(seen: () => void) { resized = seen; } observe() {} disconnect() {} });
    list.mockResolvedValue({ items: [{ id: "x", kind: "EXAM", starts_at: "2027-01-05T07:30:00+07:00", ends_at: "2027-01-05T09:00:00+07:00" }] } as never);
  });
  afterEach(() => { cleanup(); vi.clearAllMocks(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it("asks for nothing while it is not on screen, then marks the days that hold something", async () => {
    const shown = vi.spyOn(HTMLElement.prototype, "offsetParent", "get").mockReturnValue(null);
    render(<MiniMonth monday={MONDAY} today="2027-01-06" version={0} onPick={() => undefined} />);
    act(() => resized());
    expect(list).not.toHaveBeenCalled();
    shown.mockReturnValue(document.body);
    act(() => resized());
    expect(await screen.findByRole("button", { name: "Mở tuần có ngày 05/01, hôm đó có lịch" })).toBeDefined();
    expect(list).toHaveBeenCalledTimes(1);
    expect(list.mock.calls[0][0]).toBe("2026-12-27T17:00:00.000Z"); // Monday 28/12 at midnight in Vietnam
    expect(screen.getByRole("button", { name: "Mở tuần có ngày 06/01" }).getAttribute("aria-current")).toBe("date");
  });

  it("opens the week of the pressed day, moves by month and by arrow keys", async () => {
    const pick = vi.fn();
    render(<MiniMonth monday={MONDAY} today="2027-01-06" version={0} onPick={pick} />);
    const month = within(screen.getByRole("region", { name: "Lịch tháng" }));
    fireEvent.click(month.getByRole("button", { name: "Mở tuần có ngày 20/01" }));
    expect(pick).toHaveBeenCalledWith("2027-01-20");
    const monday = month.getByRole("button", { name: "Mở tuần có ngày 04/01" });
    expect(monday.getAttribute("tabindex")).toBe("0");
    fireEvent.keyDown(monday, { key: "ArrowDown" });
    await waitFor(() => expect(document.activeElement).toBe(month.getByRole("button", { name: "Mở tuần có ngày 11/01" })));
    fireEvent.click(month.getByRole("button", { name: "Tháng sau" }));
    expect(month.getByRole("heading").textContent).toBe("Tháng 2/2027");
  });
});

describe("SlotPicker", () => {
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });
  it("offers the half hour under the pointer and starts an event there", () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 100, height: 600 } as DOMRect); // ten hours from 7:00
    const pick = vi.fn();
    const { container } = render(<SlotPicker firstHour={7} hours={10} onPick={pick} />);
    const day = container.firstElementChild!;
    fireEvent.mouseMove(day, { clientY: 100 + 60 * 5 + 35 });
    expect(day.textContent).toBe("12:30");
    fireEvent.click(day, { clientY: 100 + 60 * 5 + 35 });
    expect(pick).toHaveBeenLastCalledWith(12 * 60 + 30);
    fireEvent.click(day, { clientY: 2000 }); // below the last hour: the last half hour, not the night
    expect(pick).toHaveBeenLastCalledWith(16 * 60 + 30);
    fireEvent.mouseLeave(day);
    expect(day.textContent).toBe("");
  });
});
