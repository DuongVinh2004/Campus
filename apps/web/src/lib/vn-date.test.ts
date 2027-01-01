import { expect, it } from "vitest";
import { addDays, agoText, clock, dayName, fullDate, minutesOf, momentText, slotText, vnDate, vnToday, whenIn, whenText, type Translate } from "./vn-date";
import { vi as messages } from "./i18n/vi";

const t: Translate = (key, vars) => String(messages[key]).replace(/\{(\w+)\}/g, (_, name) => String(vars?.[name]));
const NOW = Date.parse("2026-12-21T17:30:00Z"); // 00:30 on Tuesday 22/12 in Hanoi, still Monday in UTC

it("counts days on the Hanoi clock, whatever zone the browser is in", () => {
  expect(vnToday(NOW)).toBe("2026-12-22");
  expect(vnDate("2026-12-21T17:00:00Z")).toBe("2026-12-22");
  expect(clock("2026-12-21T17:05:00Z")).toBe("00:05");
  expect(minutesOf("2026-12-22T01:30:00Z")).toBe(510);
  expect(minutesOf("08:30")).toBe(510);
});

it("adds days across a month and a year", () => {
  expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  expect(addDays("2027-03-01", -1)).toBe("2027-02-28");
});

it("writes dates and slots the Vietnamese way", () => {
  expect(dayName("2026-12-22", t)).toBe("Thứ Ba 22/12");
  expect(dayName("2026-11-14 03:25:33.519006+00:00", t)).toBe("Thứ Bảy 14/11"); // as the database writes it
  expect(fullDate("2026-12-22")).toBe("22/12/2026");
  expect(fullDate("không rõ")).toBe("không rõ");
  expect(slotText("2026-12-22T07:00:00Z", "2026-12-22T09:00:00Z", t)).toBe("Thứ Ba 22/12, 14:00\u00a0–\u2060\u00a016:00");
  expect(momentText("2026-12-22T07:00:00Z", t)).toBe("Thứ Ba 22/12, 14:00");
});

it("says today and yesterday, and the year only when it is another one", () => {
  expect(whenText("2026-12-22T07:30:00+07:00", t, NOW)).toBe("Hôm nay, 07:30");
  expect(whenText("2026-12-21T09:05:00+07:00", t, NOW)).toBe("Hôm qua, 09:05");
  expect(whenText("2026-12-15T09:05:00+07:00", t, NOW)).toBe("Thứ Ba 15/12, 09:05");
  expect(whenText("2027-01-05T09:05:00+07:00", t, NOW)).toBe("05/01/2027, 09:05");
  expect(whenText(null, t, NOW)).toBe("");
  expect(whenText("không phải ngày", t, NOW)).toBe("");
});

it("starts in lower case inside a sentence", () => {
  expect(whenIn(new Date().toISOString(), t)).toMatch(/^hôm nay, \d\d:\d\d$/);
});

it("counts back within today, and names the day and the time before that", () => {
  const noon = Date.parse("2026-12-22T12:00:00+07:00");
  expect(agoText("2026-12-22T11:59:30+07:00", t, noon)).toBe("Vừa xong");
  expect(agoText("2026-12-22T12:05:00+07:00", t, noon)).toBe("Vừa xong"); // a clock that runs ahead
  expect(agoText("2026-12-22T11:55:00+07:00", t, noon)).toBe("5 phút trước");
  expect(agoText("2026-12-22T08:30:00+07:00", t, noon)).toBe("3 giờ trước");
  expect(agoText("2026-12-21T23:50:00+07:00", t, noon)).toBe("Hôm qua, 23:50");
  expect(agoText("2026-12-15T09:05:00+07:00", t, noon)).toBe("Thứ Ba 15/12, 09:05");
});
