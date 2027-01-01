import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ApiClientError } from "@/lib/api/client";
import { refreshFeatures, resetFeaturesForTests } from "@/lib/features";
import { WeekSchedule } from "./WeekSchedule";
import { scheduleApi, ScheduleResponse } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return {
    ...actual,
    scheduleApi: {
      list: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
      remove: vi.fn(),
    },
  };
});

const mockList = vi.mocked(scheduleApi.list);
const mockCreate = vi.mocked(scheduleApi.create);
const mockUpdate = vi.mocked(scheduleApi.update);
const mockRemove = vi.mocked(scheduleApi.remove);

const mockScheduleData: ScheduleResponse = {
  items: [
    {
      id: "class-1",
      kind: "CLASS",
      course_code: "XD101",
      course_name: "Cơ học kết cấu",
      starts_at: "2025-05-12T07:30:00+07:00",
      ends_at: "2025-05-12T10:00:00+07:00",
      location_label: "P.301-H1",
      instructor_display_name: "TS. Nguyễn Văn A",
      note: "Học lý thuyết",
      source_system: "HUCE_SIS",
      editable: false,
    },
    {
      id: "exam-1",
      kind: "EXAM",
      course_code: "XD102",
      course_name: "Bê tông cốt thép",
      starts_at: "2025-05-14T13:30:00+07:00",
      ends_at: "2025-05-14T15:00:00+07:00",
      location_label: "P.402-A1",
      instructor_display_name: "",
      note: "Đem máy tính cầm tay",
      source_system: "HUCE_SIS",
      editable: false,
    },
    {
      id: "personal-1",
      kind: "PERSONAL",
      course_code: "",
      course_name: "Họp nhóm đồ án",
      starts_at: "2025-05-15T09:00:00+07:00",
      ends_at: "2025-05-15T11:00:00+07:00",
      location_label: "Thư viện H1",
      instructor_display_name: "",
      note: "Chuẩn bị bản vẽ",
      source_system: "CAMPUS_OPS",
      editable: true,
    },
  ],
  page: { next_cursor: null, has_more: false, limit: 50 },
  sources: ["LOCAL_SYNTHETIC"],
};

