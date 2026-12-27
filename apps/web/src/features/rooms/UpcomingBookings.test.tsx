import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { roomsApi, type RoomRequest } from "@/lib/campus-ops-api";
import { UpcomingBookings } from "./UpcomingBookings";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, roomsApi: { requests: vi.fn(), cancel: vi.fn() } };
});

const booking: RoomRequest = {
  id: "b7", booking_id: "b7", code: "BK-261224-AA11", room_id: "r1", room_code: "TV-201", room_name: "Phòng nhóm 201",
  building: "TV", starts_at: "2026-12-24T06:00:00+00:00", ends_at: "2026-12-24T07:00:00+00:00", purpose: "Học nhóm",
  attendees: 4, status: "CONFIRMED", created_at: "2026-12-20T00:00:00+00:00", cancelled_at: null, can_cancel: true, owner_display: "Sinh viên A",
};

/** Opening a <details> sends its own toggle event, as in the browser. */
const open = () => { (screen.getByTestId("upcoming-bookings") as HTMLDetailsElement).open = true; };

describe("UpcomingBookings", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("asks for the list only once it is opened", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValue({ items: [] });
    render(<UpcomingBookings />);
    expect(roomsApi.requests).not.toHaveBeenCalled();
    open();
    expect(await screen.findByText("Không có lượt đặt nào sắp tới.")).toBeInTheDocument();
    expect(roomsApi.requests).toHaveBeenCalledWith("CONFIRMED");
  });

  it("reads the list again when a request was just decided, once it has been opened", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValueOnce({ items: [] }).mockResolvedValue({ items: [booking] });
    const { rerender } = render(<UpcomingBookings version={0} />);
    rerender(<UpcomingBookings version={1} />);
    expect(roomsApi.requests).not.toHaveBeenCalled();
    open();
    await screen.findByText("Không có lượt đặt nào sắp tới.");
    rerender(<UpcomingBookings version={2} />);
    expect(await screen.findByTestId("upcoming-BK-261224-AA11")).toBeInTheDocument();
  });

  it("cancels someone's booking only with a reason and after asking once more", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValueOnce({ items: [booking] }).mockResolvedValue({ items: [] });
    vi.mocked(roomsApi.cancel).mockResolvedValue({ ...booking, status: "CANCELLED" });
    render(<ConfirmProvider><UpcomingBookings /></ConfirmProvider>);
    open();
    const row = await screen.findByTestId("upcoming-BK-261224-AA11");
    fireEvent.click(within(row).getByRole("button", { name: "Hủy đặt BK-261224-AA11" }));
    expect(within(row).getByLabelText("Lý do hủy")).toHaveAccessibleDescription(/Ít nhất 5 ký tự/); // the button below is off until then
    const send = within(row).getByRole("button", { name: "Hủy đặt" });
    fireEvent.change(within(row).getByLabelText("Lý do hủy"), { target: { value: "hỏng" } });
    expect(send).toBeDisabled();
    fireEvent.change(within(row).getByLabelText("Lý do hủy"), { target: { value: "Phòng hỏng điều hòa" } });
    fireEvent.click(send);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Phòng hỏng điều hòa")).toBeInTheDocument();
    expect(roomsApi.cancel).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Hủy đặt" }));
    await waitFor(() => expect(roomsApi.cancel).toHaveBeenCalledWith("b7", "Phòng hỏng điều hòa"));
    expect(await screen.findByText("Không có lượt đặt nào sắp tới.")).toBeInTheDocument();
  });
});
