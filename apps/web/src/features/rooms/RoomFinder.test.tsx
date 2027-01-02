import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { RoomFinder } from "./RoomFinder";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { roomsApi, type RoomList, type Availability, type Booking, type BookingPreview } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return {
    ...actual,
    roomsApi: {
      list: vi.fn(),
      availabilityMany: vi.fn(),
      preview: vi.fn(),
      confirm: vi.fn(),
      mine: vi.fn(),
      cancel: vi.fn(),
      newKey: vi.fn(() => "test-idempotency-key"),
    },
    problemMessage: vi.fn((err: unknown) => (err as { message?: string })?.message || "Lỗi thao tác"),
  };
});

const mockLimits = {
  open: "07:00",
  close: "21:00",
  min_minutes: 30,
  max_minutes: 240,
  step_minutes: 15,
  horizon_days: 14,
  max_active_bookings: 3,
};

const mockRoomList: RoomList = {
  source: "LOCAL_SYNTHETIC",
  buildings: ["H1", "H2"],
  limits: mockLimits,
  items: [
    {
      id: "room-101",
      room_code: "H1-101",
      display_name: "Phòng học 101 H1",
      building: "H1",
      floor: 1,
      capacity: 40,
      kind: "lecture",
      features: ["WIFI", "MAY_CHIEU", "DIEU_HOA"],
      status: "ACTIVE",
      source: "LOCAL_SYNTHETIC",
    },
    {
      id: "room-102",
      room_code: "H1-102",
      display_name: "Phòng máy 102 H1",
      building: "H1",
      floor: 1,
      capacity: 30,
      kind: "lab",
      features: ["MAY_TINH"],
      status: "MAINTENANCE",
      source: "LOCAL_SYNTHETIC",
    },
  ],
};

const mockAvailability: Availability = {
  room: mockRoomList.items[0],
  date: "2025-05-10",
  open: "07:00",
  close: "21:00",
  limits: mockLimits,
  busy: [
    {
      starts_at: "2025-05-10T14:00:00+07:00",
      ends_at: "2025-05-10T16:00:00+07:00",
      type: "CLASS",
      label: "Cơ học kết cấu",
    },
  ],
};

const mockMyBookings: Booking[] = [
  {
    id: "booking-1",
    booking_id: "booking-1",
    code: "BK-12345",
    room_id: "room-101",
    room_code: "H1-101",
    room_name: "Phòng học 101 H1",
    building: "H1",
    starts_at: "2025-05-10T09:00:00+07:00",
    ends_at: "2025-05-10T11:00:00+07:00",
    purpose: "Học nhóm môn Tin học",
    attendees: 5,
    status: "CONFIRMED",
    created_at: "2025-05-09T08:00:00+07:00",
    cancelled_at: null,
    can_cancel: true,
  },
];

