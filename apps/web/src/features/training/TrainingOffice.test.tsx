import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { TypedTextGuard } from "@/components/shared/unsaved";
import { TrainingOffice, type OfficeTab } from "./TrainingOffice";
import { fakeApi, gridWeek24, preview, section, term, year, type Routes } from "./test-api";
import { buildSteps } from "./overview";
import { FindingList } from "./shared";

// The timetable opens on the week of today: a fixed day before the term keeps it on week 24.
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-22T03:00:00Z") }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); window.history.replaceState(null, "", "/"); });

const base = (over: Routes = {}): Routes => ({
  "GET /v1/training/years": () => [year()],
  "GET /v1/training/years/y1/terms": () => [term()],
  "GET /v1/training/terms/t1/sections": () => [section()],
  "GET /v1/training/terms/t1/rounds": () => [],
  "GET /v1/training/terms/t1/holds": () => ({ items: [] }),
  "GET /v1/training/terms/t1/sync": () => ({ term_id: "t1", pending: {}, total: 0, errors: [] }),
  "GET /v1/training/departments": () => [{ code: "CNPM", name: "Bộ môn Công nghệ phần mềm" }],
  "GET /v1/training/terms/t1/days-off": () => ({ term_id: "t1", starts_on: "2027-01-11", ends_on: "2027-05-16", source: "Lịch nghiệp vụ",
    items: [{ date: "2027-01-13", name: "Ngày nghỉ thử", week: 24, weekday: 2 }] }),
  ...over,
});
const show = (tab: OfficeTab = "overview") => render(<ConfirmProvider><TrainingOffice initialTab={tab} /></ConfirmProvider>);
const dialog = () => screen.findByRole("dialog");

