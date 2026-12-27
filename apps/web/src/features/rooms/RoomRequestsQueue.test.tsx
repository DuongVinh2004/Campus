import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, within } from "@testing-library/react";
import { RoomRequestsQueue } from "./RoomRequestsQueue";
import { roomsApi, type RoomRequest } from "@/lib/campus-ops-api";
import { ApiClientError } from "@/lib/api/client";
import { ShellActorContext } from "@/lib/shell-actor";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, roomsApi: { requests: vi.fn(), decide: vi.fn() } };
});

const request = (over: Partial<RoomRequest> = {}): RoomRequest => ({
  id: "b1", booking_id: "b1", code: "BK-261218-AB12", room_id: "r1", room_code: "H3-204", room_name: "Phòng 204",
  building: "H3", starts_at: "2026-12-18T06:00:00+00:00", ends_at: "2026-12-18T07:00:00+00:00", purpose: "Dạy bù",
  attendees: 40, status: "PENDING", created_at: "2026-12-15T00:00:00+00:00", cancelled_at: null, can_cancel: true,
  owner_display: "TS. Lê Minh Châu", conflicts: [], can_decide: true, ...over,
});

describe("RoomRequestsQueue", () => {
  beforeEach(() => vi.mocked(roomsApi.decide).mockResolvedValue(request({ status: "CONFIRMED" })));
  afterEach(() => { cleanup(); vi.clearAllMocks(); });

  it("shows nothing to people who may not approve", async () => {
    vi.mocked(roomsApi.requests).mockRejectedValue(new ApiClientError({ type: "about:blank", title: "Forbidden", status: 403 } as never));
    const { container } = render(<RoomRequestsQueue />);
    await waitFor(() => expect(roomsApi.requests).toHaveBeenCalled());
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("approves a request and asks a reason before rejecting", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValueOnce({ items: [request()] }).mockResolvedValue({ items: [] });
    render(<RoomRequestsQueue />);
    expect(await screen.findByText(/TS. Lê Minh Châu/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Từ chối BK-/ }));
    expect(screen.getByLabelText("Lý do từ chối")).toHaveAccessibleDescription(/Ít nhất 3 ký tự/);
    const send = screen.getByRole("button", { name: "Từ chối yêu cầu" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Lý do từ chối"), { target: { value: "Phòng đang sửa" } });
    fireEvent.click(send);
    await waitFor(() => expect(roomsApi.decide).toHaveBeenCalledWith("b1", "REJECT", "Phòng đang sửa"));
  });

  it("asks again in a floating card before approving, and does nothing when the person goes back", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValue({ items: [request()] });
    vi.mocked(roomsApi.decide).mockClear();
    render(<ConfirmProvider><RoomRequestsQueue /></ConfirmProvider>);
    fireEvent.click(await screen.findByTestId("room-request-approve-BK-261218-AB12"));
    expect(await screen.findByRole("heading", { name: "Duyệt yêu cầu này?" })).toBeInTheDocument();
    expect(screen.getByText("Phòng 204 (H3-204)")).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Quay lại" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Duyệt yêu cầu này?" })).toBeNull());
    expect(roomsApi.decide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("room-request-approve-BK-261218-AB12"));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Duyệt" }));
    await waitFor(() => expect(roomsApi.decide).toHaveBeenCalledWith("b1", "APPROVE", ""));
  });

  it("does not ask the API when the shell says the person may not approve", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValue({ items: [request()] });
    const { container } = render(
      <ShellActorContext.Provider value={{ loaded: true, roles: ["STUDENT"] }}><RoomRequestsQueue /></ShellActorContext.Provider>);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(roomsApi.requests).not.toHaveBeenCalled();
    expect(container).toBeEmptyDOMElement();
  });

  it("waits for the shell to know the roles, then loads for an officer", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValue({ items: [request()] });
    const { rerender } = render(
      <ShellActorContext.Provider value={{ loaded: false, roles: [] }}><RoomRequestsQueue /></ShellActorContext.Provider>);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(roomsApi.requests).not.toHaveBeenCalled();
    rerender(<ShellActorContext.Provider value={{ loaded: true, roles: ["SUPPORT_OFFICER"] }}><RoomRequestsQueue /></ShellActorContext.Provider>);
    expect(await screen.findByText(/TS. Lê Minh Châu/)).toBeInTheDocument();
    expect(roomsApi.requests).toHaveBeenCalledTimes(1);
  });

  // Audit N7: the page draws what sits below the queue only once the queue's height is known.
  it("is settled at once for a person who may not approve", async () => {
    const onSettled = vi.fn();
    render(<ShellActorContext.Provider value={{ loaded: true, roles: ["STUDENT"] }}><RoomRequestsQueue onSettled={onSettled} /></ShellActorContext.Provider>);
    await waitFor(() => expect(onSettled).toHaveBeenCalled());
  });

  it("is settled for an officer only once the first list came", async () => {
    let release: (value: { items: ReturnType<typeof request>[] }) => void = () => undefined;
    vi.mocked(roomsApi.requests).mockImplementation(() => new Promise((resolve) => { release = resolve; }));
    const onSettled = vi.fn();
    const { rerender } = render(
      <ShellActorContext.Provider value={{ loaded: false, roles: [] }}><RoomRequestsQueue onSettled={onSettled} /></ShellActorContext.Provider>);
    rerender(<ShellActorContext.Provider value={{ loaded: true, roles: ["SUPPORT_OFFICER"] }}><RoomRequestsQueue onSettled={onSettled} /></ShellActorContext.Provider>);
    await waitFor(() => expect(roomsApi.requests).toHaveBeenCalled());
    expect(onSettled).not.toHaveBeenCalled();
    release({ items: [request()] });
    expect(await screen.findByText(/TS. Lê Minh Châu/)).toBeInTheDocument();
    expect(onSettled).toHaveBeenCalled();
  });

  it("does not offer a decision on one's own request", async () => {
    vi.mocked(roomsApi.requests).mockResolvedValue({ items: [request({ can_decide: false })] });
    render(<RoomRequestsQueue />);
    expect(await screen.findByText(/cán bộ khác sẽ duyệt/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Duyệt/ })).toBeNull();
  });
});
