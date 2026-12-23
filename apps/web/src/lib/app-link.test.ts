import { expect, it } from "vitest";
import { appLink } from "./app-link";

it("opens an announcement notice at the page that exists", () => {
  expect(appLink("/announcements/01a22286-c8b9-7d9d-bf95-b984da964b80")).toBe("/announcements?id=01a22286-c8b9-7d9d-bf95-b984da964b80");
});

it("keeps the other addresses and refuses anything outside the app", () => {
  expect(appLink("/announcements/manage")).toBe("/announcements/manage");
  expect(appLink("/tickets?id=x")).toBe("/tickets?id=x");
  for (const link of ["https://outside.invalid/", "//outside.invalid/", "javascript:alert(1)", "", null, undefined]) expect(appLink(link)).toBeNull();
});
