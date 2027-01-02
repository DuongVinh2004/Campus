// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { scheduleApi } from "@/lib/campus-ops-api";

let query = "";
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(query), useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/schedule" }));
import { WeekSchedule } from "./WeekSchedule";

const item = (over: object) => ({ id: "x", kind: "CLASS", course_code: "IT3170", course_name: "Mạng máy tính", starts_at: "2027-02-18T00:30:00+00:00", ends_at: "2027-02-18T03:00:00+00:00",
  location_label: "H3-201", instructor_display_name: "Cô A", note: "", source_system: "SIMULATED", editable: false, ...over });
const held = { starts_at: "2027-02-24T05:30:00+00:00", ends_at: "2027-02-24T08:00:00+00:00", location_label: "H1-102" };
let list: ReturnType<typeof vi.spyOn>;
const answer = (items: object[], off: object[]) => list.mockResolvedValue({ items, not_held: off, page: { next_cursor: null, has_more: false, limit: 1 }, sources: [] } as never);

beforeEach(() => { query = "date=2027-02-18"; list = vi.spyOn(scheduleApi, "list"); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("opens the week the address names and follows a notice to another one", async () => {
  answer([], []);
  const { rerender } = render(<WeekSchedule />);
  await waitFor(() => expect(list.mock.calls.some((call: unknown[]) => call[0] === "2027-02-15T00:00:00+07:00")).toBe(true));
  query = "date=2027-03-04";
  rerender(<WeekSchedule />);
  await waitFor(() => expect(list.mock.calls.some((call: unknown[]) => call[0] === "2027-03-01T00:00:00+07:00")).toBe(true));
});

it("leaves the day out of the address once the reader has gone on, so the same notice opens it again", async () => {
  answer([], []);
  window.history.replaceState(null, "", "/schedule?date=2027-02-18");
  render(<WeekSchedule />);
  await waitFor(() => expect(list.mock.calls.some((call: unknown[]) => call[0] === "2027-02-15T00:00:00+07:00")).toBe(true));
  expect(window.location.search).toBe("?date=2027-02-18");
  fireEvent.click(screen.getByRole("button", { name: "Tuần sau" }));
  await waitFor(() => expect(window.location.search).toBe(""));
});

it("keeps a session that is off in its place, says when it is made up and leads there", async () => {
  answer([], [item({ id: "off:1", not_held: true, made_up: true, held })]);
  render(<WeekSchedule />);
  const entry = await screen.findByTestId("schedule-event-off:1");
  expect(entry.textContent).toContain("Nghỉ, học bù ngày 24/02");
  expect(entry.textContent).not.toContain("H3-201");
  fireEvent.click(within(entry).getByRole("button"));
  const sheet = await screen.findByTestId("event-detail");
  expect(sheet.textContent).toContain("H1-102");
  fireEvent.click(within(sheet).getByRole("button", { name: "Xem buổi đó" }));
  await waitFor(() => expect(list.mock.calls.some((call: unknown[]) => call[0] === "2027-02-22T00:00:00+07:00")).toBe(true));
});

it("tells a made-up session from an ordinary one, and a session without a new day, and never calls that a clash", async () => {
  answer([item({ id: "a", planned_at: "2027-02-10T00:30:00+00:00", made_up: true })], [item({ id: "off:2", course_name: "Học máy", not_held: true, made_up: false, held: null })]);
  render(<WeekSchedule />);
  expect((await screen.findByTestId("schedule-event-a")).textContent).toContain("Bù cho buổi 10/02");
  expect(screen.getByTestId("schedule-event-off:2").textContent).toContain("Nghỉ, chưa có buổi bù");
  expect(screen.queryByTestId("schedule-conflict-a")).toBeNull();
});
