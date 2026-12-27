// 2026-12-15: on a holiday (or a weekday the working calendar closes) every room says why it cannot be booked.
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RoomFinder } from "./RoomFinder";
import { roomsApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, roomsApi: { list: vi.fn(), availabilityMany: vi.fn(), preview: vi.fn(), confirm: vi.fn(), mine: vi.fn(), cancel: vi.fn(), newKey: vi.fn(() => "k") } };
});

const limits = { open: "07:00", close: "21:00", min_minutes: 30, max_minutes: 240, step_minutes: 30, horizon_days: 14, max_active_bookings: 3, closed_weekdays: [], closed_on_holidays: true };
const room = { id: "r1", room_code: "H1-101", display_name: "Phòng học 101", building: "H1", floor: 1, capacity: 40, kind: "lecture", features: [], status: "ACTIVE", source: "SYNTHETIC" };
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("RoomFinder closed day", () => {
  it("offers no booking and shows the reason", async () => {
    const reason = "Ngày 01/01/2027 là ngày nghỉ (Tết Dương lịch), không nhận đặt phòng.";
    vi.mocked(roomsApi.list).mockResolvedValue({ items: [room], buildings: ["H1"], source: "SYNTHETIC", limits } as never);
    vi.mocked(roomsApi.availabilityMany).mockResolvedValue({ date: "2027-01-01", open: "07:00", close: "21:00", limits, closed: reason, items: [{ room, busy: [] }], missing: [] } as never);
    vi.mocked(roomsApi.mine).mockResolvedValue({ items: [] });
    render(<RoomFinder />);
    expect(await screen.findByTestId("rooms-day-closed")).toHaveTextContent(reason);
    expect(screen.getByTestId("room-card-H1-101")).toBeInTheDocument();
    expect(screen.queryByTestId("room-book-H1-101")).toBeNull();
    // Neither free nor taken: the day is closed.
    expect(screen.getByTestId("room-card-H1-101")).toHaveTextContent("Không nhận đặt");
    expect(screen.queryByText("Đang trống")).toBeNull(); expect(screen.getByRole("heading", { name: /Các phòng/ })).toBeInTheDocument();
    expect(screen.getByText("Ngày này không nhận đặt phòng. Hãy chọn ngày khác.")).toBeInTheDocument();
  });

  it("books normally on an open day", async () => {
    vi.mocked(roomsApi.list).mockResolvedValue({ items: [room], buildings: ["H1"], source: "SYNTHETIC", limits } as never);
    vi.mocked(roomsApi.availabilityMany).mockResolvedValue({ date: "2027-01-04", open: "07:00", close: "21:00", limits, closed: null, items: [{ room, busy: [] }], missing: [] } as never);
    vi.mocked(roomsApi.mine).mockResolvedValue({ items: [] });
    render(<RoomFinder />);
    await screen.findByTestId("room-book-H1-101");
    expect(screen.queryByTestId("rooms-day-closed")).toBeNull();
  });

  it("offers nothing on a typed date outside the booking window, and brings an odd number of seats into range", async () => {
    vi.mocked(roomsApi.list).mockResolvedValue({ items: [room], buildings: ["H1"], source: "SYNTHETIC", limits } as never);
    vi.mocked(roomsApi.availabilityMany).mockResolvedValue({ date: "2027-01-04", open: "07:00", close: "21:00", limits, closed: null, items: [{ room, busy: [] }], missing: [] } as never);
    vi.mocked(roomsApi.mine).mockResolvedValue({ items: [] });
    render(<RoomFinder />);
    await screen.findByTestId("room-book-H1-101");
    for (const day of ["2020-01-01", "2099-01-01"]) {
      fireEvent.change(document.getElementById("date-input")!, { target: { value: day } });
      expect(await screen.findByTestId("rooms-day-closed")).toHaveTextContent("từ hôm nay đến 14 ngày tới");
      expect(screen.queryByTestId("room-book-H1-101")).toBeNull();
    }
    for (const [typed, sent] of [["-5", 1], ["100000", 1000]] as const) {
      fireEvent.change(document.getElementById("min-capacity-input")!, { target: { value: typed } });
      await waitFor(() => expect(roomsApi.list).toHaveBeenLastCalledWith(expect.objectContaining({ min_capacity: sent })));
    }
  });
});
