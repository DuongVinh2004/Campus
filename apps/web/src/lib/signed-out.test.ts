import { beforeEach, expect, it } from "vitest";
import { deskDraftKey, forgetOthers, forgetPerson } from "./signed-out";

const tutor = (actor: string) => `campus247.lecture-tutor.v1:${actor}:v1`;
beforeEach(() => {
  window.localStorage.clear(); window.sessionStorage.clear();
  for (const actor of ["an", "binh"]) { window.localStorage.setItem(tutor(actor), "[]"); window.sessionStorage.setItem(deskDraftKey(actor), "{}"); }
  window.localStorage.setItem("campus247_theme_v2", "dark");
});

it("leaves nothing of the person behind after a sign-out, and keeps the theme", () => {
  window.sessionStorage.setItem("campus:handover-question", "câu hỏi");
  forgetPerson();
  expect(Object.keys(window.localStorage)).toEqual(["campus247_theme_v2"]);
  expect(window.sessionStorage).toHaveLength(0);
});

it("drops what another account left when its session ended without a sign-out", () => {
  forgetOthers("binh");
  expect(window.localStorage.getItem(tutor("an"))).toBeNull();
  expect(window.localStorage.getItem(tutor("binh"))).toBe("[]");
  expect(window.sessionStorage.getItem(deskDraftKey("an"))).toBeNull();
  expect(window.sessionStorage.getItem(deskDraftKey("binh"))).toBe("{}");
});
