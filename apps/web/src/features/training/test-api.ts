// Test helper: a fake campus API for the training screens. Each route is "METHOD path-regex"; the handler gets the parsed
// body and returns a JSON value, or `{ status, body }` for an error. Every call is recorded (method, path, body, headers)
// so tests can assert the preview -> confirm sequence and the Idempotency-Key.
import { vi } from "vitest";

export interface Call { method: string; path: string; body: Record<string, unknown> | undefined; headers: Record<string, string> }
type Reply = unknown | { status: number; body: unknown };
export type Routes = Record<string, (body: Record<string, unknown> | undefined, path: string) => Reply>;

export function fakeApi(routes: Routes) {
  const calls: Call[] = [];
  const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path, body, headers: { ...(init?.headers as Record<string, string> | undefined) } });
    const key = Object.keys(routes).find(k => {
      const [m, pattern] = k.split(" ");
      return m === method && new RegExp(`^${pattern}$`).test(path);
    });
    if (!key) return new Response(JSON.stringify({ title: "Not Found", status: 404, detail: `Không có ${method} ${path}`, code: "NOT_FOUND" }), { status: 404 });
    const reply = routes[key](body, path) as Reply;
    if (reply && typeof reply === "object" && "status" in (reply as object) && "body" in (reply as object)) {
      const { status, body: errorBody } = reply as { status: number; body: unknown };
      return new Response(JSON.stringify(errorBody), { status, headers: { "Content-Type": "application/problem+json" } });
    }
    return new Response(JSON.stringify(reply ?? {}), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  return { calls, spy, writes: () => calls.filter(c => c.method !== "GET") };
}

export const preview = (over: Record<string, unknown> = {}) => ({
  preview_id: "pv-1", action: "x", label: "x", findings: [], effects: ["Một việc sẽ làm."], can_confirm: true, expires_at: "2026-12-21T10:10:00+00:00", ...over,
});

export const term = (over: Record<string, unknown> = {}) => ({
  id: "t1", year_id: "y1", code: "HK2", name: "Học kỳ II", kind: "MAIN", starts_on: "2027-01-11", ends_on: "2027-05-16",
  teaching_weeks: 15, exam_weeks: 3, period_set: "HUCE_15", status: "PLANNING", published_at: null, first_week: 24,
  day_notes: { "2027-02-16": "Nghỉ Tết Nguyên đán" }, rounds: [], ...over,
});

export const year = (over: Record<string, unknown> = {}) => ({
  id: "y1", code: "2026-2027", name: "Kế hoạch năm học 2026–2027", starts_on: "2026-08-03", week1_monday: "2026-08-03", status: "DRAFT",
  submitted_at: null, terms: [term()], ...over,
});

export const section = (over: Record<string, unknown> = {}) => ({
  id: "s1", term_id: "t1", course_code: "IT3090", course_name: "Cơ sở dữ liệu", credits: 3, department_code: "CNPM", section_code: "IT3090-01",
  capacity: 60, active: 12, seats_left: 48, delivery: "ONSITE", concentrated: 0, target_classes: ["71KHMT1"], lecturer_subject_id: null,
  lecturer_name: null, status: "DRAFT", from_wishes: 0,
  meetings: [{ id: "m1", section_id: "s1", code: "B1", weekday: 0, period_from: 1, period_to: 3, room_code: "H3-204", weeks: [24, 25, 26], kind: "LT" }],
  exams: [], ...over,
});
