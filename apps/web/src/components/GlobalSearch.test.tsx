import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { GlobalSearch } from "./GlobalSearch";
import { staffApi, ticketsApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, OPS_ENABLED: true, ticketsApi: { ...actual.ticketsApi, mine: vi.fn() }, staffApi: { ...actual.staffApi, queue: vi.fn() } };
});

const ticket = { id: "t-1", code: "HS-2026-000001", title: "Xin bảng điểm", service_label: "Hỗ trợ thủ tục học vụ", owner_display: "Nguyễn Văn A", owner_code: "66IT001" };
const pages = [{ label: "Đặt phòng", href: "/rooms" }, { label: "Lịch học", href: "/schedule" }];
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("GlobalSearch", () => {
  it("suggests asking the assistant, matching pages and the student's own cases (accents ignored)", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [ticket] } as never);
    const assign = vi.fn();
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, assign } as Location);
    render(<GlobalSearch pages={pages} scope="student" />);
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    await waitFor(() => expect(ticketsApi.mine).toHaveBeenCalledTimes(1));
    fireEvent.change(input, { target: { value: "bang diem" } });
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["Hỏi trợ lý: “bang diem”", "HS-2026-000001 · Xin bảng điểmHỗ trợ thủ tục học vụ"]);
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.submit(input.closest("form")!);
    expect(assign).toHaveBeenCalledWith("/tickets?id=t-1");
    fireEvent.change(input, { target: { value: "phòng" } });
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toContain("Đặt phòng");
  });

  it("looks up the staff queue for officers and links to the staff console", async () => {
    vi.mocked(staffApi.queue).mockResolvedValue({ items: [ticket] } as never);
    render(<GlobalSearch pages={pages} scope="staff" />);
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    await waitFor(() => expect(staffApi.queue).toHaveBeenCalled());
    fireEvent.change(input, { target: { value: "66IT001" } });
    expect(await screen.findByText("HS-2026-000001 · Xin bảng điểm")).toBeTruthy();
  });

  it("keeps the plain ask-the-assistant form and focuses on Ctrl+K", () => {
    render(<GlobalSearch pages={pages} scope="none" />);
    const input = screen.getByRole("combobox") as HTMLInputElement;
    const form = input.closest("form")!;
    expect(form.getAttribute("action")).toBe("/chat");
    expect(input.name).toBe("q");
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(document.activeElement).toBe(input);
    expect(ticketsApi.mine).not.toHaveBeenCalled();
  });

  it("offers what the person starts most and the pages before anything is typed, each group named", () => {
    const assign = vi.fn();
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, assign } as Location);
    render(<GlobalSearch pages={[...pages, { label: "Trang ngoài", href: "https://huce.edu.vn", external: true }]} actions={[{ label: "Tạo hồ sơ mới", href: "/services" }]} scope="none" />);
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    expect(screen.getAllByRole("group").map(group => group.getAttribute("aria-label"))).toEqual(["Làm nhanh", "Đi tới"]);
    expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual(["Tạo hồ sơ mới", "Đặt phòng", "Lịch học"]);
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(input.getAttribute("aria-activedescendant")).toBe(screen.getAllByRole("option")[0].id);
    fireEvent.submit(input.closest("form")!);
    expect(assign).toHaveBeenCalledWith("/services");
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "lich" } }); // no accents typed: the matching letters still stand out
    expect(screen.getByText("Lịch", { selector: "mark" })).toBeTruthy();
  });

  it("does not repeat the service under a case that has the same name", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [{ ...ticket, title: "Giấy xác nhận", service_label: "Giấy xác nhận" }] } as never);
    render(<GlobalSearch pages={pages} scope="student" />);
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "giay" } });
    await waitFor(() => expect(screen.getAllByRole("option").at(-1)!.textContent).toBe("HS-2026-000001 · Giấy xác nhận"));
  });
});
