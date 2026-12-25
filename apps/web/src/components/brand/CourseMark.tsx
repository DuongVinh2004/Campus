import React from "react";

const TONES = 5;
const SMALL_WORDS = /^(và|của|cho|về|trong|theo|the|of|and|for|in|to)$/i;

/** Two letters for a course: the first of its first two words that say something. "Nhập môn phần mềm" is NM, "Toán 1" is T1. */
export function courseLetters(name: string): string {
  const words = name.normalize("NFC").split(/[^\p{L}\p{N}]+/u).filter(word => word && !SMALL_WORDS.test(word));
  return (words.length > 1 ? [...words[0]][0] + [...words[1]][0] : [...(words[0] ?? "")].slice(0, 2).join("")).toLocaleUpperCase("vi");
}

/** The same course has the same colour on every page and every device: it is worked out from the name. */
export function courseTone(name: string): number {
  let sum = 7;
  for (const char of name.normalize("NFC").trim().toLocaleLowerCase("vi")) sum = (sum * 31 + char.codePointAt(0)!) % 100_003;
  return sum % TONES;
}

/** The mark of a course beside its name, so that one class is found again in a list at a glance. The name says the same in words. */
export function CourseMark({ name, large = false }: { name: string; large?: boolean }) {
  return <span className="course-mark" data-tone={courseTone(name)} data-large={large || undefined} aria-hidden="true">{courseLetters(name)}</span>;
}
