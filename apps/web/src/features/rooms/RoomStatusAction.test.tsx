import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { roomsApi, type Room } from "@/lib/campus-ops-api";
import { RoomStatusAction } from "./RoomStatusAction";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, roomsApi: { setStatus: vi.fn() } };
});

const room: Room = { id: "r1", room_code: "TV-201", display_name: "Phòng nhóm 201", building: "TV", floor: 2, capacity: 8, kind: "meeting", features: [], status: "ACTIVE", source: "LOCAL_SYNTHETIC" };

describe("RoomStatusAction", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("takes a room out of use with a reason and says what is still in it", async () => {
    vi.mocked(roomsApi.setStatus).mockResolvedValue({ room: { ...room, status: "MAINTENANCE" }, changed: true, bookings: 2, lessons: 5 });
    const onChanged = vi.fn();
    render(<RoomStatusAction room={room} onChanged={onChanged} />);
    fireEvent.click(screen.getByTestId("room-status-TV-201"));
    const send = screen.getByRole("button", { name: "Báo bảo trì" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Lý do bảo trì"), { target: { value: "Hỏng máy chiếu" } });
    fireEvent.click(send);
    await waitFor(() => expect(roomsApi.setStatus).toHaveBeenCalledWith("r1", "MAINTENANCE", "Hỏng máy chiếu"));
    expect(await screen.findByRole("heading", { name: "Phòng TV-201 đang bảo trì" })).toBeInTheDocument();
    expect(screen.getByText(/2 lượt đặt/)).toHaveTextContent("5 buổi học");
    expect(onChanged).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Đóng" }));
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("puts a room back without asking why", async () => {
    vi.mocked(roomsApi.setStatus).mockResolvedValue({ room, changed: true, bookings: 0, lessons: 0 });
    render(<RoomStatusAction room={{ ...room, status: "MAINTENANCE" }} onChanged={vi.fn()} />);
    fireEvent.click(screen.getByTestId("room-status-TV-201"));
    expect(screen.queryByLabelText("Lý do bảo trì")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Mở lại phòng" }));
    await waitFor(() => expect(roomsApi.setStatus).toHaveBeenCalledWith("r1", "ACTIVE", ""));
    expect(await screen.findByRole("heading", { name: "Phòng TV-201 đã mở lại" })).toBeInTheDocument();
  });
});
