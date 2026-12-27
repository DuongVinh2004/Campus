// 2026-12-15: students search their history, open archived conversations, and rename, pin or archive one through the
// server's signed preview + confirmation (only the metadata changes).
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { ConversationHistory } from "./ConversationHistory";

const id = "019a0000-0000-7000-8000-000000000001";
const ok = (body: unknown) => ({ ok: true, status: 200, json: async () => body }) as Response;
const list = (items: unknown[]) => ok({ items, page: { has_more: false, next_cursor: null, limit: 20 } });
const preview = ok({ normalized_payload: "{\"namespace\":\"conversation_metadata\"}", confirmation_token: "signed", expires_at: "x", effect: "actor_state_only" });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("renames through a preview and an explicit confirmation, then reloads the list", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(list([{ id, title: "Hỏi học phí", version: 0 }]))
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce(ok({ saved: true }))
    .mockResolvedValueOnce(list([{ id, title: "Học phí kỳ 2", version: 1 }]));
  render(<ConversationHistory activeId={null} revision={0} />);
  fireEvent.click(await screen.findByRole("button", { name: "Tùy chọn cho Hỏi học phí" }));
  fireEvent.click(screen.getByRole("button", { name: "Đổi tên" }));
  fireEvent.change(screen.getByLabelText("Tên mới"), { target: { value: "Học phí kỳ 2" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
  expect(await screen.findByRole("link", { name: "Học phí kỳ 2" })).toBeDefined();
  const [previewUrl, previewInit] = fetcher.mock.calls[1];
  expect(previewUrl).toContain(`/v1/assistant/conversations/${id}:preview`);
  const body = JSON.parse(String(previewInit?.body));
  expect(body).toMatchObject({ title: "Học phí kỳ 2", pinned: false, archived: false, expected_version: 0 });
  expect(body.client_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-7/);
  const [confirmUrl, confirmInit] = fetcher.mock.calls[2];
  expect(confirmUrl).toContain("/v1/assistant/conversations:confirm");
  expect(JSON.parse(String(confirmInit?.body))).toEqual({ normalized_payload: "{\"namespace\":\"conversation_metadata\"}", confirmation_token: "signed", confirmed: true });
});

it("asks before archiving and shows archived conversations on request", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(list([{ id, title: "Lịch thi", version: 2, pinned: true }]))
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce(ok({ saved: true }))
    .mockResolvedValueOnce(list([]))
    .mockResolvedValueOnce(list([{ id, title: "Lịch thi", version: 3, archived: true }]));
  render(<ConfirmProvider><ConversationHistory activeId={null} revision={0} /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Tùy chọn cho Lịch thi" }));
  fireEvent.click(screen.getByRole("button", { name: "Lưu trữ" }));
  expect(fetcher).toHaveBeenCalledTimes(1); // only the question is shown so far
  const card = await screen.findByRole("dialog");
  expect(within(card).getByText(/Nội dung được giữ nguyên/)).toBeDefined();
  fireEvent.click(within(card).getByRole("button", { name: "Lưu trữ" }));
  await screen.findByText(/^Chưa có hội thoại nào/);
  expect(JSON.parse(String(fetcher.mock.calls[1][1]?.body))).toMatchObject({ archived: true, pinned: true, expected_version: 2 });
  fireEvent.click(screen.getByRole("button", { name: "Xem hội thoại đã lưu trữ" }));
  expect(await screen.findByRole("link", { name: "Lịch thi" })).toBeDefined();
  expect(fetcher.mock.calls[4][0]).toContain("&archived=true");
  fireEvent.click(screen.getByRole("button", { name: "Tùy chọn cho Lịch thi" }));
  expect(screen.getByRole("button", { name: "Khôi phục" })).toBeDefined();
  expect(screen.queryByRole("button", { name: "Ghim lên đầu" })).toBeNull();
});

it("searches by title", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(list([{ id, title: "Hỏi học phí", version: 0 }]))
    .mockResolvedValueOnce(list([]));
  render(<ConversationHistory activeId={null} revision={0} />);
  await screen.findByRole("link", { name: "Hỏi học phí" });
  fireEvent.change(screen.getByLabelText("Tìm trong lịch sử"), { target: { value: "ký túc xá" } });
  await screen.findByText("Không có hội thoại nào khớp.");
  expect(fetcher.mock.calls[1][0]).toContain(`&title=${encodeURIComponent("ký túc xá")}`);
});

it("offers no actions when the server does not report metadata versions", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(list([{ id, title: "Cũ" }]));
  render(<ConversationHistory activeId={null} revision={0} />);
  await screen.findByRole("link", { name: "Cũ" });
  expect(screen.queryByRole("button", { name: /Tùy chọn/ })).toBeNull();
});

it("keeps the list and says so when a change is refused", async () => {
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(list([{ id, title: "Hỏi học phí", version: 0 }]))
    .mockResolvedValueOnce({ ok: false, status: 409, json: async () => ({}) } as Response);
  render(<ConversationHistory activeId={null} revision={0} />);
  fireEvent.click(await screen.findByRole("button", { name: "Tùy chọn cho Hỏi học phí" }));
  fireEvent.click(screen.getByRole("button", { name: "Ghim lên đầu" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Chưa lưu được thay đổi");
  expect(screen.getByRole("link", { name: "Hỏi học phí" })).toBeDefined();
});

it("goes on from the version it has now after a change whose answer never came", async () => {
  const fetcher = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(list([{ id, title: "Hỏi học phí", version: 0 }]))
    .mockResolvedValueOnce(preview)
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce(list([{ id, title: "Học phí", version: 1 }]))
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce(ok({ saved: true }))
    .mockResolvedValueOnce(list([{ id, title: "Học phí kỳ 2", version: 2 }]));
  render(<ConversationHistory activeId={null} revision={0} />);
  fireEvent.click(await screen.findByRole("button", { name: "Tùy chọn cho Hỏi học phí" }));
  fireEvent.click(screen.getByRole("button", { name: "Đổi tên" }));
  fireEvent.change(screen.getByLabelText("Tên mới"), { target: { value: "Học phí" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Chưa lưu được thay đổi");
  await waitFor(() => expect(screen.getByRole("button", { name: "Lưu" })).toBeEnabled());
  fireEvent.change(screen.getByLabelText("Tên mới"), { target: { value: "Học phí kỳ 2" } });
  fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
  expect(await screen.findByRole("link", { name: "Học phí kỳ 2" })).toBeDefined();
  expect(JSON.parse(String(fetcher.mock.calls[4][1]?.body))).toMatchObject({ title: "Học phí kỳ 2", expected_version: 1 });
});