describe("WeekSchedule", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2025-05-14T05:00:00Z"));
    vi.clearAllMocks();
    mockList.mockResolvedValue(mockScheduleData);
    mockCreate.mockResolvedValue(mockScheduleData.items[2]);
    mockUpdate.mockResolvedValue(mockScheduleData.items[2]);
    mockRemove.mockResolvedValue({ id: "personal-1", deleted: true });
  });

  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("hiển thị lịch học, banner mô phỏng, bảng sắp tới và các nút điều hướng", async () => {
    render(<WeekSchedule />);

    expect(screen.getByRole("status")).toHaveTextContent("Đang tải lịch học…");

    await waitFor(() => {
      expect(screen.getByTestId("week-schedule")).toBeInTheDocument();
    });

    expect(
      screen.getByText("Dữ liệu trên trang này là mô phỏng, chưa nối với hệ thống của HUCE.")
    ).toBeInTheDocument();

    expect(screen.getByTestId("week-prev")).toBeInTheDocument();
    expect(screen.getByTestId("week-today")).toBeInTheDocument();
    expect(screen.getByTestId("week-next")).toBeInTheDocument();
    expect(screen.getByTestId("upcoming-panel")).toBeInTheDocument();

    expect(screen.getByTestId("schedule-event-class-1")).toHaveTextContent("Cơ học kết cấu");
    expect(screen.getByTestId("schedule-event-class-1")).toHaveTextContent("Buổi học");
    expect(screen.getByTestId("schedule-event-exam-1")).toHaveTextContent("Bê tông cốt thép");
    expect(screen.getByTestId("schedule-event-exam-1")).toHaveTextContent("Lịch thi");
    expect(screen.getByTestId("schedule-event-personal-1")).toHaveTextContent("Họp nhóm đồ án");
    expect(screen.getByTestId("schedule-event-personal-1")).toHaveTextContent("Cá nhân");
  });

  it("hiển thị trạng thái rỗng khi không có lịch học trong tuần", async () => {
    mockList.mockResolvedValue({
      items: [],
      page: { next_cursor: null, has_more: false, limit: 50 },
      sources: [],
    });

    render(<WeekSchedule />);

    await waitFor(() => {
      expect(screen.getByText("Tuần này không có lịch.")).toBeInTheDocument();
    });

    const emptySlots = screen.getAllByText("Không có lịch");
    expect(emptySlots.length).toBeGreaterThanOrEqual(7);
  });

  it("hết phiên thì dẫn tới trang đăng nhập, không mời thử lại", async () => {
    mockList.mockRejectedValueOnce(new ApiClientError({ type: "x", title: "Unauthorized", status: 401, detail: "A valid Bearer token is required.", code: "AUTHENTICATION_REQUIRED" }));
    render(<WeekSchedule />);
    const alert = await screen.findByRole("alert");
    expect(alert).not.toHaveTextContent("Bearer");
    expect(within(alert).getByRole("link")).toHaveAttribute("href", expect.stringContaining("/login?redirect="));
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  });

  it("hiển thị trạng thái lỗi và cho phép thử lại", async () => {
    mockList.mockRejectedValueOnce(new ApiClientError({ type: "x", title: "Lỗi", status: 503, detail: "Không thể kết nối máy chủ đào tạo", code: "UNAVAILABLE" }));

    render(<WeekSchedule />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Không thể kết nối máy chủ đào tạo");

    // What could not be read is not said to be empty.
    expect(screen.queryByText(/Chưa có lịch thi trong/)).toBeNull();
    expect(screen.queryByText(/Không có lịch nào khác/)).toBeNull();

    const retryBtn = screen.getByRole("button", { name: "Thử lại" });
    mockList.mockResolvedValueOnce(mockScheduleData);
    fireEvent.click(retryBtn);

    await waitFor(() => {
      expect(screen.getByTestId("schedule-event-class-1")).toBeInTheDocument();
    });
  });

  it("downloads the timetable as a calendar file from the week on screen, unless the administrator switched that off", async () => {
    vi.useRealTimers();
    render(<WeekSchedule />);
    const link = await screen.findByRole("link", { name: "Tải lịch" });
    const address = new URL(link.getAttribute("href")!, "http://campus.test");
    expect(address.pathname).toBe("/v1/students/me/schedule.ics");
    const [from, to] = ["from", "to"].map(name => new Date(address.searchParams.get(name)!));
    expect(from.getTime()).toBe(new Date(mockList.mock.calls[0][0]).getTime());
    expect(Math.round((to.getTime() - from.getTime()) / 86_400_000)).toBe(182);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ version: 1, features: { "schedule.ics": false }, agents: {} }), { status: 200, headers: { "Content-Type": "application/json" } })));
    await act(async () => { await refreshFeatures(); });
    expect(screen.queryByRole("link", { name: "Tải lịch" })).toBeNull();
    expect(screen.getByTestId("add-event-button")).toBeInTheDocument();
    vi.unstubAllGlobals();
    act(() => resetFeaturesForTests());
  });

  it("an account without a schedule (403) gets the reason, no retry and no add-event button", async () => {
    const denied = new ApiClientError({ type: "x", title: "Từ chối", status: 403, detail: "Lịch dành cho tài khoản sinh viên và giảng viên.", code: "FORBIDDEN" });
    mockList.mockRejectedValue(denied);
    render(<WeekSchedule />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Lịch dành cho tài khoản sinh viên và giảng viên.");
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    expect(screen.queryByTestId("add-event-button")).toBeNull();
    for (const id of ["week-prev", "week-today", "week-next"]) expect(screen.queryByTestId(id)).toBeNull(); // no empty week beside the reason
  });

  it("jumps to the week that contains the chosen date", async () => {
    mockList.mockResolvedValue({ items: [], page: { next_cursor: null, has_more: false, limit: 50 }, sources: [] });
    render(<WeekSchedule />);
    await screen.findByTestId("week-schedule");
    fireEvent.change(screen.getByLabelText("Đến ngày"), { target: { value: "2026-03-04" } });
    await waitFor(() => expect(mockList.mock.calls.some(([from, to]) =>
      String(from).startsWith("2026-03-02T00:00:00") && String(to).startsWith("2026-03-09T00:00:00"))).toBe(true));
    expect(screen.getByText("02/03 – 08/03/2026")).toBeInTheDocument();
  });

  it("asks before typed words are closed away, and closes an untouched form at once", async () => {
    render(<ConfirmProvider><WeekSchedule /></ConfirmProvider>);
    fireEvent.click(await screen.findByTestId("add-event-button"));
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("event-dialog")).toBeNull());
    fireEvent.click(screen.getByTestId("add-event-button"));
    fireEvent.change(screen.getByLabelText(/Tên sự kiện/), { target: { value: "Ôn tập" } });
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(await screen.findByRole("button", { name: "Viết tiếp" }));
    expect(screen.getByLabelText(/Tên sự kiện/)).toHaveValue("Ôn tập");
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(await screen.findByRole("button", { name: "Đóng, không lưu" }));
    await waitFor(() => expect(screen.queryByTestId("event-dialog")).toBeNull());
  });

  it("mở hộp thoại thêm sự kiện, kiểm tra giờ kết thúc > giờ bắt đầu và tạo thành công", async () => {
    const notifySpy = vi.spyOn(window, "dispatchEvent");
    render(<WeekSchedule />);

    await waitFor(() => {
      expect(screen.getByTestId("add-event-button")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("add-event-button"));

    const dialog = screen.getByTestId("event-dialog");
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveAttribute("role", "dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");

    const titleInput = screen.getByLabelText(/Tên sự kiện/);
    expect(titleInput).toHaveFocus();
    const startInput = screen.getByLabelText(/Giờ bắt đầu/);
    const endInput = screen.getByLabelText(/Giờ kết thúc/);

    fireEvent.change(titleInput, { target: { value: "Ôn tập kết cấu" } });
    fireEvent.change(startInput, { target: { value: "14:00" } });
    fireEvent.change(endInput, { target: { value: "10:00" } });

    expect(screen.getByText("Giờ kết thúc phải sau giờ bắt đầu.")).toBeInTheDocument();

    fireEvent.change(endInput, { target: { value: "16:00" } });
    expect(screen.queryByText("Giờ kết thúc phải sau giờ bắt đầu.")).not.toBeInTheDocument();

    const saveBtn = screen.getByTestId("event-save-button");
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(mockCreate).toHaveBeenCalledWith(
        expect.objectContaining({
          title: "Ôn tập kết cấu",
          starts_at: expect.stringContaining("T14:00:00+07:00"),
          ends_at: expect.stringContaining("T16:00:00+07:00"),
        })
      );
    });

    expect(notifySpy).toHaveBeenCalledWith(expect.objectContaining({ type: "campus:notifications-changed" }));
  });

  it("hỏi lại bằng thẻ nổi trước khi xóa sự kiện cá nhân", async () => {
    const notifySpy = vi.spyOn(window, "dispatchEvent");
    render(<ConfirmProvider><WeekSchedule /></ConfirmProvider>);

    await waitFor(() => {
      expect(screen.getByTestId("schedule-event-personal-1")).toBeInTheDocument();
    });

    // Edit and delete live in the entry's own details, next to everything else about it.
    fireEvent.click(screen.getByRole("button", { name: "Họp nhóm đồ án" }));
    const details = screen.getByTestId("event-detail");
    expect(details).toHaveTextContent("Thứ Năm, 15/05, 09:00 – 11:00");
    expect(details).toHaveTextContent("Chuẩn bị bản vẽ");
    fireEvent.click(within(details).getByRole("button", { name: "Xóa" }));

    expect(await screen.findByRole("heading", { name: "Xóa sự kiện này?" })).toBeInTheDocument();
    expect(mockRemove).not.toHaveBeenCalled();
    const confirmDeleteBtn = within(screen.getByRole("dialog")).getByRole("button", { name: "Xóa" });
    fireEvent.click(confirmDeleteBtn);

    await waitFor(() => {
      expect(mockRemove).toHaveBeenCalledWith("personal-1");
    });
    expect(notifySpy).toHaveBeenCalledWith(expect.objectContaining({ type: "campus:notifications-changed" }));
  });

  it("opens a school entry read-only: no edit or delete", async () => {
    render(<WeekSchedule />);
    fireEvent.click(await screen.findByRole("button", { name: "Bê tông cốt thép" }));
    const details = screen.getByTestId("event-detail");
    expect(details).toHaveTextContent("XD102");
    expect(details).toHaveTextContent("Đem máy tính cầm tay");
    expect(within(details).queryByRole("button", { name: "Xóa" })).toBeNull();
    expect(within(details).queryByRole("button", { name: "Sửa" })).toBeNull();
  });

  it("does not list an exam a second time under the other upcoming entries", async () => {
    render(<WeekSchedule />);
    const panel = await screen.findByTestId("upcoming-panel");
    expect(within(panel).getAllByRole("button", { name: /Bê tông cốt thép/ })).toHaveLength(1);
  });

  it("opens the form at once for /schedule?add=1, and drops it from the address", async () => {
    window.history.replaceState(null, "", "/schedule?add=1");
    render(<WeekSchedule />);
    expect(await screen.findByRole("dialog", { name: "Thêm sự kiện cá nhân" })).toBeInTheDocument();
    expect(window.location.search).not.toContain("add");
    window.history.replaceState(null, "", "/schedule");
  });

  it("moves by week with the arrow keys and T", async () => {
    render(<WeekSchedule />);
    await screen.findByRole("button", { name: "Bê tông cốt thép" });
    const week = () => screen.getByTestId("week-schedule").querySelector("[aria-live=polite]")!.textContent;
    expect(week()).toBe("12/05 – 18/05/2025");
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    await waitFor(() => expect(week()).toBe("19/05 – 25/05/2025"));
    fireEvent.keyDown(document.body, { key: "t" });
    await waitFor(() => expect(week()).toBe("12/05 – 18/05/2025"));
  });
});
