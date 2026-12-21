import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { TrainingOffice, type OfficeTab } from "./TrainingOffice";
import { fakeApi, preview, section, term, year, type Routes } from "./test-api";
import { buildSteps } from "./overview";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const base = (over: Routes = {}): Routes => ({
  "GET /v1/training/years": () => [year()],
  "GET /v1/training/years/y1/terms": () => [term()],
  "GET /v1/training/terms/t1/sections": () => [section()],
  "GET /v1/training/terms/t1/rounds": () => [],
  "GET /v1/training/terms/t1/sync": () => ({ term_id: "t1", pending: {}, total: 0, errors: [] }),
  "GET /v1/training/departments": () => [{ code: "CNPM", name: "Bộ môn Công nghệ phần mềm" }],
  ...over,
});
const show = (tab: OfficeTab = "overview") => render(<ConfirmProvider><TrainingOffice initialTab={tab} /></ConfirmProvider>);
const dialog = () => screen.findByRole("dialog");

describe("TrainingOffice (Phòng Đào tạo)", () => {
  it("opens on the overview with the 14 steps, the deadlines and the simulated-data note", async () => {
    fakeApi(base());
    show();
    expect(await screen.findByText(/Tiến độ Học kỳ II/)).toBeInTheDocument();
    const steps = within(screen.getByRole("region", { name: "Tiến độ 14 bước" })).getAllByRole("row");
    expect(steps).toHaveLength(15);
    expect(screen.getByText("Trình và duyệt kế hoạch năm học (≥ 6 tuần trước năm học)")).toBeInTheDocument();
    expect(screen.getByTestId("simulated-note")).toHaveTextContent("Dữ liệu mô phỏng");
    expect(screen.getAllByRole("tab")).toHaveLength(9);
    expect(screen.getByText("Không còn việc chờ đồng bộ.")).toBeInTheDocument();
  });

  it("says the page is not for this account when the API refuses", async () => {
    fakeApi({ "GET /v1/training/years": () => ({ status: 403, body: { status: 403, code: "FORBIDDEN", detail: "Không có quyền." } }) });
    show();
    expect(await screen.findByText(/Trang này dành cho Phòng Quản lý đào tạo/)).toBeInTheDocument();
  });

  it("shows an empty state when there is no school year yet", async () => {
    fakeApi({ "GET /v1/training/years": () => [] });
    show();
    expect(await screen.findByText("Chọn hoặc tạo một học kỳ ở thẻ Năm học trước.")).toBeInTheDocument();
  });

  it("submits the year plan: preview, confirm card with the effects, then the confirmation with an Idempotency-Key", async () => {
    const api = fakeApi(base({
      "POST /v1/training/years/y1:submit": () => preview({ preview_id: "pv-sub", effects: ["Trình kế hoạch năm học 2026-2027 lên Ban giám hiệu.", "Gửi thông báo tới 1 tài khoản Ban giám hiệu."],
        findings: [{ code: "YEAR_PLAN_LATE", level: "WARN", message: "Trình muộn.", basis: "QĐ 1486 Điều 6.5" }] }),
      "POST /v1/training/previews/pv-sub:confirm": () => ({ id: "y1", action: "year.submit", warnings: [], replayed: false }),
    }));
    show("year");
    fireEvent.click(await screen.findByRole("button", { name: "Trình Ban giám hiệu" }));
    const card = await dialog();
    expect(within(card).getByText("Trình Ban giám hiệu duyệt kế hoạch năm học?")).toBeInTheDocument();
    expect(within(card).getByText(/Gửi thông báo tới 1 tài khoản Ban giám hiệu/)).toBeInTheDocument();
    expect(within(card).getByText(/YEAR_PLAN_LATE/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Quay lại" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(api.writes().map(c => c.path)).toEqual(["/v1/training/years/y1:submit"]);

    fireEvent.click(screen.getByRole("button", { name: "Trình Ban giám hiệu" }));
    fireEvent.click(within(await dialog()).getByRole("button", { name: "Trình duyệt" }));
    await waitFor(() => expect(api.writes()).toHaveLength(3));
    const [, , confirm] = api.writes();
    expect(confirm).toMatchObject({ method: "POST", path: "/v1/training/previews/pv-sub:confirm", body: undefined });
    expect(confirm.headers["Idempotency-Key"]).toMatch(/.{8,}/);
  });

  it("keeps publishing closed until the board approved the year plan", async () => {
    fakeApi(base());
    show("publish");
    expect(await screen.findByRole("button", { name: "Xem trước và công bố" })).toBeDisabled();
    expect(screen.getByText(/chưa được Ban giám hiệu duyệt/)).toBeInTheDocument();
  });

  it("stops before the confirm card when the preview has a BLOCK finding and shows it with its clause", async () => {
    const api = fakeApi(base({
      "GET /v1/training/years": () => [year({ status: "APPROVED" })],
      "POST /v1/training/terms/t1:publish": () => preview({ can_confirm: false, findings: [
        { code: "TIMETABLE_LATE", level: "WARN", message: "Công bố muộn.", basis: "QĐ 1486 Điều 6.6" },
        { code: "ROOM_CLASH", level: "BLOCK", message: "Phòng H3-204 có hai lớp cùng giờ.", basis: "Không có căn cứ" }] }),
    }));
    show("publish");
    fireEvent.click(await screen.findByRole("button", { name: "Xem trước và công bố" }));
    expect(await screen.findByText(/còn phát hiện chặn/)).toBeInTheDocument();
    const items = within(screen.getByRole("region", { name: "Kết quả kiểm theo quy chế" })).getAllByRole("listitem");
    expect(items.map(li => li.getAttribute("data-level"))).toEqual(["BLOCK", "WARN"]);
    expect(items[0]).toHaveTextContent("ROOM_CLASH: Phòng H3-204 có hai lớp cùng giờ.");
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
    fireEvent.click(await screen.findByRole("button", { name: "Xem trước và công bố" }));
    const card = await dialog();
    expect(within(card).getByText(/42 lớp học phần mở/)).toBeInTheDocument();
    fireEvent.click(within(card).getByRole("button", { name: "Công bố" }));
    await waitFor(() => expect(api.writes().map(c => c.path)).toEqual(["/v1/training/terms/t1:publish", "/v1/training/previews/pv-pub:confirm"]));
  });

  it("draws the week grid of the term on the HUCE periods, with the findings on the cells and a side panel", async () => {
    fakeApi(base({
      "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => ({
        term_id: "t1", term: "Học kỳ II", week: 24, by: "room",
        days: ["2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-15", "2027-01-16", "2027-01-17"],
        groups: [{ key: "H3-204", items: [{ section_id: "s1", section_code: "IT3090-01", course_code: "IT3090", course_name: "Cơ sở dữ liệu",
          day: "2027-01-11", weekday: 0, starts_at: "2027-01-11T06:30:00+07:00", ends_at: "2027-01-11T09:10:00+07:00", room_code: "H3-204",
          lecturer_name: null, kind: "LT" }] }],
        findings: [{ code: "SECTION_UNASSIGNED", level: "WARN", message: "Lớp IT3090-01 chưa có giảng viên.", basis: "QĐ 1486 Điều 8.3", ref: "s1" }],
      }),
      "GET /v1/training/rooms/free.*": () => [{ room_code: "H3-301", capacity: 80, kind: "lecture", free: true, busy_weeks: [] },
        { room_code: "H3-204", capacity: 60, kind: "lecture", free: false, busy_weeks: [24, 25] }],
    }));
    show("timetable");
    const grid = await screen.findByRole("grid", { name: /Thời khóa biểu tuần 24 theo phòng H3-204/ });
    expect(within(grid).getAllByRole("rowheader")).toHaveLength(15);
    const cell = screen.getByTestId("cell-0-1");
    expect(cell).toHaveAttribute("data-level", "WARN");
    expect(screen.getByTestId("cell-0-3")).toHaveTextContent("IT3090 IT3090-01");
    expect(within(cell).getByText("Cảnh báo: SECTION_UNASSIGNED")).toBeInTheDocument();
    fireEvent.click(cell);
    const panel = screen.getByRole("complementary", { name: "Chi tiết ô đã chọn" });
    expect(within(panel).getByText(/Lớp IT3090-01 chưa có giảng viên/)).toBeInTheDocument();
    // an empty cell offers a new meeting with room suggestions of the right size
    fireEvent.click(screen.getByTestId("cell-2-7"));
    fireEvent.change(await within(panel).findByRole("combobox", { name: "Lớp học phần" }), { target: { value: "s1" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Gợi ý phòng" }));
    expect(await within(panel).findByText(/trống cả kỳ/)).toBeInTheDocument();
    expect(within(panel).getByText(/bận tuần 24, 25/)).toBeInTheDocument();
    const call = vi.mocked(globalThis.fetch).mock.calls.map(([u]) => String(u)).find(u => u.includes("/rooms/free"))!;
    expect(call).toContain("weekday=2");
    expect(call).toContain("from=7");
    expect(call).toContain("capacity=60");
  });

  it("asks before enrolling a whole administrative class into a section", async () => {
    const api = fakeApi(base({
      "POST /v1/training/sections/s1/enrol-class": () => preview({ preview_id: "pv-ec", effects: ["Ghi danh 58 sinh viên lớp 71KHMT1 vào lớp IT3090-01 · IT3090."] }),
      "POST /v1/training/previews/pv-ec:confirm": () => ({ id: "s1", action: "section.enrol_class", enrolled: 58 }),
    }));
    show("sections");
    fireEvent.change(await screen.findByRole("textbox", { name: "Lớp hành chính ghi danh vào IT3090-01" }), { target: { value: "71khmt1" } });
    fireEvent.click(screen.getByRole("button", { name: "Ghi danh" }));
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

  it("previews a KHGD import and shows the refusal of an unreadable document with its code", async () => {
    fakeApi(base({
      "GET /v1/training/curricula": () => [],
      "POST /v1/training/curricula:import-preview": () => ({ status: 422, body: { status: 422, code: "KHGD_UNREADABLE", detail: "Tổng tín chỉ các cột không khớp tổng in trên tài liệu." } }),
    }));
    show("catalog");
    fireEvent.change(await screen.findByRole("textbox", { name: "Mã văn bản trong kho tài liệu" }), { target: { value: "doc-khmt-k71" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Mã ngành" }), { target: { value: "khmt" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Khóa" }), { target: { value: "k71" } });
    fireEvent.click(screen.getByRole("button", { name: "Xem trước" }));
    expect(await screen.findByText("Tổng tín chỉ các cột không khớp tổng in trên tài liệu. (KHGD_UNREADABLE)")).toBeInTheDocument();
    const sent = vi.mocked(globalThis.fetch).mock.calls.find(([u]) => String(u).includes("import-preview"))!;
    expect(JSON.parse(String((sent[1] as RequestInit).body))).toEqual({ catalog_id: "doc-khmt-k71", program_code: "KHMT", cohort: "K71" });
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
});
