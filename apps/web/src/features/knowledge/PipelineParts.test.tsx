import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DocumentReading, WorkerNotice } from "./PipelineParts";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("says nothing about a worker that runs normally or has never reported", () => {
  const { container, rerender } = render(<WorkerNotice worker={{ running: true, state: "IDLE", label: "", seen_at: null }} />);
  expect(container.textContent).toBe("");
  rerender(<WorkerNotice />);
  expect(container.textContent).toBe("");
});

it("shows the text of every page, marks recognised pages, and closes again", async () => {
  const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ pages: [
    { page: 1, text: "Điều 1. Học phí 583.000 đồng.", read_by: "tesseract", ocr_confidence: 0.914 }, { page: 2, text: "Điều 2." }, { page: 3, text: " " }] })));
  render(<DocumentReading versionId="v1" filename="a.pdf" />);
  fireEvent.click(screen.getByRole("button", { name: "Xem chữ hệ thống đọc được" }));
  const region = await screen.findByRole("region", { name: "Chữ đọc được từ a.pdf" });
  expect(fetched.mock.calls[0][0]).toBe("/v1/knowledge/platform/versions/v1/rendition?part=text");
  expect(region.textContent).toContain("Trang 1 · chữ do máy nhận dạng, độ tin cậy 91%");
  expect(region.textContent).toContain("583.000");
  expect(region.textContent).toContain("(trang không có chữ)");
  fireEvent.click(screen.getByRole("button", { name: "Đóng bản đọc được" }));
  await waitFor(() => expect(screen.queryByRole("region")).toBeNull());
});

it("shows the server's reason when the text cannot be opened", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Chưa có artifact này." }), { status: 404 }));
  render(<DocumentReading versionId="v1" filename="a.pdf" />);
  fireEvent.click(screen.getByRole("button", { name: "Xem chữ hệ thống đọc được" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Chưa có artifact này.");
});
