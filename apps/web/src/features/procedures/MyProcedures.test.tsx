import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ list: vi.fn() }));
vi.mock("../../lib/procedures-api", () => ({ proceduresApi: api }));
import { MyProcedures } from "./MyProcedures";

afterEach(cleanup);

const run = (id: string, state: string, extra: object = {}) => ({ id, procedure_id: "student-certificate", title: "Giấy xác nhận sinh viên", state,
  fields: {}, field_origin: {}, blocked: [], missing: [], row_version: 1, next_step: "", ticket: null, expires_at: "2026-12-26T00:00:00Z", ...extra });

describe("MyProcedures", () => {
  it("puts unfinished procedures first with a link to continue, and sent ones with their ticket code", async () => {
    api.list.mockResolvedValue({ items: [run("r1", "SUBMITTED", { ticket: { id: "t", code: "HS-2026-000213" } }), run("r2", "COLLECTING"), run("r3", "CANCELLED")] });
    render(<MyProcedures />);
    const items = await screen.findAllByRole("listitem");
    const state = (item: HTMLElement) => item.querySelector(".campus-pill")?.textContent;
    expect(items.map(state)).toEqual(["Đang điền", "Đã gửi", "Đã bỏ"]);
    // Ended runs are folded away until asked for.
    const ended = screen.getByText("1 thủ tục đã bỏ hoặc hết hạn").closest("details")!;
    expect(ended.open).toBe(false);
    expect(ended).toContainElement(items[2]);
    expect(screen.getByRole("link", { name: "Làm tiếp" }).getAttribute("href")).toBe("/services/procedures?run=r2");
    expect(items[1].textContent).toContain("HS-2026-000213");
    expect(screen.getByRole("link", { name: "Xem hồ sơ" }).getAttribute("href")).toBe("/tickets?id=t");
  });

  it("says where a sent case stands now, not that it was sent", async () => {
    api.list.mockResolvedValue({ items: ["CANCELLED", "NEED_INFO", "RESOLVED"].map(status => run(status, "SUBMITTED", { ticket: { id: status, code: status, status } })) });
    render(<MyProcedures />);
    const items = await screen.findAllByRole("listitem");
    expect(items.map(item => item.querySelector(".campus-pill")?.textContent)).toEqual(["Đã hủy", "Cần bổ sung thông tin", "Đã giải quyết"]);
  });

  it("does not offer to continue the procedure that is open on the page", async () => {
    api.list.mockResolvedValue({ items: [run("r2", "COLLECTING")] });
    render(<MyProcedures currentRunId="r2" />);
    await screen.findByText(/Đang điền/);
    expect(screen.queryByRole("link", { name: "Làm tiếp" })).toBeNull();
  });

  it("says so when there is none", async () => {
    api.list.mockResolvedValue({ items: [] });
    render(<MyProcedures />);
    expect(await screen.findByText("Bạn chưa bắt đầu thủ tục nào.")).toBeTruthy();
  });
});