describe("TrainingOffice (Phòng Đào tạo)", () => {
  it("opens on the overview with the 14 steps, the deadlines and the simulated-data note", async () => {
    fakeApi(base());
    show();
    expect(await screen.findByText(/Tiến độ Học kỳ II/)).toBeInTheDocument();
    const progress = screen.getByRole("region", { name: "Tiến độ học kỳ" });
    // the steps to do, in order, then the ones this term does not need, folded away: 14 in all
    expect(within(progress).getAllByRole("listitem")).toHaveLength(14);
    expect(within(progress).getByText(/bước khác, học kỳ này chưa cần đến/)).toBeInTheDocument();
    expect(within(progress).getByText("Trình và duyệt kế hoạch năm học")).toBeInTheDocument();
    expect(within(progress).getByText(/Ít nhất 6 tuần trước năm học\. Căn cứ: Điều 6\.5\./)).toBeInTheDocument();
    expect(screen.getByTestId("simulated-note")).toHaveTextContent("là mô phỏng, chưa nối với hệ thống của HUCE");
    expect(screen.getAllByRole("tab")).toHaveLength(9);
    expect(await screen.findByText("Sinh viên và giảng viên có lịch cá nhân sau khi chốt danh sách lớp.")).toBeInTheDocument();
  });

  it("goes from the next step to its tab, keeps the tab in the address and moves between tabs with the arrow keys", async () => {
    fakeApi(base());
    show();
    // the plan is late (due 22/06/2026): it is the next step and its button opens the year tab
    const next = (await screen.findByText("Trình và duyệt kế hoạch năm học")).closest("li")!;
    expect(next).toHaveTextContent("Trễ hạn 22/06/2026");
    fireEvent.click(within(next).getByRole("button", { name: "Làm bước này" }));
    expect(screen.getByRole("tab", { name: "Năm học" })).toHaveAttribute("aria-selected", "true");
    expect(window.location.search).toBe("?tab=year");
    fireEvent.keyDown(screen.getByRole("tab", { name: "Năm học" }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Chương trình" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Chương trình" })).toHaveAttribute("aria-selected", "true");
  });

  it("opens the year and the term a notification names, and the usual ones when they are gone", async () => {
    const first = [term(), term({ id: "t0", code: "HK1", name: "Học kỳ I", status: "FINALIZED" })];
    const routes = base({
      "GET /v1/training/years": () => [year({ terms: first }), year({ id: "y2", code: "2027-2028", name: "Kế hoạch năm học 2027–2028", terms: [term({ id: "t9", year_id: "y2" })] })],
      "GET /v1/training/years/y1/terms": () => first,
      "GET /v1/training/years/y2/terms": () => [term({ id: "t9", year_id: "y2" })],
      "GET /v1/training/withdrawals.*": () => [], "GET /v1/training/terms/t./wishes": () => [],
    });
    window.history.replaceState(null, "", "/training?tab=queues&year=y1&term=t0");
    fakeApi(routes);
    show();
    await waitFor(() => expect(screen.getByLabelText("Học kỳ")).toHaveValue("t0"));
    expect(screen.getByLabelText("Năm học")).toHaveValue("y1");
    cleanup(); vi.restoreAllMocks();
    window.history.replaceState(null, "", "/training?tab=queues&year=gone&term=gone");
    fakeApi(routes);
    show();
    await waitFor(() => expect(screen.getByLabelText("Học kỳ")).toHaveValue("t9"));
  });

  it("says the page is not for this account when the API refuses", async () => {
    fakeApi({ "GET /v1/training/years": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "Không có quyền." } }) });
    show();
    expect(await screen.findByText(/Trang này dành cho Phòng Đào tạo/)).toBeInTheDocument();
  });

  it("does not say there is no school year when the list could not be read", async () => {
    let down = true;
    fakeApi(base({ "GET /v1/training/years": () => (down ? { status: 500, body: { status: 500 } } : [year()]) }));
    show();
    expect(await screen.findByText("Máy chủ gặp lỗi. Hãy thử lại sau ít phút.")).toBeInTheDocument();
    expect(screen.queryByText("Chưa có năm học")).toBeNull();
    expect(screen.queryByLabelText("Năm học")).toBeNull();
    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText(/Tiến độ Học kỳ II/)).toBeInTheDocument();
  });

  it("shows an empty state when there is no school year yet", async () => {
    fakeApi({ "GET /v1/training/years": () => [] });
    show();
    expect(await screen.findByRole("heading", { name: "Chưa có học kỳ" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Tạo năm học" }));
    expect(await screen.findByRole("form", { name: "Năm học" })).toBeInTheDocument();
  });

  it("submits the year plan: preview, confirm card with the effects, then the confirmation with an Idempotency-Key", async () => {
    const api = fakeApi(base({
      "POST /v1/training/years/y1:submit": () => preview({ preview_id: "pv-sub", effects: ["Trình kế hoạch năm học 2026-2027 lên Ban Giám hiệu.", "Gửi thông báo tới 1 tài khoản Ban Giám hiệu."],
        findings: [{ code: "YEAR_PLAN_LATE", level: "WARN", message: "Trình muộn.", basis: "QĐ 1486 Điều 6.5" }] }),
      "POST /v1/training/previews/pv-sub:confirm": () => ({ id: "y1", action: "year.submit", warnings: [], replayed: false }),
    }));
    show("year");
    fireEvent.click(await screen.findByRole("button", { name: "Trình Ban Giám hiệu" }));
    const card = await dialog();
    expect(within(card).getByText("Trình Ban Giám hiệu duyệt kế hoạch năm học?")).toBeInTheDocument();
    expect(within(card).getByText(/Gửi thông báo tới 1 tài khoản Ban Giám hiệu/)).toBeInTheDocument();
    expect(within(card).getByText(/Kế hoạch năm học trễ hạn: Trình muộn\./)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Quay lại" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.writes().map(c => c.path)).toEqual(["/v1/training/years/y1:submit"]);

    fireEvent.click(screen.getByRole("button", { name: "Trình Ban Giám hiệu" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Trình duyệt" }));
    await waitFor(() => expect(api.writes()).toHaveLength(3));
    const [, , confirm] = api.writes();
    expect(confirm).toMatchObject({ method: "POST", path: "/v1/training/previews/pv-sub:confirm", body: undefined });
    expect(confirm.headers["Idempotency-Key"]).toMatch(/.{8,}/);
  });

  it("keeps publishing closed until the board approved the year plan", async () => {
    fakeApi(base());
    show("publish");
    expect(await screen.findByText(/chưa được Ban Giám hiệu duyệt/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Công bố thời khóa biểu" })).toBeNull();
  });

  it("says that a term without classes has nothing to publish, and leads to opening them", async () => {
    fakeApi(base({ "GET /v1/training/years": () => [year({ status: "APPROVED" })], "GET /v1/training/terms/t1/sections": () => [] }));
    show("publish");
    expect(await screen.findByText(/chưa mở lớp học phần nào/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Công bố thời khóa biểu" })).toBeNull();
    expect(screen.getByRole("button", { name: "Mở lớp học phần" })).toBeInTheDocument();
  });

  it("stops before the confirm card when the preview has a BLOCK finding and shows it with its clause", async () => {
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "POST /v1/training/terms/t1:publish": () => preview({ can_confirm: false, findings: [
        { code: "TIMETABLE_LATE", level: "WARN", message: "Công bố muộn.", basis: "QĐ 1486 Điều 6.6" },
        { code: "ROOM_CLASH", level: "BLOCK", message: "Phòng H3-204 có hai lớp cùng giờ.", basis: "Không có căn cứ" }] }),
    }));
    show("publish");
    fireEvent.click(await screen.findByRole("button", { name: "Công bố thời khóa biểu" }));
    expect(await screen.findByText(/còn vướng quy định/)).toBeInTheDocument();
    const items = within(screen.getByRole("region", { name: "Kết quả kiểm theo quy chế" })).getAllByRole("listitem");
    expect(items.map(li => li.getAttribute("data-level"))).toEqual(["BLOCK", "WARN"]);
    expect(items[0]).toHaveTextContent("Trùng phòng");
    expect(items[0]).toHaveTextContent("Phải sửa");
    expect(items[0]).toHaveTextContent("Phòng H3-204 có hai lớp cùng giờ.");
    expect(items[0]).toHaveTextContent("Căn cứ: Không có căn cứ");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.writes().map(c => c.path)).toEqual(["/v1/training/terms/t1:publish"]);
  });

  it("publishes with a confirm card that lists how many sections open", async () => {
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "POST /v1/training/terms/t1:publish": () => preview({ preview_id: "pv-pub", effects: ["Công bố thời khóa biểu Học kỳ II: 42 lớp học phần mở cho sinh viên xem và đăng ký."] }),
      "POST /v1/training/previews/pv-pub:confirm": () => ({ id: "t1" }),
    }));
    show("publish");
    fireEvent.click(await screen.findByRole("button", { name: "Công bố thời khóa biểu" }));
    const card = await dialog();
    expect(within(card).getByText(/42 lớp học phần mở/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Công bố" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/terms/t1:publish", "/v1/training/previews/pv-pub:confirm"]));
  });

  it("draws the week grid on the periods the API sends, with the cell findings, the days off and a side panel", async () => {
    fakeApi(base({
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({
        findings: [{ code: "SECTION_UNASSIGNED", level: "WARN", message: "Lớp IT3090-01 chưa có giảng viên.", basis: "QĐ 1486 Điều 8.3", ref: "s1" }],
      }, { findings: [{ code: "ROOM_TOO_SMALL", level: "BLOCK", message: "Phòng H3-204 nhỏ hơn sĩ số.", basis: "TCVN 4601", ref: "m1" },
        { code: "SECTION_UNASSIGNED", level: "WARN", message: "Lớp IT3090-01 chưa có giảng viên.", basis: "QĐ 1486 Điều 8.3", ref: "s1" }] }),
      "GET /v1/training/rooms/free.*": () => ({ items: [{ room_code: "H3-301", capacity: 80, kind: "lecture", free: true, busy_weeks: [] },
        { room_code: "H3-204", capacity: 60, kind: "lecture", free: false, busy_weeks: [24, 25] }] }),
    }));
    show("timetable");
    const grid = await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24 theo phòng H3-204/ });
    expect(within(grid).getAllByRole("rowheader")).toHaveLength(15);
    expect(within(grid).getByText("08:30 – 09:10")).toBeInTheDocument();
    // the term's day off of this week (from the days-off API) is written in the column header
    expect(await within(grid).findByText("Nghỉ: Ngày nghỉ thử")).toBeInTheDocument();
    const cell = screen.getByTestId("cell-0-1");
    expect(cell).toHaveAttribute("data-level", "BLOCK");
    // the block is drawn once over its three periods; each cell it covers still names it
    expect(cell).toHaveTextContent("IT3090-01");
    expect(screen.getByTestId("cell-0-3")).toBeEmptyDOMElement();
    expect(screen.getByTestId("cell-0-3")).toHaveAccessibleName(/IT3090-01/);
    expect(within(cell).getByText("Phòng không đủ chỗ")).toHaveAttribute("title", expect.stringContaining("TCVN 4601"));
    // the finding that is both on the cell and in the term list is shown once
    expect(within(cell).getAllByText("Chưa có giảng viên")).toHaveLength(1);
    fireEvent.click(cell);
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    expect(within(panel).getByText(/Phòng H3-204 nhỏ hơn sĩ số/)).toBeInTheDocument();
    expect(within(panel).getByText(/Căn cứ: TCVN 4601/)).toBeInTheDocument();
    // an empty cell offers a new meeting with room suggestions of the right size, for the weeks picked
    fireEvent.click(screen.getByTestId("cell-2-7"));
    fireEvent.change(await within(panel).findByRole("combobox", { name: "Lớp học phần" }), { target: { value: "s1" } });
    fireEvent.click(within(panel).getByRole("checkbox", { name: "26" }));
    fireEvent.click(within(panel).getByRole("button", { name: "Gợi ý phòng trống" }));
    expect(await within(panel).findByText("Trống mọi tuần đã chọn")).toBeInTheDocument();
    expect(within(panel).getByText("Bận tuần 24–25")).toBeInTheDocument();
    const call = vi.mocked(globalThis.fetch).mock.calls.map(([u]) => String(u)).find(u => u.includes("/rooms/free"))!;
    expect(call).toContain("weekday=2");
    expect(call).toContain("from=7");
    expect(call).toContain("capacity=60");
    const weeks = new URL(call, "http://x").searchParams.get("weeks")!.split(",").map(Number);
    expect(weeks).not.toContain(24); // Wednesday of week 24 is a day off (ON_DAY_OFF), so the week is left out
    expect(weeks).toContain(25);
    expect(weeks).not.toContain(26);
  });

  it("says so when the grid response has no periods instead of using a client table", async () => {
    fakeApi(base({ "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({ periods: [], groups: [] }) }));
    show("timetable");
    expect(await screen.findByText(/chưa có bộ tiết/)).toBeInTheDocument();
  });

  it("finalizes: the confirm card shows the preview counts, then the outbox result and the sync status", async () => {
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "GET /v1/training/years/y1/terms": () => [term({ status: "PUBLISHED" })],
      "POST /v1/training/terms/t1:finalize": () => preview({ preview_id: "pv-fin", action: "term.finalize", effects: [
        "Chốt danh sách lớp Học kỳ II: 42 lớp học phần. Sau đó chỉ đổi được từng buổi (Điều 6.6).",
        "Mỗi người nhận một thông báo: 1200 sinh viên, 60 giảng viên."], findings: [{ code: "SECTION_UNASSIGNED", level: "WARN", message: "Lớp chưa có giảng viên.", basis: "Điều 8.3" }] }),
      "POST /v1/training/previews/pv-fin:confirm": () => ({ id: "t1", action: "term.finalize", outbox: { materialized: 1, notified: 3, retry: 0 } }),
      "GET /v1/training/terms/t1/sync": () => ({ term_id: "t1", pending: { LEARNING_SYNC: 2 }, total: 2, errors: ["Lớp học liệu chưa tạo được"] }),
    }));
    show("publish");
    const button = await screen.findByRole("button", { name: "Chốt danh sách lớp" });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    const card = await dialog();
    expect(within(card).getByText(/42 lớp học phần/)).toBeInTheDocument();
    expect(within(card).getByText(/1200 sinh viên, 60 giảng viên/)).toBeInTheDocument();
    expect(within(card).getByText(/Chưa có giảng viên: Lớp chưa có giảng viên\./)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Chốt danh sách" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/terms/t1:finalize", "/v1/training/previews/pv-fin:confirm"]));
    expect(api.writes()[1].headers["Idempotency-Key"]).toMatch(/.{8,}/);
    expect(await screen.findByTestId("outbox-result")).toHaveTextContent("Đã chốt danh sách lớp. Đã cập nhật 1 lịch và gửi 3 thông báo.");
    expect(await screen.findByTestId("sync-state")).toHaveTextContent("Còn 2 việc đang chờ gửi: 2 lớp trong Học liệu.");
    expect(screen.getByText(/Lỗi gần nhất: Lớp học liệu chưa tạo được/)).toBeInTheDocument();
  });

  it("tells when the outbox was deferred to the background job", async () => {
    fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "GET /v1/training/years/y1/terms": () => [term({ status: "PUBLISHED" })],
      "POST /v1/training/terms/t1:finalize": () => preview({ preview_id: "pv-fin" }),
      "POST /v1/training/previews/pv-fin:confirm": () => ({ id: "t1", action: "term.finalize", outbox: { deferred: true } }),
    }));
    show("publish");
    fireEvent.click(await screen.findByRole("button", { name: "Chốt danh sách lớp" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Chốt danh sách" }));
    expect(await screen.findByTestId("outbox-result")).toHaveTextContent("đang được gửi ở nền");
  });

  it("changes a meeting of a finalized term: weeks, room and a reason of 8+ characters, preview then confirm", async () => {
    const finalized = term({ status: "FINALIZED" });
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [finalized] })],
      "GET /v1/training/years/y1/terms": () => [finalized],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({}, { findings: [] }),
      "GET /v1/training/rooms/free.*": () => ({ items: [{ room_code: "H3-301", capacity: 80, kind: "lecture", free: true, busy_weeks: [] }] }),
      "POST /v1/training/meetings/m1/changes": () => preview({ preview_id: "pv-ch", action: "meeting.change",
        effects: ["Tuần 24: 11/01 06:30–09:10 phòng H3-204 → 11/01 06:30–09:10 phòng H3-301", "Báo cho 58 người."] }),
      "POST /v1/training/previews/pv-ch:confirm": () => ({ id: "m1", action: "meeting.change", outbox: { materialized: 1, notified: 1, retry: 1 } }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    fireEvent.click(screen.getByTestId("cell-0-1"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Điều chỉnh buổi" }));
    const form = within(panel).getByRole("form", { name: "Điều chỉnh buổi" });
    // the week of the grid is preselected; the meeting runs in weeks 24-26
    expect(within(form).getByRole("checkbox", { name: "24" })).toBeChecked();
    expect(within(form).getByRole("checkbox", { name: "25" })).not.toBeChecked();
    fireEvent.click(within(form).getByRole("checkbox", { name: "25" }));
    const submit = within(form).getByRole("button", { name: "Điều chỉnh buổi" });
    // nothing is sent while the reason is missing or too short; the form says so
    fireEvent.click(submit);
    expect(within(form).getByRole("alert")).toHaveTextContent("Cần điền: Lý do (ít nhất 8 ký tự).");
    fireEvent.click(within(form).getByRole("button", { name: "Gợi ý phòng trống" }));
    fireEvent.click(await within(form).findByRole("radio", { name: /H3-301/ }));
    fireEvent.change(within(form).getByRole("textbox", { name: /Lý do/ }), { target: { value: "ngắn" } });
    fireEvent.click(submit);
    expect(within(form).getByRole("alert")).toHaveTextContent("Còn ngắn: Lý do (ít nhất 8 ký tự).");
    expect(api.writes()).toHaveLength(0);
    fireEvent.change(within(form).getByRole("textbox", { name: /Lý do/ }), { target: { value: "Phòng H3-204 sửa máy chiếu" } });
    fireEvent.click(submit);
    const card = await dialog();
    expect(within(card).getByText(/phòng H3-301/)).toBeInTheDocument();
    expect(within(card).getByText(/Báo cho 58 người/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Điều chỉnh buổi" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/meetings/m1/changes", "/v1/training/previews/pv-ch:confirm"]));
    expect(api.writes()[0].body).toEqual({ weeks: [24, 25], room_code: "H3-301", reason: "Phòng H3-204 sửa máy chiếu" });
    expect(api.writes()[1].headers["Idempotency-Key"]).toMatch(/.{8,}/);
    expect(await screen.findByTestId("outbox-result")).toHaveTextContent("1 việc chưa gửi được, hệ thống sẽ tự thử lại");
    const free = api.calls.find(c => c.path.includes("/rooms/free"))!.path;
    expect(new URL(free, "http://x").searchParams.get("weeks")).toBe("24,25");
    // the grid reloads after the change; the note must still be there once it is back
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    expect(screen.getByTestId("outbox-result")).toHaveTextContent("Đã điều chỉnh buổi học");
  });

  it("keeps a cancelled session on the grid and opens its form on restoring it", async () => {
    const finalized = term({ status: "FINALIZED" });
    fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [finalized] })],
      "GET /v1/training/years/y1/terms": () => [finalized],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({}, { findings: [], cancelled: true, cancel_reason: "Giảng viên đi công tác" }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    expect(screen.getByTestId("cell-0-1")).toHaveTextContent("Nghỉ (đã hủy)");
    fireEvent.click(screen.getByTestId("cell-0-1"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    expect(panel).toHaveTextContent("Lý do: Giảng viên đi công tác");
    fireEvent.click(await within(panel).findByRole("button", { name: "Điều chỉnh buổi" }));
    expect(within(panel).getByRole("radio", { name: "Khôi phục buổi đã hủy" })).toBeChecked();
    // Changing the time instead: the last period is offered by when it ends.
    fireEvent.click(within(panel).getByRole("radio", { name: "Đổi phòng hoặc giờ" }));
    expect(within(within(panel).getByRole("combobox", { name: /^Đến/ })).getAllByRole("option")[0]).toHaveTextContent(/, hết \d\d:\d\d/);
  });

  it("cancels one session of a finalized term with cancel=true and no room or time", async () => {
    const finalized = term({ status: "FINALIZED" });
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [finalized] })],
      "GET /v1/training/years/y1/terms": () => [finalized],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24(),
      "POST /v1/training/meetings/m1/changes": () => ({ status: 409, body: { status: 409, code: "OCCURRENCE_PAST", detail: "Buổi tuần 24 đã diễn ra." } }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    fireEvent.click(screen.getByTestId("cell-0-1"));
    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh buổi" }));
    const form = screen.getByRole("form", { name: "Điều chỉnh buổi" });
    fireEvent.click(within(form).getByRole("radio", { name: "Hủy buổi" }));
    fireEvent.change(within(form).getByRole("textbox", { name: /Lý do/ }), { target: { value: "Giảng viên đi công tác" } });
    fireEvent.click(within(form).getByRole("button", { name: "Hủy buổi" }));
    expect(await screen.findByText("Buổi tuần 24 đã diễn ra.")).toBeInTheDocument();
    expect(api.writes()[0].body).toEqual({ weeks: [24], cancel: true, reason: "Giảng viên đi công tác" });
  });

  it("calls off a make-up session under the week it counts for, and offers no other change of it", async () => {
    const finalized = term({ status: "FINALIZED" });
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [finalized] })],
      "GET /v1/training/years/y1/terms": () => [finalized],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({}, { made_up: true, planned_week: 22 }),
      "POST /v1/training/meetings/m1/changes": () => ({ status: 409, body: { status: 409, code: "OCCURRENCE_PAST", detail: "Buổi tuần 22 đã diễn ra." } }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    fireEvent.click(screen.getByTestId("cell-0-1"));
    expect(await screen.findByText(/bù cho buổi nghỉ của tuần 22/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Điều chỉnh buổi" })).toBeNull();
    expect(screen.queryByText("Các tuần")).toBeNull(); // it is held once, not in the weeks of the class
    fireEvent.click(screen.getByRole("button", { name: "Hủy buổi bù" })); // its own page is switched off here
    const form = screen.getByRole("form", { name: "Điều chỉnh buổi" });
    expect(within(form).queryByRole("radio", { name: /Đổi phòng/ })).toBeNull();
    fireEvent.change(within(form).getByRole("textbox", { name: /Lý do/ }), { target: { value: "Phòng đang sửa chữa" } });
    fireEvent.click(within(form).getByRole("button", { name: "Hủy buổi" }));
    expect(await screen.findByText("Buổi tuần 22 đã diễn ra.")).toBeInTheDocument();
    expect(api.writes()[0].body).toEqual({ weeks: [22], cancel: true, reason: "Phòng đang sửa chữa" });
  });

  it("creates a second school year from the year select and selects it afterwards", async () => {
    let created = false;
    const api = fakeApi(base({
      "GET /v1/training/years": () => created ? [year(), year({ id: "y2", code: "2027-2028", name: "Kế hoạch 2027–2028", terms: [] })] : [year()],
      "GET /v1/training/years/y2/terms": () => [],
      "POST /v1/training/years": () => preview({ preview_id: "pv-y2" }),
      "POST /v1/training/previews/pv-y2:confirm": () => { created = true; return { id: "y2", action: "year.create" }; },
    }));
    show("overview");
    const select = await screen.findByRole("combobox", { name: "Năm học" });
    await screen.findByRole("option", { name: /2026–2027/ });
    fireEvent.change(select, { target: { value: "__new__" } });
    // the year tab opens with the empty create form, not the edit form of 2026-2027
    const form = await screen.findByRole("form", { name: "Năm học" });
    expect(screen.getByRole("heading", { name: "Tạo năm học" })).toBeInTheDocument();
    expect(within(form).getByLabelText("Mã năm học")).toHaveValue("");
    fireEvent.change(within(form).getByLabelText("Mã năm học"), { target: { value: "2027-2028" } });
    // The usual name and the first day follow from what was typed, and both can still be changed.
    expect(within(form).getByLabelText("Tên")).toHaveValue("Kế hoạch năm học 2027–2028");
    fireEvent.change(within(form).getByLabelText("Tên"), { target: { value: "Kế hoạch 2027–2028" } });
    fireEvent.change(within(form).getByLabelText("Thứ Hai của tuần 1"), { target: { value: "2027-08-02" } });
    expect(within(form).getByLabelText(/Ngày bắt đầu năm học/)).toHaveValue("2027-08-02");
    fireEvent.click(within(form).getByRole("button", { name: "Tạo năm học" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Tạo năm học" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/years", "/v1/training/previews/pv-y2:confirm"]));
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Năm học" })).toHaveValue("y2"));
    expect(await screen.findByRole("heading", { name: "Kế hoạch 2027–2028" })).toBeInTheDocument();
  });

  it("takes a year code typed with the dash the page itself writes", async () => {
    fakeApi(base({ "GET /v1/training/years": () => [] }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Tạo năm học" }));
    const form = await screen.findByRole("form", { name: "Năm học" });
    fireEvent.change(within(form).getByLabelText("Mã năm học"), { target: { value: "2027–2028" } });
    expect(within(form).getByLabelText("Mã năm học")).toHaveValue("2027-2028");
    expect(within(form).getByLabelText("Tên")).toHaveValue("Kế hoạch năm học 2027–2028");
  });

  it("names the period set instead of its code in the term table", async () => {
    fakeApi(base());
    show("year");
    expect(await screen.findByRole("cell", { name: "15 tiết mỗi ngày" })).toBeInTheDocument();
    expect(screen.queryByRole("cell", { name: "HUCE_15" })).toBeNull();
  });

  it("shows the days off from the calendar API in the week strip of the year tab", async () => {
    fakeApi(base());
    show("year");
    const strip = await screen.findByTestId("week-strip");
    await waitFor(() => expect(within(strip).getAllByText(", 1 ngày nghỉ").length).toBeGreaterThan(0));
    expect(await screen.findByText(/Ngày nghỉ thử/)).toBeInTheDocument();
  });

  it("asks before enrolling a whole administrative class into a section", async () => {
    const api = fakeApi(base({
      "POST /v1/training/sections/s1/enrol-class": () => preview({ preview_id: "pv-ec", effects: ["Ghi danh 58 sinh viên lớp 71KHMT1 vào lớp IT3090-01 · IT3090."] }),
      "POST /v1/training/previews/pv-ec:confirm": () => ({ id: "s1", action: "section.enrol_class", enrolled: 58 }),
    }));
    show("sections");
    fireEvent.click(await screen.findByRole("button", { name: "Ghi danh lớp vào IT3090-01" }));
    const form = screen.getByRole("form", { name: "Ghi danh vào IT3090-01" });
    fireEvent.change(within(form).getByRole("textbox", { name: "Mã lớp sinh viên" }), { target: { value: "71khmt1" } });
    fireEvent.click(within(form).getByRole("button", { name: "Ghi danh" }));
    const card = await dialog();
    expect(within(card).getByText(/Ghi danh 58 sinh viên/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Ghi danh" }));
    await waitFor(() => expect(api.writes()[1]).toMatchObject({ path: "/v1/training/previews/pv-ec:confirm" }));
    expect(api.writes()[0].body).toEqual({ class_code: "71KHMT1" });
  });

  it("opens a round with a confirm card naming the students to notify", async () => {
    const round = { id: "r1", term_id: "t1", kind: "ENROL", planned_from: "2026-11-23", planned_to: "2026-12-13", opened_at: null, closed_at: null, notice: {} };
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "GET /v1/training/terms/t1/rounds": () => [round],
      "POST /v1/training/rounds/r1:open": () => preview({ preview_id: "pv-o", effects: ["Mở đợt đăng ký môn học của Học kỳ II.", "Gửi thông báo tới 30 sinh viên."] }),
      "POST /v1/training/previews/pv-o:confirm": () => ({ id: "r1" }),
    }));
    show("rounds");
    fireEvent.click(await screen.findByRole("button", { name: "Mở đợt" }));
    const card = await dialog();
    expect(within(card).getByText(/Gửi thông báo tới 30 sinh viên/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Mở đợt" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-o:confirm"));
  });

  it("stops registration for a pasted list of students, and lets one of them register again", async () => {
    const held = { id: "h1", student_code: "SV0001", display_name: "Nguyễn Minh An", class_code: "71KHMT1", note: "Nợ học phí HK1, liên hệ phòng 201", created_at: "2026-12-20T03:00:00+00:00" };
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "GET /v1/training/terms/t1/holds": () => ({ items: [held] }),
      "POST /v1/training/terms/t1/holds": () => preview({ preview_id: "pv-h", effects: ["Dừng đăng ký học tập Học kỳ II của 2 sinh viên (Điều 19.4)."] }),
      "DELETE /v1/training/holds/h1": () => preview({ preview_id: "pv-l" }),
      "POST /v1/training/previews/pv-[hl]:confirm": () => ({ id: "t1" }),
    }));
    show("rounds");
    expect(await screen.findByText("Nguyễn Minh An (SV0001)")).toBeInTheDocument();
    expect(screen.getByText(/không được đăng ký học tập ở học kỳ tiếp theo \(QĐ 1486 Điều 19\.4\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Nhập danh sách" }));
    const form = screen.getByRole("form", { name: "Nhập danh sách dừng đăng ký" });
    fireEvent.change(within(form).getByLabelText(/Mã sinh viên/), { target: { value: "SV0002\nSV0003, SV0002" } });
    fireEvent.change(within(form).getByLabelText(/Lời nhắn/), { target: { value: "Nợ học phí HK1, liên hệ phòng 201" } });
    fireEvent.click(within(form).getByRole("button", { name: "Dừng đăng ký" }));
    const card = await dialog();
    expect(within(card).getByText(/của 2 sinh viên/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Dừng đăng ký" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-h:confirm"));
    expect(api.writes()[0].body).toEqual({ student_codes: ["SV0002", "SV0003"], note: "Nợ học phí HK1, liên hệ phòng 201" });
    fireEvent.click(await screen.findByRole("button", { name: "Cho đăng ký lại SV0001" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Cho đăng ký lại" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-l:confirm"));
  });

  it("reopens a round that was closed by mistake", async () => {
    const round = { id: "r1", term_id: "t1", kind: "ENROL", planned_from: "2026-11-23", planned_to: "2026-12-31", opened_at: "2026-11-23T00:00:00+00:00", closed_at: "2026-12-01T00:00:00+00:00", notice: {} };
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "GET /v1/training/terms/t1/rounds": () => [round],
      "POST /v1/training/rounds/r1:open": () => preview({ preview_id: "pv-o", effects: [] }),
      "POST /v1/training/previews/pv-o:confirm": () => ({ id: "r1" }),
    }));
    show("rounds");
    fireEvent.click(await screen.findByRole("button", { name: "Mở lại đợt" }));
    const card = await dialog();
    expect(within(card).getByRole("heading", { name: /Mở lại đợt/ })).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Mở lại đợt" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-o:confirm"));
  });

  it("corrects or drops a planned round while the year plan is a draft, and leaves an opened one alone", async () => {
    const planned = { id: "r1", term_id: "t1", kind: "WITHDRAW", planned_from: "2026-11-23", planned_to: "2026-12-13", opened_at: null, closed_at: null, notice: { text: "Nhắn cũ", min_credits_after: 3 } };
    const opened = { ...planned, id: "r2", kind: "ENROL", opened_at: "2026-10-01T00:00:00+00:00", closed_at: "2026-10-20T00:00:00+00:00", notice: {} };
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "DRAFT" })],
      "GET /v1/training/terms/t1/rounds": () => [planned, opened],
      "PUT /v1/training/rounds/r1": () => preview({ preview_id: "pv-u", effects: ["Sửa đợt rút bớt học phần."] }),
      "POST /v1/training/previews/pv-u:confirm": () => ({ id: "r1" }),
      "DELETE /v1/training/rounds/r1": () => preview({ preview_id: "pv-d", effects: ["Bỏ đợt rút bớt học phần khỏi kế hoạch."] }),
      "POST /v1/training/previews/pv-d:confirm": () => ({ id: "r1", deleted: true }),
    }));
    show("rounds");
    expect(await screen.findAllByRole("button", { name: /^(Sửa|Bỏ) đợt/ })).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /^Sửa đợt/ }));
    const form = screen.getByRole("form", { name: "Sửa đợt" });
    expect(within(form).getByLabelText(/Loại đợt/)).toBeDisabled();
    fireEvent.change(within(form).getByLabelText(/Lời nhắn/), { target: { value: "Nhắn mới" } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu đợt" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu đợt" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-u:confirm"));
    expect(api.writes()[0].body).toEqual({ planned_from: "2026-11-23", planned_to: "2026-12-13", notice: { text: "Nhắn mới", min_credits_after: 3 } });
    fireEvent.click(await screen.findByRole("button", { name: /^Bỏ đợt/ }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Bỏ đợt" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-d:confirm"));
  });

  it("takes an approved plan back to a draft with a reason, and says why it is one", async () => {
    let current = year({ status: "APPROVED", decided_at: "2026-06-10T02:00:00+00:00", decision_note: "Đồng ý" });
    const api = fakeApi(base({
      "GET /v1/training/years": () => [current],
      "POST /v1/training/years/y1:amend": () => preview({ preview_id: "pv-am", effects: ["Kế hoạch trở về nháp."] }),
      "POST /v1/training/previews/pv-am:confirm": () => { current = year({ status: "DRAFT", amends_id: "y0", decided_at: null, decision_note: "Thêm đợt rút bớt" }); return { id: "y1" }; },
    }));
    show("year");
    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh kế hoạch" }));
    expect(screen.queryByRole("button", { name: "Trình Ban Giám hiệu" })).toBeNull();
    const form = screen.getByRole("form", { name: "Điều chỉnh kế hoạch" });
    fireEvent.click(within(form).getByRole("button", { name: "Điều chỉnh kế hoạch" }));
    expect(api.writes()).toHaveLength(0);  // no reason yet
    fireEvent.change(within(form).getByRole("textbox", { name: /Lý do/ }), { target: { value: "Thêm đợt rút bớt" } });
    fireEvent.click(within(form).getByRole("button", { name: "Điều chỉnh kế hoạch" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Điều chỉnh kế hoạch" }));
    expect(await screen.findByText("Lý do điều chỉnh:")).toBeInTheDocument();
    expect(api.writes()[0].body).toEqual({ reason: "Thêm đợt rút bớt" });
    expect(screen.getByRole("button", { name: "Trình Ban Giám hiệu" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Bỏ kế hoạch" })).toBeNull();  // it was approved once
  });

  it("asks before another tab, term or year takes the place of a reason half written", async () => {
    fakeApi(base({ "GET /v1/training/years": () => [year({ status: "APPROVED" }), year({ id: "y0", code: "2025-2026", status: "APPROVED" })],
      "GET /v1/training/years/y1/terms": () => [term(), term({ id: "t0", code: "HK1", name: "Học kỳ I", status: "PUBLISHED" })] }));
    render(<ConfirmProvider><TypedTextGuard /><TrainingOffice initialTab="year" /></ConfirmProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh kế hoạch" }));
    const box = screen.getByRole("textbox", { name: /Lý do/ });
    fireEvent.input(box, { target: { value: "Thêm đợt rút bớt" } });
    const answer = async (name: string) => { fireEvent.click(within(await dialog()).getByRole("button", { name })); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); };
    const rounds = () => screen.getByRole("tab", { name: "Các đợt" });
    fireEvent.click(rounds()); await answer("Ở lại");
    fireEvent.keyDown(rounds(), { key: "ArrowRight" }); await answer("Ở lại");
    fireEvent.change(screen.getByRole("combobox", { name: "Năm học" }), { target: { value: "y0" } }); await answer("Ở lại");
    expect(box).toBeInTheDocument();
    expect(box).toHaveValue("Thêm đợt rút bớt");
    expect(screen.getByRole("combobox", { name: "Năm học" })).toHaveValue("y1");
    fireEvent.click(rounds()); await answer("Rời trang");
    await waitFor(() => expect(rounds()).toHaveAttribute("aria-selected", "true"));
  });

  it("corrects a term by sending only what changed, and drops one entered by mistake", async () => {
    const api = fakeApi(base({
      "GET /v1/training/years/y1/terms": () => [term(), term({ id: "t0", code: "HK1", name: "Học kỳ I", status: "PUBLISHED" })],
      "PUT /v1/training/terms/t1": () => preview({ preview_id: "pv-t" }), "POST /v1/training/previews/pv-t:confirm": () => ({ id: "t1" }),
      "DELETE /v1/training/terms/t1": () => preview({ preview_id: "pv-td", effects: ["Bỏ Học kỳ II khỏi kế hoạch."] }), "POST /v1/training/previews/pv-td:confirm": () => ({ id: "t1", deleted: true }),
    }));
    show("year");
    fireEvent.click(await screen.findByRole("button", { name: "Sửa Học kỳ II" }));
    expect(screen.queryByRole("button", { name: "Sửa Học kỳ I" })).toBeNull();  // published: its dates stay
    const form = screen.getByRole("form", { name: "Sửa học kỳ" });
    expect(within(form).getByLabelText("Học kỳ")).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Số tuần học"), { target: { value: "16" } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu học kỳ" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu học kỳ" }));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Sửa học kỳ" })).toBeNull());
    expect(api.writes()[0]).toMatchObject({ method: "PUT", body: { teaching_weeks: 16 } });
    expect(Object.keys(api.writes()[0].body!)).toEqual(["teaching_weeks"]);
    fireEvent.click(await screen.findByRole("button", { name: "Bỏ Học kỳ II" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Bỏ học kỳ" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-td:confirm"));
  });

  it("drops a draft year without terms and goes to the newest year left", async () => {
    let years = [year({ terms: [term()] }), year({ id: "y2", code: "2027-2028", name: "Kế hoạch năm học 2027–2028", terms: [] })];
    fakeApi(base({
      "GET /v1/training/years": () => years, "GET /v1/training/years/y2/terms": () => [],
      "DELETE /v1/training/years/y2": () => preview({ preview_id: "pv-y" }), "POST /v1/training/previews/pv-y:confirm": () => { years = years.slice(0, 1); return { id: "y2", deleted: true }; },
    }));
    show("year");
    fireEvent.click(await screen.findByRole("button", { name: "Bỏ kế hoạch" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Bỏ kế hoạch" }));
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Năm học" })).toHaveValue("y1"));
    expect(await screen.findByRole("heading", { name: "Kế hoạch năm học 2026–2027" })).toBeInTheDocument();
  });

  it("corrects a course: the code stays, only the changed boxes are sent", async () => {
    const course = { id: "c1", code: "IT3090", name: "Cơ sở dữ liệu", credits: 3, department_code: "CNPM", counts_toward_credits: 1, room_kind: "", special: 0 };
    const api = fakeApi(base({
      "GET /v1/training/courses": () => [course], "GET /v1/training/curricula": () => [],
      "PUT /v1/training/courses/c1": () => preview({ preview_id: "pv-c" }), "POST /v1/training/previews/pv-c:confirm": () => ({ id: "c1" }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: "Học phần" }));
    fireEvent.click(await screen.findByRole("button", { name: "Sửa Cơ sở dữ liệu" }));
    const form = screen.getByRole("form", { name: "Sửa học phần" });
    expect(within(form).getByLabelText("Mã học phần")).toBeDisabled();
    expect(within(form).getByLabelText("Loại phòng")).toHaveDisplayValue("Không yêu cầu");
    fireEvent.change(within(form).getByLabelText("Số tín chỉ"), { target: { value: "4" } });
    fireEvent.click(within(form).getByRole("checkbox", { name: /Học phần đặc thù/ }));
    fireEvent.click(within(form).getByRole("button", { name: "Lưu học phần" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu học phần" }));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Sửa học phần" })).toBeNull());
    expect(api.writes()[0].body).toEqual({ credits: 4, special: true });
  });

  it("keeps the course that is being corrected while another one is searched for", async () => {
    fakeApi(base({ "GET /v1/training/courses": () => [{ id: "c1", code: "IT3090", name: "Cơ sở dữ liệu", credits: 3, department_code: "CNPM", counts_toward_credits: true }, { id: "c2", code: "IT3080", name: "Mạng máy tính", credits: 3, department_code: "CNPM", counts_toward_credits: true }],
      "GET /v1/training/curricula": () => [] }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: "Học phần" }));
    fireEvent.click(await screen.findByRole("button", { name: "Sửa Cơ sở dữ liệu" }));
    fireEvent.change(screen.getByDisplayValue("Cơ sở dữ liệu"), { target: { value: "Cơ sở dữ liệu nâng cao" } });
    fireEvent.change(screen.getByRole("searchbox", { name: "Tìm học phần" }), { target: { value: "IT3080" } });
    expect(screen.getByDisplayValue("Cơ sở dữ liệu nâng cao")).toBeInTheDocument();
    expect(screen.getAllByRole("rowheader")).toHaveLength(2);
  });

  it("deletes an imported programme after a confirmation", async () => {
    const programme = { id: "cur1", program_code: "ZZZ", cohort: "K99", name: "Nhập nhầm", degree: "KY_SU", semesters: 9, total_credits: 180, simulated: 0, items: [] };
    const api = fakeApi(base({
      "GET /v1/training/curricula": () => [programme], "DELETE /v1/training/curricula/cur1": () => preview({ preview_id: "pv-d" }),
      "POST /v1/training/previews/pv-d:confirm": () => ({ id: "cur1", action: "curriculum.delete" }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByText("Ngành ZZZ, khóa K99"));
    fireEvent.click(screen.getByRole("button", { name: "Xóa chương trình" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Xóa" }));
    await waitFor(() => expect(api.writes().some(w => w.path.endsWith("pv-d:confirm"))).toBe(true));
  });

  it("keeps the class whose reason is being written while the list is filtered", async () => {
    fakeApi(base({ "GET /v1/training/terms/t1/sections": () => [section(), section({ id: "s2", section_code: "IT3090-02" })] }));
    show("sections");
    fireEvent.click(await screen.findByRole("button", { name: "Hủy lớp IT3090-01" }));
    fireEvent.change(screen.getByLabelText(/^Lý do/), { target: { value: "Quá ít sinh viên" } });
    fireEvent.change(screen.getByLabelText("Tìm lớp"), { target: { value: "IT3090-02" } });
    expect(screen.getByLabelText(/^Lý do/)).toHaveValue("Quá ít sinh viên");
    expect(screen.getByText(/^1 lớp khớp/)).toBeInTheDocument();
    expect(screen.getAllByRole("rowheader")).toHaveLength(2);
  });

  it("opens no class in a term whose lists are final, also when the form was open in another term", async () => {
    fakeApi(base({ "GET /v1/training/years/y1/terms": () => [term(), term({ id: "t0", code: "HK1", name: "Học kỳ I", status: "FINALIZED" })], "GET /v1/training/terms/t0/sections": () => [section({ id: "s0" })], "GET /v1/training/courses": () => [] }));
    show("sections");
    fireEvent.click(await screen.findByRole("button", { name: "Mở lớp" }));
    fireEvent.change(screen.getByLabelText("Mã lớp"), { target: { value: "IT3090-07" } });
    fireEvent.change(screen.getByLabelText("Học kỳ"), { target: { value: "t0" } });
    expect(await screen.findByText(/^Học kỳ đã chốt/)).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Mở lớp học phần" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Học kỳ"), { target: { value: "t1" } });
    expect(await screen.findByLabelText("Mã lớp")).toHaveValue("IT3090-07");
  });

  it("goes on to another year after the class lists of a term were made final", async () => {
    let status = "PUBLISHED";
    fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [term({ status })] }), year({ id: "y0", code: "2025-2026", status: "APPROVED", terms: undefined })],
      "GET /v1/training/years/y1/terms": () => [term({ status })], "GET /v1/training/years/y0/terms": () => [term({ id: "t8", year_id: "y0", name: "Học kỳ hè", status: "PUBLISHED" })],
      "POST /v1/training/terms/t1:finalize": () => preview({ preview_id: "pv-fin" }),
      "POST /v1/training/previews/pv-fin:confirm": () => { status = "FINALIZED"; return { id: "t1", action: "term.finalize", outbox: { materialized: 1, notified: 3, retry: 0 } }; },
    }));
    show("publish");
    fireEvent.click(await screen.findByRole("button", { name: "Chốt danh sách lớp" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Chốt danh sách" }));
    expect(await screen.findByText(/^Đã chốt/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Năm học"), { target: { value: "y0" } });
    expect(await screen.findByRole("heading", { name: /Công bố và chốt Học kỳ hè/ })).toBeInTheDocument();
  });

  it("does not carry the form of a round over to another term", async () => {
    const round = { id: "r1", term_id: "t1", kind: "WITHDRAW", planned_from: "2027-02-01", planned_to: "2027-02-10", settings: {}, opened_at: null, closed_at: null, status: "PLANNED" };
    fakeApi(base({ "GET /v1/training/years": () => [year({ status: "DRAFT" })], "GET /v1/training/years/y1/terms": () => [term(), term({ id: "t0", code: "HK1", name: "Học kỳ I" })],
      "GET /v1/training/terms/t1/rounds": () => [round], "GET /v1/training/terms/t0/rounds": () => [], "GET /v1/training/terms/t0/sections": () => [] }));
    show("rounds");
    fireEvent.click(await screen.findByRole("button", { name: /^Sửa/ }));
    expect(screen.getByRole("form", { name: "Sửa đợt" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Học kỳ"), { target: { value: "t0" } });
    expect(await screen.findByRole("heading", { name: "Các đợt của Học kỳ I" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Sửa đợt" })).toBeNull();
  });

  it("corrects a class, and never under the number of students it has", async () => {
    const api = fakeApi(base({ "PUT /v1/training/sections/s1": () => preview({ preview_id: "pv-s" }), "POST /v1/training/previews/pv-s:confirm": () => ({ id: "s1" }) }));
    show("sections");
    fireEvent.click(await screen.findByRole("button", { name: "Sửa IT3090-01" }));
    const form = screen.getByRole("form", { name: "Sửa lớp IT3090-01" });
    const seats = within(form).getByRole("spinbutton", { name: "Sĩ số tối đa" });
    fireEvent.change(seats, { target: { value: "11" } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu lớp" }));
    expect(api.writes()).toHaveLength(0);  // 12 students are in it
    fireEvent.change(seats, { target: { value: "80" } });
    fireEvent.change(within(form).getByLabelText(/Lớp sinh viên/), { target: { value: "71khmt1, 71KHMT2" } });
    fireEvent.click(within(form).getByRole("button", { name: "Lưu lớp" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu lớp" }));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Sửa lớp IT3090-01" })).toBeNull());
    expect(api.writes()[0].body).toEqual({ capacity: 80, target_classes: ["71KHMT1", "71KHMT2"] });
  });

  it("corrects a planned lesson for every week: it keeps its length and a week the term no longer has can be taken out", async () => {
    const lesson = { id: "m1", section_id: "s1", code: "B1", weekday: 0, period_from: 1, period_to: 3, room_code: "H3-204", weeks: [23, 24, 25], kind: "LT" };
    const api = fakeApi(base({
      "GET /v1/training/terms/t1/sections": () => [section({ meetings: [lesson] })],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24(),
      "GET /v1/training/rooms/free.*": () => [{ room_code: "H3-204", capacity: 80, kind: "lecture", free: true, busy_weeks: [] }],
      "PUT /v1/training/meetings/m1": () => preview({ preview_id: "pv-m" }), "POST /v1/training/previews/pv-m:confirm": () => ({ id: "m1" }),
    }));
    show("timetable");
    fireEvent.click(await screen.findByTestId("cell-0-1"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Sửa buổi này" }));
    const form = within(panel).getByRole("form", { name: "Sửa buổi học" });
    fireEvent.change(within(form).getByLabelText("Từ tiết"), { target: { value: "4" } });
    expect(within(form).getByLabelText("Đến tiết")).toHaveValue("6");
    fireEvent.click(within(form).getByRole("checkbox", { name: "23" }));
    fireEvent.click(within(form).getByRole("button", { name: "Gợi ý phòng trống" }));
    expect(await within(form).findByText("Trống mọi tuần đã chọn")).toBeInTheDocument();
    expect(api.calls.at(-1)!.path).toContain("moving=m1");
    fireEvent.click(within(form).getByRole("button", { name: "Lưu buổi" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Lưu buổi" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toContain("/v1/training/previews/pv-m:confirm"));
    expect(api.writes()[0].body).toEqual({ period_from: 4, period_to: 6, weeks: [24, 25] });
  });

  it("previews a KHGD import and shows the refusal of an unreadable document with its code", async () => {
    fakeApi(base({
      "GET /v1/training/curricula": () => [],
      "POST /v1/training/curricula:import-preview": () => ({ status: 422, body: { status: 422, code: "KHGD_UNREADABLE", detail: "Tổng tín chỉ các cột không khớp tổng in trên tài liệu." } }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: "Nhập chương trình" }));
    fireEvent.change(await screen.findByRole("textbox", { name: "Mã văn bản trong kho tài liệu" }), { target: { value: "doc-khmt-k71" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Mã ngành" }), { target: { value: "khmt" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Khóa" }), { target: { value: "k71" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
    expect(await screen.findByText("Tổng tín chỉ các cột không khớp tổng in trên tài liệu.")).toBeInTheDocument();
    const sent = vi.mocked(globalThis.fetch).mock.calls.find(([u]) => String(u).includes("import-preview"))!;
    expect(JSON.parse(String((sent[1] as RequestInit).body))).toEqual({ catalog_id: "doc-khmt-k71", program_code: "KHMT", cohort: "K71" });
  });
});

describe("KHGD import preview rows", () => {
  it("offers the documents by programme and cohort instead of asking for an internal code", async () => {
    fakeApi(base({
      "GET /v1/training/curricula": () => ({ items: [], documents: [{ id: "doc-khmt-k71", major: "Khoa học máy tính", cohort: "K71" },
        { id: "doc-xd-old", major: "Xây dựng", cohort: "K70_and_earlier" }, { id: "doc-xd-old-2", major: "Xây dựng", cohort: "K70_and_earlier" }] }),
      "POST /v1/training/curricula:import-preview": () => preview({ preview_id: "pv-pick", effects: [] }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: "Nhập chương trình" }));
    const pick = await screen.findByRole("combobox", { name: "Kế hoạch giảng dạy" });
    expect(within(pick).getAllByRole("option").map(o => o.textContent)).toEqual(["Chọn văn bản", "Khoa học máy tính", "Xây dựng", "Xây dựng (bản 2)"]);
    expect(within(pick).getByRole("group", { name: "Khóa K70 trở về trước" })).toBeInTheDocument();
    fireEvent.change(pick, { target: { value: "doc-khmt-k71" } });
    expect(screen.getByRole("textbox", { name: "Khóa" })).toHaveValue("K71");
    fireEvent.change(screen.getByRole("textbox", { name: "Mã ngành" }), { target: { value: "khmt" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
    await waitFor(() => expect(vi.mocked(globalThis.fetch).mock.calls.some(([u]) => String(u).includes("import-preview"))).toBe(true));
    const sent = vi.mocked(globalThis.fetch).mock.calls.find(([u]) => String(u).includes("import-preview"))!;
    expect(JSON.parse(String((sent[1] as RequestInit).body))).toEqual({ catalog_id: "doc-khmt-k71", program_code: "KHMT", cohort: "K71" });
  });

  it("confirms only what was read: another programme or cohort chosen afterwards has to be read again", async () => {
    fakeApi(base({
      "GET /v1/training/curricula": () => ({ items: [], documents: [{ id: "doc-khmt-k71", major: "Khoa học máy tính", cohort: "K71" }] }),
      "POST /v1/training/curricula:import-preview": () => preview({ preview_id: "pv-read", effects: ["Nhập 48 học phần."] }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: /Nhập chương trình/ }));
    fireEvent.change(screen.getByLabelText(/Kế hoạch giảng dạy/), { target: { value: "doc-khmt-k71" } });
    for (const [label, value] of [[/Mã ngành/, "KHMT2"], [/^Khóa/, "K72"], [/Văn bằng/, "ENGINEER"], [/Kế hoạch giảng dạy/, ""]] as const) {
      fireEvent.change(screen.getByLabelText(/Kế hoạch giảng dạy/), { target: { value: "doc-khmt-k71" } });
      fireEvent.change(screen.getByLabelText(/Mã ngành/), { target: { value: "khmt" } });
      fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
      expect(await screen.findByRole("button", { name: "Xác nhận nhập" })).toBeInTheDocument();
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
      expect(screen.queryByRole("button", { name: "Xác nhận nhập" })).toBeNull();
    }
  });

  it("lists the rows with the source page and marks the non-accumulating course before the confirmation", async () => {
    fakeApi(base({
      "GET /v1/training/curricula": () => [],
      "POST /v1/training/curricula:import-preview": () => preview({ preview_id: "pv-imp", effects: ["Chương trình KHMT K71: 8 học kỳ."],
        rows: [{ semester_no: 1, course_code: "MI1111", course_name: "Giải tích 1", credits: 3, source_page: 12, counts_toward_credits: true, new_course: true },
          { semester_no: 1, course_code: "PE1010", course_name: "Giáo dục thể chất 1", credits: 1, source_page: 12, counts_toward_credits: false, new_course: false }],
        semester_totals: [3, 0], total_credits: 3 }),
    }));
    show("catalog");
    fireEvent.click(await screen.findByRole("button", { name: "Nhập chương trình" }));
    fireEvent.change(await screen.findByRole("textbox", { name: "Mã văn bản trong kho tài liệu" }), { target: { value: "doc-khmt-k71" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Mã ngành" }), { target: { value: "khmt" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Khóa" }), { target: { value: "k71" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
    const table = await screen.findByRole("table", { name: "Học phần đọc từ kế hoạch giảng dạy" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent("MI1111");
    expect(rows[1]).toHaveTextContent("Trang 12");
    expect(rows[1]).toHaveTextContent("học phần mới");
    expect(rows[2]).toHaveTextContent("Không tích lũy, cấp chứng chỉ");
    expect(rows[2]).toHaveAttribute("data-counted", "no");
    expect(screen.getByTestId("import-summary")).toHaveTextContent("2 học phần, trong đó 1 học phần không tính tín chỉ tích lũy. Tổng 3 tín chỉ: kỳ 1 có 3, kỳ 2 có 0.");
    expect(screen.getByRole("button", { name: "Xác nhận nhập" })).toBeEnabled();
  });
});

describe("overview steps", () => {
  it("marks the year approval late after its 6-week deadline and skips steps that do not apply", () => {
    const steps = buildSteps({ year: year() as never, term: term() as never, rounds: [], sections: [], today: "2026-07-01" });
    expect(steps).toHaveLength(14);
    expect(steps[1]).toMatchObject({ no: 2, due: "2026-06-22", state: "LATE" });
    expect(steps[4]).toMatchObject({ no: 5, due: "2026-12-14" });
    expect(steps[8].state).toBe("NA");
    expect(steps[13]).toMatchObject({ basis: "chưa có căn cứ", state: "NA" });
  });

  it("leaves the weeks of a day off out of the add-meeting weeks and says why (rule ON_DAY_OFF)", async () => {
    fakeApi(base({ "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24() }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    await screen.findByText("Nghỉ: Ngày nghỉ thử");
    // Wednesday (weekday 2, 0 = Thứ 2) is a day off in week 24 only
    fireEvent.click(screen.getByTestId("cell-2-7"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    const form = await within(panel).findByRole("form", { name: "Thêm buổi học" });
    expect(within(form).queryByRole("checkbox", { name: "24" })).toBeNull();
    expect(within(form).getByRole("checkbox", { name: "25" })).toBeChecked();
    expect(within(form).getByTestId("off-weeks")).toHaveTextContent("Bỏ tuần 24 (ngày 13/01 là Ngày nghỉ thử).");
    // Monday has no day off: week 24 stays and no note is shown
    fireEvent.click(screen.getByTestId("cell-0-7"));
    expect(await within(panel).findByRole("checkbox", { name: "24" })).toBeChecked();
    expect(within(panel).queryByTestId("off-weeks")).toBeNull();
  });

  it("offers one click to drop the weeks a refused ON_DAY_OFF finding names", async () => {
    const api = fakeApi(base({
      "GET /v1/training/terms/t1/days-off": () => ({ term_id: "t1", starts_on: "2027-01-11", ends_on: "2027-05-16", items: [] }),
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24(),
      "POST /v1/training/sections/s1/meetings": () => preview({ can_confirm: false, findings: [
        { code: "ON_DAY_OFF", level: "BLOCK", message: "Buổi học ngày 13/01/2027 rơi vào ngày nghỉ (Ngày nghỉ thử); bỏ tuần 25 khỏi danh sách tuần của buổi này.", basis: "" }] }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    fireEvent.click(screen.getByTestId("cell-2-7"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    fireEvent.change(await within(panel).findByRole("combobox", { name: "Lớp học phần" }), { target: { value: "s1" } });
    fireEvent.change(within(panel).getByRole("textbox", { name: "Phòng" }), { target: { value: "H3-301" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Thêm buổi" }));
    fireEvent.click(await within(panel).findByRole("button", { name: "Bỏ các tuần nghỉ" }));
    expect(within(panel).getByRole("checkbox", { name: "25" })).not.toBeChecked();
    expect(within(panel).queryByRole("button", { name: "Bỏ các tuần nghỉ" })).toBeNull();
    expect(within(panel).getByRole("checkbox", { name: "24" })).toBeChecked();
    expect(api.writes()).toHaveLength(1);
  });

  it("drops the day-off weeks from the weeks of a meeting change when the weekday moves onto a day off", async () => {
    const finalized = term({ status: "FINALIZED" });
    fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED", terms: [finalized] })],
      "GET /v1/training/years/y1/terms": () => [finalized],
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({}, { findings: [] }),
    }));
    show("timetable");
    await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24/ });
    fireEvent.click(screen.getByTestId("cell-0-1"));
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    fireEvent.click(await within(panel).findByRole("button", { name: "Điều chỉnh buổi" }));
    const form = within(panel).getByRole("form", { name: "Điều chỉnh buổi" });
    expect(within(form).getByRole("checkbox", { name: "24" })).toBeChecked();
    fireEvent.change(within(form).getByRole("combobox", { name: "Thứ" }), { target: { value: "2" } });
    expect(within(form).queryByRole("checkbox", { name: "24" })).toBeNull();
    expect(within(form).getByTestId("off-weeks")).toHaveTextContent("Bỏ tuần 24 (ngày 13/01 là Ngày nghỉ thử).");
    expect(within(form).getByRole("checkbox", { name: "25" })).toBeInTheDocument();
  });
});

describe("FindingList", () => {
  const room = (week: number, over: Record<string, unknown> = {}) => ({ code: "ROOM_CLASH", level: "BLOCK" as const, ref: "H3-204",
    message: `Phòng H3-204 có hai lớp cùng giờ vào tuần ${week}.`, basis: "—", ...over });

  it("merges the same clash of many weeks into one line, keeps other codes and hides an empty basis", () => {
    render(<FindingList findings={[room(1), room(2), room(3), { code: "LECTURER_CLASH", level: "BLOCK", message: "Giảng viên trùng giờ.", basis: "QĐ 1486 Điều 6.6" }]} />);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveAttribute("data-code", "ROOM_CLASH");
    expect(items[0]).toHaveTextContent("Trùng phòng");
    expect(within(items[0]).getByTestId("finding-count")).toHaveTextContent("(3 tuần: 1, 2, 3)");
    expect(items[0]).not.toHaveTextContent("Căn cứ");
    expect(items[1]).toHaveTextContent("Giảng viên trùng giờ");
    expect(items[1]).toHaveTextContent("Căn cứ: QĐ 1486 Điều 6.6");
  });

  it("does not merge findings of different rooms, and hides a blank basis too", () => {
    render(<FindingList findings={[room(1), room(1, { ref: "H3-301", message: "Phòng H3-301 có hai lớp cùng giờ vào tuần 1." }), room(2, { basis: "" })]} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByText(/Căn cứ/)).toBeNull();
  });
});
