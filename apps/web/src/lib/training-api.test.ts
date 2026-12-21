import { afterEach, describe, expect, it, vi } from "vitest";
import {
  PERIOD_SETS, TrainingApiError, confirmPath, items, spanPeriods, termWeeks, trainingApi, trainingErrorMessage,
} from "./training-api";
import { registrationApi, anyRoundOpen } from "./registration-api";
import { fakeApi, preview } from "../features/training/test-api";

afterEach(() => { vi.restoreAllMocks(); });

describe("training client", () => {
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

  it("turns a rule refusal into a Vietnamese sentence with the rule code and keeps the findings", async () => {
    const finding = { code: "CREDITS_ABOVE_MAX", level: "BLOCK", message: "Tổng 32 tín chỉ vượt mức tối đa 30 tín chỉ.", basis: "QĐ 1486 Điều 7.3b", ref: "SV1" };
    fakeApi({ "POST /v1/registration/previews/pv:confirm": () => ({ status: 409, body: { title: "Conflict", status: 409, code: "CREDITS_ABOVE_MAX", detail: finding.message, findings: [finding] } }) });
    const error = await registrationApi.enrol(["s1"]).confirm("pv", "k").catch(e => e);
    expect(error).toBeInstanceOf(TrainingApiError);
    expect(error.findings).toEqual([finding]);
    expect(trainingErrorMessage(error)).toBe("Tổng 32 tín chỉ vượt mức tối đa 30 tín chỉ. (CREDITS_ABOVE_MAX)");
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

  it("places times on the HUCE 15-period table (periods 3 and 9 are 40 minutes, period 11 is 45)", () => {
    const huce = PERIOD_SETS.HUCE_15;
    expect(huce).toHaveLength(15);
    expect(huce[2]).toEqual({ no: 3, starts: "08:30", ends: "09:10" });
    expect(huce[10]).toEqual({ no: 11, starts: "16:20", ends: "17:05" });
    expect(spanPeriods(huce, "06:30", "08:15")).toEqual([1, 2]);
    expect(spanPeriods(PERIOD_SETS.DEMO_CA4, "13:00", "15:25")).toEqual([3, 3]);
    expect(spanPeriods(huce, "21:00", "22:00")).toBeNull();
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
