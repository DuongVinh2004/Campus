import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  list: vi.fn(), draft: vi.fn(), rule: vi.fn(), createDraft: vi.fn(), updateDraft: vi.fn(), validate: vi.fn(),
  discardDraft: vi.fn(), review: vi.fn(), publishPreview: vi.fn(), retirePreview: vi.fn(), confirm: vi.fn(),
}));
vi.mock("../../lib/policy-rules-api", () => ({ policyRulesApi: api }));

import { ShellActorContext } from "@/lib/shell-actor";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { PolicyRulesAdmin as Admin } from "./PolicyRulesAdmin";
const PolicyRulesAdmin = () => <ConfirmProvider><Admin /></ConfirmProvider>;

const list = {
  stale: 1,
  rules: [{ rule_id: "attendance-requirement", version: 1, topic: "ATTENDANCE_REQUIREMENT", status: "STALE", label: "Đủ điều kiện dự thi", release_id: "r", published_at: "2026-11-26T00:00:00Z", published_by: "a" }],
  drafts: [{ id: "d1", rule_id: "attendance-requirement", topic: "ATTENDANCE_REQUIREMENT", origin: "MODEL_CANDIDATE", row_version: 1, author: "c", updated_at: "2026-11-26T00:00:00Z", label: "Đủ điều kiện dự thi", approved: false }],
};
const source = { target: "c1", path: "Điều 9 > Khoản 3", quote: "vượt quá 20% thời lượng", verbatim: true, now: null };
const draft = { ...list.drafts[0], status: "OPEN", body: { rule_id: "attendance-requirement" }, sources: [source], can_review: true, can_publish: true, reviews: [], issues: [], vector_count: 24, mismatches: [] };

beforeEach(() => { Object.values(api).forEach((f) => f.mockReset()); api.list.mockResolvedValue(list); api.draft.mockResolvedValue(draft); });
afterEach(cleanup);