describe("RoomFinder", () => {
  beforeEach(() => {
    // The default slot follows the clock (now + lead time). Pin it to 08:00 in Hanoi so the slot never meets the mocked
    // 14:00-16:00 class: run between about 13:00 and 16:00 the card said "busy" and these tests failed.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2025-05-10T01:00:00Z"));
    vi.mocked(roomsApi.list).mockResolvedValue(mockRoomList);
    vi.mocked(roomsApi.availabilityMany).mockImplementation(async (ids: string[]) => ({
      date: mockAvailability.date, open: mockAvailability.open, close: mockAvailability.close, limits: mockLimits,
      items: mockRoomList.items.filter((r) => ids.includes(r.id)).map((room) => ({ room, busy: mockAvailability.busy })),
      missing: [],
    }));
    vi.mocked(roomsApi.mine).mockResolvedValue({ items: mockMyBookings });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  it("hiển thị banner dữ liệu mô phỏng, danh sách phòng và tiện nghi", async () => {
    render(<RoomFinder />);

    expect(
      await screen.findByText(
        "Dữ liệu trên trang này là mô phỏng, chưa nối với hệ thống của HUCE."
      )
    ).toBeInTheDocument();

    expect(await screen.findByTestId("room-card-H1-101")).toBeInTheDocument();
    expect(screen.getByText("Phòng học 101 H1")).toBeInTheDocument();
    expect(screen.getByText("Wi‑Fi")).toBeInTheDocument();
    expect(screen.getByText("Máy chiếu")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Đặt được ngay 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Đặt phòng H1-101" })).toBeEnabled();

    expect(screen.getByTestId("room-card-H1-102")).toBeInTheDocument();
    // A room that cannot be booked says why instead of showing a dead button.
    expect(screen.getByTestId("room-card-H1-102")).toHaveTextContent("Đang bảo trì");
    expect(screen.queryByTestId("room-book-H1-102")).toBeNull();
  });

  it("opens on the person's bookings from the link in a notification, also when the page is already open", async () => {
    window.history.replaceState(null, "", "/rooms#my-bookings");
    render(<RoomFinder />);
    expect(await screen.findByRole("tab", { name: /^Lượt đặt của tôi/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Tìm phòng" }));
    expect(screen.getByRole("tab", { name: "Tìm phòng" })).toHaveAttribute("aria-selected", "true");
    fireEvent(window, new HashChangeEvent("hashchange"));
    expect(screen.getByRole("tab", { name: /^Lượt đặt của tôi/ })).toHaveAttribute("aria-selected", "true");
    window.history.replaceState(null, "", "/rooms");
  });

  // The page stays in memory while another one is open, and next/link changes the address without a "hashchange".
  it("opens on the person's bookings when a notification brings them back to the page kept in memory", async () => {
    window.history.replaceState(null, "", "/rooms");
    const page = (mode: "visible" | "hidden") => <React.Activity mode={mode}><RoomFinder /></React.Activity>;
    const { rerender } = render(page("visible"));
    expect(await screen.findByRole("tab", { name: "Tìm phòng" })).toHaveAttribute("aria-selected", "true");
    rerender(page("hidden"));
    window.history.pushState(null, "", "/rooms#my-bookings");
    rerender(page("visible"));
    expect(await screen.findByRole("tab", { name: /^Lượt đặt của tôi/ })).toHaveAttribute("aria-selected", "true");
    window.history.replaceState(null, "", "/rooms");
  });

  it("opens on the person's bookings when the link is pressed on this very page", async () => {
    window.history.replaceState(null, "", "/rooms");
    render(<><a href="/rooms#my-bookings" onClick={(event) => event.preventDefault()}>Thông báo</a><RoomFinder /></>);
    expect(await screen.findByRole("tab", { name: "Tìm phòng" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("link", { name: "Thông báo" }));
    expect(screen.getByRole("tab", { name: /^Lượt đặt của tôi/ })).toHaveAttribute("aria-selected", "true");
  });

  it("names every booking button after its room, so a screen reader can tell them apart", async () => {
    vi.mocked(roomsApi.list).mockResolvedValue({ ...mockRoomList, items: mockRoomList.items.map((r) => ({ ...r, status: "ACTIVE" as const })) });
    render(<RoomFinder />);
    await screen.findByTestId("room-card-H1-101");
    const names = mockRoomList.items.map((r) => screen.getByTestId(`room-book-${r.room_code}`).textContent?.trim());
    expect(names).toEqual(mockRoomList.items.map((r) => expect.stringMatching(new RegExp(`${r.room_code}$`))));
    expect(new Set(names).size).toBe(names.length);
  });

  it("hỏi khả dụng của mọi phòng bằng một yêu cầu duy nhất", async () => {
    render(<RoomFinder />);
    await screen.findByTestId("room-card-H1-101");
    expect(roomsApi.availabilityMany).toHaveBeenCalledTimes(1);
    expect(vi.mocked(roomsApi.availabilityMany).mock.calls[0][0]).toEqual(mockRoomList.items.map((r) => r.id));
  });

  it("hiển thị lỗi khi tải phòng thất bại và cho phép thử lại", async () => {
    vi.mocked(roomsApi.list).mockRejectedValueOnce(new Error("Không thể kết nối máy chủ"));

    render(<RoomFinder />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Không thể kết nối máy chủ");

    const retryBtn = screen.getByRole("button", { name: "Thử lại" });
    fireEvent.click(retryBtn);

    expect(await screen.findByTestId("room-card-H1-101")).toBeInTheDocument();
  });

  it("thực hiện luồng mở dialog, xem trước và xác nhận đặt phòng", async () => {
    const mockPreview: BookingPreview = {
      preview_id: "prev-123",
      can_confirm: true,
      problems: [],
      conflicts: [],
      expires_at: "2025-05-10T09:15:00+07:00",
      notice: "Phòng đủ điều kiện để xác nhận.",
      summary: {
        room_id: "room-101",
        room_code: "H1-101",
        room_name: "Phòng học 101 H1",
        starts_at: "2025-05-10T09:00:00+07:00",
        ends_at: "2025-05-10T11:00:00+07:00",
        purpose: "Họp nhóm đồ án tốt nghiệp",
        attendees: 4,
      },
    };

    const mockConfirmed: Booking = {
      id: "booking-2",
      booking_id: "booking-2",
      code: "BK-67890",
      room_id: "room-101",
      room_code: "H1-101",
      room_name: "Phòng học 101 H1",
      building: "H1",
      starts_at: "2025-05-10T09:00:00+07:00",
      ends_at: "2025-05-10T11:00:00+07:00",
      purpose: "Họp nhóm đồ án tốt nghiệp",
      attendees: 4,
      status: "CONFIRMED",
      created_at: "2025-05-09T08:30:00+07:00",
      cancelled_at: null,
      can_cancel: true,
    };

    vi.mocked(roomsApi.preview).mockResolvedValue(mockPreview);
    vi.mocked(roomsApi.confirm).mockResolvedValue(mockConfirmed);

    const dispatchSpy = vi.spyOn(window, "dispatchEvent");

    render(<RoomFinder />);

    const bookBtn = await screen.findByTestId("room-book-H1-101");
    fireEvent.click(bookBtn);

    const dialog = screen.getByTestId("booking-dialog");
    expect(dialog).toBeInTheDocument();
    // Audit 2026-12-22: the dialog opened while the keyboard focus stayed on the page behind it.
    expect(screen.getByRole("dialog")).toContainElement(document.activeElement as HTMLElement);

    const purposeInput = screen.getByLabelText(/Mục đích sử dụng/);
    // What is wrong is said under its own field, which gets the focus.
    fireEvent.click(screen.getByTestId("booking-preview-button"));
    expect(purposeInput).toHaveAccessibleDescription("Mục đích cần từ 3 đến 200 ký tự.");
    expect(purposeInput).toBeInvalid();
    expect(purposeInput).toHaveFocus();
    fireEvent.change(purposeInput, { target: { value: "Họp nhóm đồ án tốt nghiệp" } });
    expect(purposeInput).not.toHaveAttribute("aria-invalid");
    // A stray tap outside must not throw away what was typed.
    fireEvent.mouseDown(screen.getByRole("dialog").parentElement as HTMLElement);
    expect(screen.getByTestId("booking-dialog")).toBeInTheDocument();

    const previewBtn = screen.getByTestId("booking-preview-button");
    fireEvent.click(previewBtn);

    expect(await screen.findByText("Phòng còn trống trong khung giờ này.")).toBeInTheDocument();

    const confirmBtn = screen.getByTestId("booking-confirm-button");
    expect(confirmBtn).not.toBeDisabled();
    fireEvent.click(confirmBtn);

    expect(await screen.findByRole("heading", { name: "Đã đặt phòng" })).toBeInTheDocument();
    expect(screen.getByText("BK-67890")).toBeInTheDocument();

    expect(roomsApi.confirm).toHaveBeenCalledWith("prev-123", "test-idempotency-key");
    expect(dispatchSpy).toHaveBeenCalledWith(expect.objectContaining({ type: "campus:notifications-changed" }));
  });

  it("shows the class that takes a room at the chosen time, and keeps it out of the bookable list", async () => {
    render(<RoomFinder />);
    await screen.findByTestId("room-book-H1-101");
    fireEvent.change(screen.getByLabelText("Từ"), { target: { value: "14:30" } });
    expect(screen.getByLabelText("Đến")).toHaveValue("16:30"); // the end moves with the start
    expect(screen.getByTestId("room-card-H1-101")).toHaveTextContent("Bận 14:00 –\u2060 16:00");
    expect(screen.queryByTestId("room-book-H1-101")).toBeNull();
  });

  it("does not tell somebody who can book no room at all to try another time", async () => {
    vi.mocked(roomsApi.list).mockResolvedValue({ ...mockRoomList, items: [{ ...mockRoomList.items[0], booking_mode: null }] });
    render(<RoomFinder />);
    expect(await screen.findByText(/không tự đặt phòng nào ở đây/)).toBeInTheDocument();
    expect(screen.queryByText(/Hãy đổi giờ/)).toBeNull();
  });

  it("keeps rooms the person cannot book apart, with who can book them said once", async () => {
    vi.mocked(roomsApi.list).mockResolvedValue({ ...mockRoomList, items: [{ ...mockRoomList.items[0], booking_mode: "BOOK" }, { ...mockRoomList.items[1], status: "ACTIVE", booking_mode: null }] });
    render(<RoomFinder />);
    await screen.findByTestId("room-book-H1-101");
    expect(screen.queryByTestId("room-book-H1-102")).toBeNull();
    expect(screen.getAllByText("Giảng viên hoặc đơn vị gửi yêu cầu, cán bộ quản lý phòng duyệt.")).toHaveLength(1);
  });

  it("opens on the approval queue for someone who approves, and hides that tab from everyone else", async () => {
    const { rerender } = render(<RoomFinder approvals={{ count: 2, view: <p>hàng chờ</p> }} />);
    expect(screen.getByRole("tab", { name: "Chờ duyệt 2" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("hàng chờ")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Tìm phòng" }));
    expect(screen.getByText("hàng chờ")).not.toBeVisible();
    rerender(<RoomFinder approvals={{ count: null, view: null }} />);
    expect(screen.queryByRole("button", { name: /Chờ duyệt/ })).toBeNull();
    await screen.findByTestId("room-card-H1-101");
  });

  it("shows only the newest search answer when an older one arrives late", async () => {
    const only = (code: string) => ({ ...mockRoomList, items: mockRoomList.items.filter((r) => r.room_code === code) });
    vi.mocked(roomsApi.list).mockImplementation(async (params = {}) => {
      if (params.q === "H1-10") { await new Promise((r) => setTimeout(r, 400)); return mockRoomList; }   // slow, matches both
      if (params.q === "H1-101") return only("H1-101");
      return mockRoomList;
    });
    render(<RoomFinder />);
    const search = await screen.findByLabelText("Tên hoặc mã phòng");
    fireEvent.change(search, { target: { value: "H1-10" } });
    await new Promise((r) => setTimeout(r, 300));          // the slow request for "H1-10" is now in flight
    fireEvent.change(search, { target: { value: "H1-101" } });
    await waitFor(() => expect(roomsApi.list).toHaveBeenCalledWith(expect.objectContaining({ q: "H1-101" })));
    await new Promise((r) => setTimeout(r, 500));          // the slow answer has arrived by now
    expect(screen.queryByText(/H1-102/)).toBeNull();
    expect(screen.getAllByText(/H1-101/).length).toBeGreaterThan(0);
  });

  it("hiển thị lượt đặt của tôi và cho phép hủy đặt có xác nhận", async () => {
    vi.mocked(roomsApi.cancel).mockResolvedValue({
      ...mockMyBookings[0],
      status: "CANCELLED",
      can_cancel: false,
    });

    const dispatchSpy = vi.spyOn(window, "dispatchEvent");

    render(<ConfirmProvider><RoomFinder /></ConfirmProvider>);

    fireEvent.click(await screen.findByRole("tab", { name: "Lượt đặt của tôi" }));
    const myBookingsSection = await screen.findByTestId("my-bookings");
    await screen.findByTestId("booking-cancel-BK-12345");
    expect(myBookingsSection).toHaveTextContent("BK-12345");
    expect(myBookingsSection).toHaveTextContent("Đã xác nhận");

    const cancelBtn = screen.getByTestId("booking-cancel-BK-12345");
    fireEvent.click(cancelBtn);

    expect(await screen.findByRole("heading", { name: "Hủy lượt đặt này?" })).toBeInTheDocument();
    expect(roomsApi.cancel).not.toHaveBeenCalled();

    const confirmYesBtn = within(screen.getByRole("dialog")).getByRole("button", { name: "Hủy đặt" });
    fireEvent.click(confirmYesBtn);

    await waitFor(() => {
      expect(roomsApi.cancel).toHaveBeenCalledWith("booking-1");
    });
    expect(dispatchSpy).toHaveBeenCalledWith(expect.objectContaining({ type: "campus:notifications-changed" }));
  });
  it("offers free choices when the slot is taken and picking one asks for a new preview", async () => {
    // Business audit 2026-12-14, SVC-JRN-005 step 6: a conflict comes with other choices.
    vi.mocked(roomsApi.preview).mockResolvedValue({
      preview_id: "prev-x", can_confirm: false, problems: ["Khung giờ trùng với lịch đã có của phòng."], conflicts: [],
      expires_at: "2025-05-10T09:15:00+07:00", notice: "",
      summary: { room_id: "room-101", room_code: "H1-101", room_name: "Phòng học 101 H1", starts_at: "2025-05-10T09:00:00+07:00",
                 ends_at: "2025-05-10T11:00:00+07:00", purpose: "Họp nhóm", attendees: 1 },
      alternatives: [{ room_id: "room-102", room_code: "H1-102", room_name: "Phòng 102", building: "H1", date: "2025-05-10",
                       start: "09:00", end: "11:00", reason: "Phòng khác trống cùng khung giờ" }],
    });
    render(<RoomFinder />);
    fireEvent.click(await screen.findByTestId("room-book-H1-101"));
    fireEvent.change(screen.getByLabelText(/Mục đích sử dụng/), { target: { value: "Họp nhóm đồ án" } });
    fireEvent.click(screen.getByTestId("booking-preview-button"));
    const choice = await screen.findByRole("button", { name: "Chọn H1-102 · 09:00 – 11:00" });
    fireEvent.click(choice);
    await waitFor(() => expect(screen.queryByTestId("booking-alternatives")).toBeNull());
    // The new slot has not been checked, so there is nothing to confirm yet.
    expect(screen.queryByTestId("booking-confirm-button")).toBeNull();
    expect(screen.getByTestId("booking-preview-button")).toBeEnabled();
  });
});
