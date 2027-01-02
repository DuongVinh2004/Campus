// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { CaseProgress } from "./CaseStatus";

afterEach(cleanup);

const steps = () => screen.getAllByRole("listitem").map(item => item.textContent);

it("shows no work of the office on a case withdrawn before anybody took it up", () => {
  render(<CaseProgress status="CANCELLED" taken={false} />);
  expect(steps()).toEqual(["Đã gửi", "Đã hủy"]);
  expect(screen.getAllByRole("listitem")[1].getAttribute("aria-current")).toBe("step");
});

it("keeps the step in between for a case the office worked on", () => {
  render(<CaseProgress status="CANCELLED" />);
  expect(steps()).toHaveLength(3);
  cleanup();
  render(<CaseProgress status="SUBMITTED" />);
  expect(screen.getAllByRole("listitem")[0].getAttribute("aria-current")).toBe("step");
});
