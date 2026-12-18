// Exam season helpers on fixed dates of the demo semester (last lessons 18/12/2026, exams 05-16/01/2027), never today.
import { describe, expect, it } from "vitest";
import type { ScheduleItem } from "./campus-ops-api";
import { examSeasonExams, examSeasonWeek, vnDaysUntil, vnMondayEpoch } from "./exam-season";

const item = (id: string, kind: ScheduleItem["kind"], starts: string, ends: string): ScheduleItem => ({
  id, kind, course_code: "IT3090", course_name: id, starts_at: starts, ends_at: ends, location_label: "H3-204",
  instructor_display_name: "", note: "", source_system: "LOCAL_SYNTHETIC", editable: false,
});
const at = (iso: string) => new Date(iso).getTime();
const lesson = item("lesson", "CLASS", "2026-12-18T07:00:00+07:00", "2026-12-18T09:25:00+07:00");
const examJan5 = item("exam-0105", "EXAM", "2027-01-05T07:30:00+07:00", "2027-01-05T09:00:00+07:00");
const examJan9 = item("exam-0109", "EXAM", "2027-01-09T13:30:00+07:00", "2027-01-09T15:00:00+07:00");
const personal = item("personal", "PERSONAL", "2026-12-22T18:00:00+07:00", "2026-12-22T19:30:00+07:00");

describe("vnMondayEpoch", () => {
  it("is Monday 00:00 in Vietnam, whatever the hour or the browser's zone", () => {
    const monday = at("2026-12-21T00:00:00+07:00");
    expect(vnMondayEpoch(at("2026-12-21T00:00:00+07:00"))).toBe(monday);
    expect(vnMondayEpoch(at("2026-12-23T12:00:00+07:00"))).toBe(monday);
    expect(vnMondayEpoch(at("2026-12-27T23:59:00+07:00"))).toBe(monday); // Sunday night still belongs to that week
    expect(vnMondayEpoch(at("2026-12-20T23:59:00+07:00"))).toBe(at("2026-12-14T00:00:00+07:00"));
    expect(vnMondayEpoch(at("2027-01-01T08:00:00+07:00"))).toBe(at("2026-12-28T00:00:00+07:00")); // across the new year
  });
});

describe("vnDaysUntil", () => {
  it("counts Vietnam calendar days, not 24-hour spans", () => {
    expect(vnDaysUntil(examJan5.starts_at, at("2026-12-21T10:00:00+07:00"))).toBe(15);
    expect(vnDaysUntil(examJan5.starts_at, at("2027-01-04T23:30:00+07:00"))).toBe(1);
    expect(vnDaysUntil(examJan5.starts_at, at("2027-01-05T06:00:00+07:00"))).toBe(0);
  });
});

describe("examSeasonWeek", () => {
  const weekOfDec21 = at("2026-12-21T00:00:00+07:00");

  it("moves an empty week to the week of the nearest exam", () => {
    expect(examSeasonWeek([], [examJan9, examJan5], weekOfDec21)).toBe(at("2027-01-04T00:00:00+07:00"));
  });

  it("does not count personal events as lessons", () => {
    expect(examSeasonWeek([personal], [personal, examJan5], weekOfDec21)).toBe(at("2027-01-04T00:00:00+07:00"));
  });

  it("stays on a week with a lesson or an exam, or when no exam lies ahead", () => {
    expect(examSeasonWeek([lesson], [examJan5], at("2026-12-14T00:00:00+07:00"))).toBeNull();
    expect(examSeasonWeek([examJan5], [examJan5, examJan9], at("2027-01-04T00:00:00+07:00"))).toBeNull();
    expect(examSeasonWeek([], [personal], weekOfDec21)).toBeNull();
    expect(examSeasonWeek([], [], weekOfDec21)).toBeNull();
  });
});

describe("examSeasonExams", () => {
  it("lists the exams ahead, soonest first, once no lesson is left", () => {
    expect(examSeasonExams([examJan9, personal, examJan5], at("2026-12-21T10:00:00+07:00")).map((e) => e.id))
      .toEqual(["exam-0105", "exam-0109"]);
  });

  it("is empty in term time, and drops an exam already over", () => {
    expect(examSeasonExams([lesson, examJan5], at("2026-12-18T06:00:00+07:00"))).toEqual([]);
    expect(examSeasonExams([examJan5, examJan9], at("2027-01-05T10:00:00+07:00")).map((e) => e.id)).toEqual(["exam-0109"]);
  });
});