describe("PolicyRulesAdmin", () => {
  const as = (roles: string[], loaded = true) =>
    <ShellActorContext.Provider value={{ loaded, roles }}><PolicyRulesAdmin /></ShellActorContext.Provider>;

  it("sends nothing while the account is loading or when its role may not read rules", () => {
    const view = render(as([], false));
    expect(api.list).not.toHaveBeenCalled();
    view.rerender(as(["STAFF"]));
    expect(screen.getByRole("alert").textContent).toContain("Trang này dành cho quản trị tri thức");
    expect(api.list).not.toHaveBeenCalled();
  });

  it.each(["KNOWLEDGE_ADMIN", "KNOWLEDGE_CONTRIBUTOR", "SYSTEM_ADMIN"])("lets a %s read the rules", async (role) => {
    render(as([role]));
    expect((await screen.findAllByText("Đủ điều kiện dự thi")).length).toBeGreaterThan(0);
  });

  it("lists rules with a plain status, warns about stale ones and opens a draft with its checks", async () => {
    render(<PolicyRulesAdmin />);
    expect(await screen.findByText("1 luật cần rà lại vì đoạn quy chế được trích đã thay đổi.")).toBeTruthy();
    expect(screen.getByText("Cần rà lại")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mở để duyệt" }));
    expect(await screen.findByText(/24 trường hợp thử đều đúng/)).toBeTruthy();
    expect(screen.getByText(/Trợ lý AI soạn từ quy chế, cập nhật/)).toBeTruthy();
  });

  it("asks for a note of at least 8 characters before a verdict is recorded", async () => {
    api.review.mockResolvedValue({});
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    const record = await screen.findByRole("button", { name: "Lưu kết luận" });
    fireEvent.click(record);
    expect(screen.getByRole("alert").textContent).toContain("ít nhất 8 ký tự");
    expect(api.review).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Bạn đã đối chiếu những gì"), { target: { value: "đã đối chiếu khoản 3" } });
    fireEvent.click(screen.getByLabelText("Cần thêm nguồn"));
    fireEvent.click(record);
    await waitFor(() => expect(api.review).toHaveBeenCalledWith("d1", "needs_source", "đã đối chiếu khoản 3"));
  });

  it("publishes only after the change is shown and confirmed", async () => {
    const preview = { preview_id: "p1", confirmation_token: "t", expires_at: "2026-11-26T01:00:00Z", change: { rule_id: "attendance-requirement", version: 2, vectors: 24, supersedes_version: 1 } };
    api.draft.mockResolvedValue({ ...draft, approved: true });
    api.publishPreview.mockResolvedValue(preview);
    api.confirm.mockResolvedValue({ rule_id: "attendance-requirement", version: 2, status: "PUBLISHED" });
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    fireEvent.click(await screen.findByRole("button", { name: "Công bố luật" }));
    const dialog = await screen.findByRole("dialog", { name: "Công bố luật này?" });
    expect(dialog.textContent).toContain("2, thay phiên bản 1");
    expect(api.confirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Công bố" }));
    expect(await screen.findByText("Đã công bố.")).toBeTruthy();
    expect(api.confirm).toHaveBeenCalledWith(preview);
  });

  it("shows the reviewer the words of the regulation, and the clause as it reads now when they changed", async () => {
    api.draft.mockResolvedValue({ ...draft, sources: [source, { ...source, target: "c2", quote: "không quá 24 tín chỉ", verbatim: false, now: "Khoản 1: không quá 20 tín chỉ" }] });
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    const quotes = await screen.findByRole("list", { name: "Căn cứ nguyên văn" });
    expect(quotes.textContent).toContain("vượt quá 20% thời lượng");
    expect(quotes.textContent).toContain("Điều 9, Khoản 3");
    expect(quotes.textContent).toContain("Quy chế hiện ghi:Khoản 1: không quá 20 tín chỉ");
  });

  it("keeps the review form from the person whose words the draft is, and publishing until it is approved", async () => {
    api.draft.mockResolvedValue({ ...draft, can_review: false });
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    expect(await screen.findByText("Bạn đã soạn hoặc sửa bản nháp này, nên cần người khác duyệt.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Lưu kết luận" })).toBeNull();
    expect((screen.getByRole("button", { name: "Công bố luật" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("drops a draft only after asking", async () => {
    api.discardDraft.mockResolvedValue({ id: "d1", status: "DISCARDED" });
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    fireEvent.click(await screen.findByRole("button", { name: "Bỏ bản nháp" }));
    const dialog = await screen.findByRole("dialog", { name: "Bỏ bản nháp này?" });
    expect(api.discardDraft).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Bỏ bản nháp" }));
    await waitFor(() => expect(api.discardDraft).toHaveBeenCalledWith("d1"));
  });

  it("starts a revision of a rule that has to be looked at again", async () => {
    api.rule.mockResolvedValue({ rule_id: "attendance-requirement", sources: [source], versions: [{ version: 1, status: "STALE", published_at: null }],
      current: { version: 1, status: "STALE", body: { rule_id: "attendance-requirement", conclusion: { label: "Đủ điều kiện dự thi" } }, published_at: null, published_by: null, release_id: null } });
    api.createDraft.mockResolvedValue({ id: "d1", row_version: 1 });
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: /^Xem/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Soạn bản sửa" }));
    await waitFor(() => expect(api.createDraft).toHaveBeenCalledWith({ rule_id: "attendance-requirement", conclusion: { label: "Đủ điều kiện dự thi" } }));
    expect(await screen.findByRole("region", { name: "Bản nháp Đủ điều kiện dự thi" })).toBeTruthy();
  });

  it("checks the saved draft again without touching the words in the box, and says which of the two it checked", async () => {
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    const box = (await screen.findAllByLabelText("Nội dung luật (JSON)"))[0] as HTMLTextAreaElement, mine = '{ "rule_id": "attendance-requirement", "description": "sửa" }';
    fireEvent.change(box, { target: { value: mine } });
    api.validate.mockResolvedValue({});
    api.draft.mockResolvedValue({ ...draft, row_version: 2, body: { rule_id: "attendance-requirement", description: "người khác sửa" } });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));
    expect(await screen.findByText(/Đã kiểm tra lại bản đã lưu/)).toBeTruthy();
    expect(box.value).toBe(mine);
    expect(screen.getByText(/chưa tính phần bạn đang sửa/)).toBeTruthy();
    // The other person's change is not written over without a word: the save still names the version these words started from.
    api.updateDraft.mockResolvedValue({ id: "d1", row_version: 3 });
    api.draft.mockResolvedValue({ ...draft, row_version: 3, body: JSON.parse(mine) });
    fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" }));
    await waitFor(() => expect(api.updateDraft).toHaveBeenCalledWith("d1", JSON.parse(mine), 1));
    await waitFor(() => expect(screen.queryByText(/chưa tính phần bạn đang sửa/)).toBeNull());
  });

  it("goes on from the version it has just saved, also when more was typed meanwhile or it could not be read again", async () => {
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    const box = (await screen.findAllByLabelText("Nội dung luật (JSON)"))[0], body = (n: number) => ({ rule_id: "attendance-requirement", description: `lần ${n}` });
    api.updateDraft.mockImplementation(async (_id: string, _body: unknown, version: number) => ({ id: "d1", row_version: version + 1 }));
    api.draft.mockRejectedValue(new Error("mất mạng"));
    for (const n of [1, 2]) {
      fireEvent.change(box, { target: { value: JSON.stringify(body(n)) } });
      fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" }));
      await waitFor(() => expect(api.updateDraft).toHaveBeenCalledTimes(n));
      expect(api.updateDraft).toHaveBeenLastCalledWith("d1", body(n), n);
      await waitFor(() => expect(screen.getByRole("button", { name: "Lưu bản nháp" })).toBeEnabled());
    }
  });

  it("refuses a draft body that is not JSON without calling the API", async () => {
    render(<PolicyRulesAdmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Mở để duyệt" }));
    fireEvent.change((await screen.findAllByLabelText("Nội dung luật (JSON)"))[0], { target: { value: "{ không hợp lệ" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu bản nháp" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Nội dung không phải JSON hợp lệ.");
    expect(api.updateDraft).not.toHaveBeenCalled();
  });
});
