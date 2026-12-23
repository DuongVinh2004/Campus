import { afterEach, describe, expect, it, vi } from "vitest";
import {
  FINALIZE_READY, TrainingApiError, confirmPath, importView, items, spanPeriods, termName, termWeeks, trainingApi, trainingErrorMessage, yearText,
} from "./training-api";
import { registrationApi, anyRoundOpen } from "./registration-api";
import { HUCE_15, fakeApi, gridWeek24, preview } from "../features/training/test-api";

afterEach(() => { vi.restoreAllMocks(); });

describe("training client", () => {
  it("tells two terms with the same name apart by their school year", () => {
    expect(termName({ name: "Học kỳ I", year_code: "2027-2028" })).toBe("Học kỳ I năm học 2027–2028");
    expect(termName({ name: "Học kỳ 1 năm học 2026–2027", year_code: "2026-2027" })).toBe("Học kỳ 1 năm học 2026–2027");
    expect(termName({ name: "Học kỳ phụ" })).toBe("Học kỳ phụ");
    expect(yearText("2026-2027")).toBe("2026–2027");
  });

  it("confirms on the office's or the student's own confirm route", () => {
    expect(confirmPath("/v1/training/years/y1:submit", "pv 1")).toBe("/v1/training/previews/pv%201:confirm");
    expect(confirmPath("/v1/registration/enrolments/e1", "pv-2")).toBe("/v1/registration/previews/pv-2:confirm");
  });

  it("previews on the write route, then confirms the preview id with an Idempotency-Key, reusing the key on retry", async () => {
    const api = fakeApi({
      "POST /v1/training/years/y1:submit": () => preview({ preview_id: "pv-9" }),
      "POST /v1/training/previews/pv-9:confirm": () => ({ id: "y1", action: "year.submit", warnings: [], replayed: false }),
    });
    const action = trainingApi.submitYear("y1");
    const shown = await action.preview();
    await action.confirm(shown.preview_id, "key-1");
    await action.confirm(shown.preview_id, "key-1");
    expect(api.calls.map(c => `${c.method} ${c.path}`)).toEqual([
      "POST /v1/training/years/y1:submit", "POST /v1/training/previews/pv-9:confirm", "POST /v1/training/previews/pv-9:confirm"]);
    expect(api.calls[1].body).toBeUndefined();
    expect(api.calls[1].headers["Idempotency-Key"]).toBe("key-1");
    expect(api.calls[2].headers["Idempotency-Key"]).toBe("key-1");
  });

  it("sends exactly the keys the routes accept", async () => {
    const api = fakeApi({ "POST .*": () => preview(), "DELETE .*": () => preview() });
    await registrationApi.enrol(["s1", "s2"]).preview();
    await trainingApi.createMeeting("s1", { code: "B1", weekday: 0, period_from: 1, period_to: 3, room_code: "H3-204", weeks: [24], kind: "LT" }).preview();
    await trainingApi.decideWithdrawal("w1", "REJECTED", "Hết hạn rút bớt").preview();
    await trainingApi.cancelSection("s1", "Không đủ sinh viên đăng ký").preview();
    await registrationApi.cancel("e1").preview();
    expect(api.calls.map(c => `${c.method} ${c.path} ${JSON.stringify(c.body)}`)).toEqual([
      `POST /v1/registration/enrolments {"section_ids":["s1","s2"]}`,
      `POST /v1/training/sections/s1/meetings {"code":"B1","weekday":0,"period_from":1,"period_to":3,"room_code":"H3-204","weeks":[24],"kind":"LT"}`,
      `POST /v1/training/withdrawals/w1:decide {"decision":"REJECTED","note":"Hết hạn rút bớt"}`,
      `DELETE /v1/training/sections/s1 {"reason":"Không đủ sinh viên đăng ký"}`,
      "DELETE /v1/registration/enrolments/e1 undefined",
    ]);
  });

  it("confirms a KHGD import on its own route", async () => {
    const api = fakeApi({ "POST /v1/training/curricula:import": () => ({ id: "c1", action: "curriculum.import" }) });
    await trainingApi.importCurriculum("pv-k", "k");
    expect(api.calls[0]).toMatchObject({ path: "/v1/training/curricula:import", body: { preview_id: "pv-k" }, headers: { "Idempotency-Key": "k" } });
  });

  it("turns a rule refusal into its Vietnamese sentence, without the code, and keeps the findings", async () => {
    const finding = { code: "CREDITS_ABOVE_MAX", level: "BLOCK", message: "Tổng 32 tín chỉ vượt mức tối đa 30 tín chỉ.", basis: "QĐ 1486 Điều 7.3b", ref: "SV1" };
    fakeApi({ "POST /v1/registration/previews/pv:confirm": () => ({ status: 409, body: { title: "Conflict", status: 409, code: "CREDITS_ABOVE_MAX", detail: finding.message, findings: [finding] } }) });
    const error = await registrationApi.enrol(["s1"]).confirm("pv", "k").catch(e => e);
    expect(error).toBeInstanceOf(TrainingApiError);
    expect(error.findings).toEqual([finding]);
    expect(trainingErrorMessage(error)).toBe("Tổng 32 tín chỉ vượt mức tối đa 30 tín chỉ.");
  });

  it("does not add a code to plain refusals", async () => {
    fakeApi({ "GET /v1/training/years": () => ({ status: 403, body: { title: "Forbidden", status: 403, code: "FORBIDDEN", detail: "Tài khoản này không có quyền thực hiện thao tác này." } }) });
    const error = await trainingApi.years().catch(e => e);
    expect(trainingErrorMessage(error)).toBe("Tài khoản này không có quyền thực hiện thao tác này.");
  });

  it("accepts bare lists and {items} lists", async () => {
    expect(items([1, 2])).toEqual([1, 2]);
    expect(items({ items: [3] })).toEqual([3]);
    expect(items(undefined)).toEqual([]);
    fakeApi({ "GET /v1/training/courses": () => ({ items: [{ id: "c1" }] }) });
    expect(await trainingApi.courses()).toEqual([{ id: "c1" }]);
  });

  it("maps a time span onto the periods the API sends (periods 3 and 9 are 40 minutes, period 11 is 45)", () => {
    expect(HUCE_15).toHaveLength(15);
    expect(HUCE_15[2]).toEqual({ no: 3, starts: "08:30", ends: "09:10" });
    expect(spanPeriods(HUCE_15, "06:30", "08:15")).toEqual([1, 2]);
    expect(spanPeriods([{ no: 1, starts: "07:00", ends: "09:25" }, { no: 3, starts: "13:00", ends: "15:25" }], "13:00", "15:25")).toEqual([3, 3]);
    expect(spanPeriods(HUCE_15, "21:00", "22:00")).toBeNull();
  });

  it("keeps no period table of its own: the rows come from the grid response", async () => {
    fakeApi({ "GET /v1/training/terms/t1/grid\\?by=room&week=24": () => gridWeek24({}, { findings: [{ code: "ROOM_CLASH", level: "BLOCK", message: "x", basis: "y", ref: "m1@24" }] }) });
    const grid = await trainingApi.grid("t1", "room", 24);
    expect(grid.period_set).toBe("HUCE_15");
    expect(grid.periods).toHaveLength(15);
    expect(grid.groups[0].items[0]).toMatchObject({ meeting_id: "m1", meeting_key: "m1@24", period_from: 1, period_to: 3 });
    expect(grid.groups[0].items[0].findings?.[0].code).toBe("ROOM_CLASH");
    expect(await import("./training-api")).not.toHaveProperty("PERIOD_SETS");
  });

  it("sends the selected weeks to the free-room search and reads the days off of a term", async () => {
    const api = fakeApi({
      "GET /v1/training/rooms/free.*": () => ({ items: [{ room_code: "H3-301", capacity: 80, kind: "lecture", free: true, busy_weeks: [] }] }),
      "GET /v1/training/terms/t1/days-off": () => ({ term_id: "t1", starts_on: "2027-01-11", ends_on: "2027-05-16", items: [{ date: "2027-02-16", name: "Mùng 9 Tết", week: 29, weekday: 1 }], source: "Lịch nghiệp vụ" }),
    });
    await trainingApi.freeRooms({ term: "t1", weekday: 2, from: 7, to: 9, weeks: [24, 25, 26] });
    expect(api.calls[0].path).toBe("/v1/training/rooms/free?term=t1&weekday=2&from=7&to=9&weeks=24%2C25%2C26");
    await trainingApi.freeRooms({ term: "t1", weekday: 2, from: 7, to: 9 });
    expect(api.calls[1].path).not.toContain("weeks=");
    const off = await trainingApi.daysOff("t1");
    expect(off.items[0]).toEqual({ date: "2027-02-16", name: "Mùng 9 Tết", week: 29, weekday: 1 });
  });

  it("finalizes and changes a meeting through preview then confirm, carrying the outbox result", async () => {
    expect(FINALIZE_READY).toBe(true);
    const api = fakeApi({
      "POST /v1/training/terms/t1:finalize": () => preview({ preview_id: "pv-f" }),
      "POST /v1/training/previews/pv-f:confirm": () => ({ id: "t1", action: "term.finalize", outbox: { materialized: 1, notified: 2, retry: 0 } }),
      "POST /v1/training/meetings/m1/changes": () => preview({ preview_id: "pv-c" }),
      "POST /v1/training/previews/pv-c:confirm": () => ({ id: "m1", action: "meeting.change", outbox: { deferred: true } }),
    });
    const finalize = trainingApi.finalizeTerm("t1");
    await finalize.preview();
    expect((await finalize.confirm("pv-f", "key-1")).outbox).toEqual({ materialized: 1, notified: 2, retry: 0 });
    const body = { weeks: [24, 25], room_code: "H3-301", reason: "Phòng cũ sửa chữa" };
    const change = trainingApi.changeMeeting("m1", body);
    await change.preview();
    expect((await change.confirm("pv-c")).outbox).toEqual({ deferred: true });
    expect(api.calls.map(c => `${c.method} ${c.path}`)).toEqual([
      "POST /v1/training/terms/t1:finalize", "POST /v1/training/previews/pv-f:confirm",
      "POST /v1/training/meetings/m1/changes", "POST /v1/training/previews/pv-c:confirm"]);
    expect(api.calls[0].body).toEqual({});
    expect(api.calls[1].headers["Idempotency-Key"]).toBe("key-1");
    expect(api.calls[2].body).toEqual(body);
    expect(api.calls[3].headers["Idempotency-Key"]).toMatch(/.{8,}/);
  });

  it("asks for assignments without a term, and reads the import preview rows wherever the API put them", async () => {
    const api = fakeApi({ "GET /v1/training/assignments": () => ({ term_id: "t2", term: "Học kỳ III", term_status: "PLANNING", sections: [], lecturers: [] }) });
    const data = await trainingApi.assignments();
    expect(api.calls[0].path).toBe("/v1/training/assignments");
    expect(data.term_status).toBe("PLANNING");
    const rows = [{ semester_no: 1, course_code: "IT1", course_name: "A", credits: 3, source_page: 4, counts_toward_credits: true, new_course: true }];
    expect(importView({ ...preview(), rows, semester_totals: [3], total_credits: 3 } as never)).toEqual({ rows, semesterTotals: [3], totalCredits: 3 });
    expect(importView({ ...preview(), view: { rows, semester_totals: [3], total_credits: 3 } } as never).rows).toEqual(rows);
    expect(importView(preview() as never)).toEqual({ rows: [], semesterTotals: [], totalCredits: null });
  });

  it("numbers the term's weeks within the school year", () => {
    expect(termWeeks({ first_week: 24, starts_on: "2027-01-11", teaching_weeks: 3, exam_weeks: 1 })).toEqual({ first: 24, teaching: [24, 25, 26], exam: [27] });
  });

  it("tells whether a registration round is open", () => {
    expect(anyRoundOpen({ student_code: "x", program: null, limits: null, terms: [] })).toBe(false);
    expect(anyRoundOpen({ student_code: "x", program: null, limits: null,
      terms: [{ rounds: [{ id: "r", term_id: "t", kind: "WITHDRAW", planned_from: "", planned_to: "", is_open: true }] } as never] })).toBe(true);
  });
});

describe("trainingErrorMessage rate limit", () => {
  it("words a 429 in Vietnamese whatever the server said", async () => {
    const { trainingErrorMessage } = await import("./training-api");
    const { ApiClientError } = await import("./api/client");
    const error = new ApiClientError({ type: "urn:problem-type:rate-limit-exceeded", title: "Too Many Requests", status: 429, detail: "Rate limit exceeded. Maximum 120 requests per 60s.", code: "RATE_LIMITED" });
    expect(trainingErrorMessage(error)).toBe("Bạn thao tác quá nhanh. Hãy chờ một phút rồi thử lại.");
  });
});

describe("viTime", () => {
  it("gives the Vietnam hour of an instant", async () => {
    const { viTime } = await import("./training-api");
    expect(viTime("2027-01-14T02:00:00+00:00")).toBe("09:00");
    expect(viTime(null)).toBe("—");
  });
});
