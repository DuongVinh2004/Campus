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
    // The line that stands out is the one Enter opens; one step down reaches the case.
    expect(options.map((o) => o.getAttribute("aria-selected"))).toEqual(["true", "false"]);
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

  it("opens what carries the typed name, by its label, its other names or a case number, before asking the assistant", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [ticket] } as never);
    const assign = vi.fn();
    vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, assign } as Location);
    render(<GlobalSearch scope="student" pages={[{ label: "Lịch học", href: "/schedule", also: "thời khóa biểu, lịch thi" }, { label: "Phòng học", href: "/rooms" }]}
      actions={[{ label: "Đặt phòng học", href: "/rooms" }]} inner={[{ label: "Tài khoản", href: "/admin?tab=accounts" }]} />);
    const input = screen.getByRole("combobox");
    const type = (value: string) => { fireEvent.focus(input); fireEvent.change(input, { target: { value } }); return screen.getAllByRole("option").map(option => option.textContent); };
    expect(type("dat phong")).toEqual(["Đặt phòng học", "Hỏi trợ lý: “dat phong”"]);
    fireEvent.submit(input.closest("form")!);
    expect(assign).toHaveBeenLastCalledWith("/rooms");
    expect(type("thoi khoa bieu")).toEqual(["Lịch họcthời khóa biểu", "Hỏi trợ lý: “thoi khoa bieu”"]);
    expect(type("tài khoản")).toEqual(["Tài khoản", "Hỏi trợ lý: “tài khoản”"]);
    await screen.findAllByRole("option"); // the cases have arrived by now
    expect(type("HS-2026-000001")[0]).toBe("HS-2026-000001 · Xin bảng điểmHỗ trợ thủ tục học vụ");
    expect(type("học phí bao nhiêu")).toEqual(["Hỏi trợ lý: “học phí bao nhiêu”"]);
    fireEvent.change(input, { target: { value: "" } });
    expect(screen.queryByText("Tài khoản")).toBeNull(); // parts inside a page are found by name, never listed unasked
  });

  it("closes on Tab and keeps its list out of the Tab order, so the keyboard goes on into the page", () => {
    render(<GlobalSearch pages={pages} scope="student" />);
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    expect(screen.getByRole("listbox")).toHaveAttribute("tabindex", "-1");
    fireEvent.keyDown(input, { key: "Tab" });
    expect(screen.queryByRole("listbox")).toBeNull();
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
