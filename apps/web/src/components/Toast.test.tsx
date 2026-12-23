import React from "react";
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ToastProvider, useToast } from "./Toast";

afterEach(cleanup);
function Buttons() {
  const { addToast } = useToast();
  return <><button onClick={() => addToast("Đã lưu lịch.")}>a</button><button onClick={() => addToast("Chưa lưu được.", "error")}>b</button></>;
}

it("replaces the same words instead of stacking them, and keeps different ones", () => {
  render(<ToastProvider><Buttons /></ToastProvider>);
  fireEvent.click(screen.getByText("a")); fireEvent.click(screen.getByText("a"));
  expect(screen.getAllByText("Đã lưu lịch.")).toHaveLength(1);
  fireEvent.click(screen.getByText("b"));
  expect(screen.getByText("Đã lưu lịch.")).toBeTruthy(); expect(screen.getByText("Chưa lưu được.")).toBeTruthy();
});
