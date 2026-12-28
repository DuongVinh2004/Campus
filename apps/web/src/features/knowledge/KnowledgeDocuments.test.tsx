import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { KnowledgeDocuments, type PipelineItem } from "./KnowledgeDocuments";
import { leaveBy } from "@/components/shared/unsaved";
import { ShellActorContext } from "@/lib/shell-actor";

const item = (over: Partial<PipelineItem>): PipelineItem => ({
  version_id: "v1", title: "Quy định thử", filename: "a.txt", canonical_uri: "https://huce.edu.vn/a", mode: "REVIEW", origin: "UPLOAD", state: "AWAITING_REVIEW",
  label: "Chờ người duyệt", flags: [], checks: [{ name: "text", label: "Có nội dung chữ", ok: true, detail: "300 ký tự" }], error_code: null, error_detail: null,
  created_at: "2026-11-16T10:00:00Z", state_changed_at: "2026-11-16T10:00:00Z", usable_at: null, effective_from: null, review_note: null,
  can_approve: false, can_retry: false, can_reject: false, ...over });

let listing: { items: PipelineItem[]; totals?: Record<string, number>; generation: number; can_publish_directly: boolean };
let calls: Array<{ url: string; init?: RequestInit }>;
beforeEach(() => {
  calls = [];
  listing = { items: [], generation: 1, can_publish_directly: false };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    calls.push({ url: String(url), init });
    if (init?.method === "POST") return new Response(JSON.stringify({ mode: listing.can_publish_directly ? "DIRECT" : "REVIEW", version_id: "v9" }), { status: 202 });
    return new Response(JSON.stringify(listing));
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("a contributor can only send for approval: no direct publish option, button says Gửi duyệt", async () => {
  render(<KnowledgeDocuments />);
  expect(await screen.findByRole("button", { name: "Gửi duyệt" })).toBeTruthy();
  expect(screen.queryByText(/Đăng trực tiếp/)).toBeNull();
  expect(screen.queryByRole("checkbox")).toBeNull();
});

const inShell = (roles: string[], loaded = true) =>
  <ShellActorContext.Provider value={{ loaded, roles }}><KnowledgeDocuments /></ShellActorContext.Provider>;

it("cannot be sent before the account's publishing mode is known", async () => {
  let release: (value: Response) => void = () => undefined;
  vi.mocked(globalThis.fetch).mockImplementationOnce(() => new Promise<Response>((resolve) => { release = resolve; }));
  render(inShell(["KNOWLEDGE_CONTRIBUTOR"]));
  const waiting = screen.getByRole("button", { name: "Đang tải…" }) as HTMLButtonElement;
  expect(waiting.disabled).toBe(true);
  release(new Response(JSON.stringify(listing)));
  expect(await screen.findByRole("button", { name: "Gửi duyệt" })).toBeTruthy();
});

// Audit N7: the publishing choice used to appear when the listing came and pushed the rest of the page down (CLS 0.22).
it("draws the publishing choice from the shell's roles, before the listing comes", () => {
  vi.mocked(globalThis.fetch).mockImplementationOnce(() => new Promise<Response>(() => undefined));
  render(inShell(["KNOWLEDGE_ADMIN"]));
  expect(screen.getByRole("group", { name: "Cách đưa tài liệu vào hệ thống" })).toBeTruthy();
  expect(screen.getByRole("checkbox")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Đang tải…" })).toBeTruthy();
  expect(screen.getByRole("region", { name: "Tiến độ tài liệu" })).toBeTruthy();
});

it("draws nothing below the fields while neither the roles nor the listing are known", async () => {
  let release: (value: Response) => void = () => undefined;
  vi.mocked(globalThis.fetch).mockImplementationOnce(() => new Promise<Response>((resolve) => { release = resolve; }));
  render(inShell([], false));
  expect(screen.queryByRole("button", { name: "Đang tải…" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Tiến độ tài liệu" })).toBeNull();
  release(new Response(JSON.stringify(listing)));
  expect(await screen.findByRole("button", { name: "Gửi duyệt" })).toBeTruthy();
  expect(screen.getByRole("region", { name: "Tiến độ tài liệu" })).toBeTruthy();
});

const fillIn = (container: HTMLElement, file = new File(["nội dung"], "a.txt", { type: "text/plain" })) => {
  for (const [name, value] of [["title", "Quy định thử"], ["owner_unit", "Phòng thử"], ["canonical_uri", "https://huce.edu.vn/a"]])
    fireEvent.change(container.querySelector(`input[name="${name}"]`)!, { target: { value } });
  fireEvent.change(container.querySelector('input[name="effective_from"]')!, { target: { value: "2026-11-01T00:00" } });
  fireEvent.change(container.querySelector('input[name="file"]')!, { target: { files: [file] } });
};

it("asks a direct publisher since when the document applies, and lets a sender leave that to the approver", async () => {
  listing.can_publish_directly = true;
  const { container } = render(<KnowledgeDocuments />);
  const button = await screen.findByRole("button", { name: "Đăng tài liệu" });
  fillIn(container);
  fireEvent.click(screen.getByRole("checkbox"));
  const day = container.querySelector('input[name="effective_from"]')!;
  fireEvent.change(day, { target: { value: "" } });
  fireEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toContain("ngày bắt đầu hiệu lực");
  expect(calls.some(c => c.init?.method === "POST")).toBe(false);
  fireEvent.click(screen.getByLabelText("Gửi một quản trị viên khác duyệt"));
  expect(day).not.toBeRequired();
});

it("approves a document without a date only once the approver has written the date down", async () => {
  listing = { items: [item({ can_approve: true, can_reject: true, flags: ["EFFECTIVE_FROM_ASSUMED"] })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  expect(await screen.findByText(/Chưa có ngày hiệu lực\. Người duyệt ghi ngày/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Duyệt kèm ghi chú" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Duyệt" }));
  const form = screen.getByRole("form", { name: "Ghi chú cho Quy định thử" });
  fireEvent.click(within(form).getByRole("button", { name: "Duyệt với ngày này" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.change(within(form).getByLabelText("Bắt đầu hiệu lực"), { target: { value: "2027-08-15" } });
  fireEvent.click(within(form).getByRole("button", { name: "Duyệt với ngày này" }));
  const card = await screen.findByRole("dialog", { name: "Duyệt và phát hành tài liệu?" });
  expect(card.textContent).toContain("15/08/2027");
  fireEvent.click(within(card).getByRole("button", { name: "Duyệt và phát hành" }));
  await waitFor(() => expect(calls.some(c => c.url.endsWith("/v1/approve"))).toBe(true));
  expect(JSON.parse(String(calls.find(c => c.url.endsWith("/v1/approve"))!.init!.body))).toEqual({ note: null, effective_from: "2027-08-15T00:00:00+07:00" });
});

it("a direct publisher must tick the attestation before anything is sent", async () => {
  listing.can_publish_directly = true;
  const { container } = render(<KnowledgeDocuments />);
  const button = await screen.findByRole("button", { name: "Đăng tài liệu" });
  fillIn(container);
  fireEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toContain("ô xác nhận văn bản chính thức");
  expect(calls.some(c => c.init?.method === "POST")).toBe(false);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  await waitFor(() => expect(calls.some(c => c.init?.method === "POST")).toBe(true));
});

it("sends publish_directly only after attestation and carries an idempotency key", async () => {
  listing.can_publish_directly = true;
  const { container } = render(<KnowledgeDocuments />);
  await screen.findByRole("button", { name: "Đăng tài liệu" });
  fireEvent.click(screen.getByRole("checkbox"));
  fillIn(container);
  fireEvent.submit(container.querySelector("form")!);
  await waitFor(() => expect(calls.some(c => c.init?.method === "POST")).toBe(true));
  const post = calls.find(c => c.init?.method === "POST")!;
  expect((post.init!.headers as Record<string, string>)["Idempotency-Key"]).toBeTruthy();
  const meta = JSON.parse(String((post.init!.body as FormData).get("metadata")));
  expect(meta.publish_directly).toBe(true); expect(meta.attested).toBe(true); expect(meta.canonical_uri.startsWith("https://")).toBe(true);
});

it("shows approve only where the API allows it and sends the note", async () => {
  listing = { items: [item({ can_approve: true, can_reject: true })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt kèm ghi chú" }));
  const form = screen.getByRole("form", { name: "Ghi chú cho Quy định thử" });
  fireEvent.change(within(form).getByLabelText("Ghi chú khi duyệt"), { target: { value: "Đã đối chiếu." } });
  fireEvent.click(within(form).getByRole("button", { name: "Duyệt kèm ghi chú" }));
  // The first click only asks, in a floating card: approving publishes to the chatbot.
  const card = await screen.findByRole("dialog", { name: "Duyệt và phát hành tài liệu?" });
  expect(calls.some(c => c.url.endsWith("/approve"))).toBe(false);
  fireEvent.click(within(card).getByRole("button", { name: "Quay lại" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Duyệt và phát hành" })).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Duyệt" }));
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt và phát hành" }));
  await waitFor(() => expect(calls.some(c => c.url.endsWith("/v1/knowledge/platform/documents/v1/approve"))).toBe(true));
  expect(JSON.parse(String(calls.find(c => c.url.endsWith("/approve"))!.init!.body))).toEqual({ note: "Đã đối chiếu." });
});

it("does not offer approve to the author or a contributor", async () => {
  listing = { items: [item({ can_approve: false })], generation: 1, can_publish_directly: false };
  render(<KnowledgeDocuments />);
  expect(await screen.findByText("Quy định thử")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Duyệt" })).toBeNull();
});

it("shows the failing check and a retry for a document that needs attention, and the usable time when active", async () => {
  listing = { items: [item({ state: "NEEDS_ATTENTION", label: "Cần xử lý", error_code: "CHECK_FAILED", error_detail: "Không trùng văn bản đang phát hành: trùng nội dung với «A»", can_retry: true, can_reject: true,
    checks: [{ name: "duplicate", label: "Không trùng văn bản đang phát hành", ok: false, detail: "trùng nội dung với «A»" }] }),
    item({ version_id: "v2", title: "Đã xong", state: "ACTIVE", label: "Chatbot đã dùng được", usable_at: "2026-11-16T10:05:00Z" })], generation: 2, can_publish_directly: true };
  render(<KnowledgeDocuments />);
  expect((await screen.findByRole("alert")).textContent).toContain("trùng nội dung");
  expect(screen.getByRole("button", { name: "Thử lại" })).toBeTruthy();
  expect(screen.getByText(/Trợ lý dùng được từ/)).toBeTruthy();
});

it("an administrator can revoke a published document, but only with a reason", async () => {
  listing = { items: [item({ state: "ACTIVE", label: "Chatbot đã dùng được", usable_at: "2026-11-16T10:05:00Z", can_revoke: true })], generation: 2, can_publish_directly: true };
  render(<KnowledgeDocuments />);
  fireEvent.click(await screen.findByRole("button", { name: "Thu hồi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Thu hồi tài liệu" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Lý do thu hồi");
  expect(calls.some(c => c.url.endsWith("/revoke"))).toBe(false);
  fireEvent.change(screen.getByLabelText("Lý do thu hồi"), { target: { value: "Đăng nhầm văn bản." } });
  fireEvent.click(screen.getByRole("button", { name: "Thu hồi tài liệu" }));
  await waitFor(() => expect(calls.some(c => c.url.endsWith("/v1/knowledge/platform/documents/v1/revoke"))).toBe(true));
});

it("submitting an empty form shows what is missing instead of doing nothing, and sends nothing", async () => {
  render(<KnowledgeDocuments />);
  fireEvent.click(await screen.findByRole("button", { name: "Gửi duyệt" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Tên tài liệu");
  expect(alert.textContent).toContain("Tệp PDF, Word (.docx) hoặc TXT");
  expect(calls.some((call) => call.init?.method === "POST")).toBe(false);
});

const posted = () => calls.filter(c => c.init?.method === "POST").map(c => JSON.parse(String((c.init!.body as FormData).get("metadata"))));

it("asks before a new version takes the place of the one the assistant uses, and sends the same request again only after a yes", async () => {
  vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => {
    calls.push({ url: String(url), init });
    if (init?.method !== "POST") return new Response(JSON.stringify(listing));
    return posted().at(-1).replace_existing ? new Response(JSON.stringify({ mode: "REVIEW", version_id: "v9" }), { status: 202 })
      : new Response(JSON.stringify({ code: "SOURCE_ALREADY_SERVED", detail: "Địa chỉ nguồn này đã có trong kho với tên «Quy định cũ»." }), { status: 409 });
  });
  const { container } = render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  const send = await screen.findByRole("button", { name: "Gửi duyệt" });
  fillIn(container, new File(["PK"], "moi.docx"));
  fireEvent.click(send);
  const card = await screen.findByRole("dialog", { name: "Thêm bản mới cho tài liệu đang dùng?" });
  expect(card.textContent).toContain("Quy định cũ");
  fireEvent.click(within(card).getByRole("button", { name: "Thay bằng bản mới" }));
  await waitFor(() => expect(posted().map(meta => meta.replace_existing)).toEqual([undefined, true]));
  const keys = calls.filter(c => c.init?.method === "POST").map(c => (c.init!.headers as Record<string, string>)["Idempotency-Key"]);
  expect(keys[0]).toBe(keys[1]);
});

it("tells how to save an old .doc file instead of sending it", async () => {
  const { container } = render(<KnowledgeDocuments />);
  const send = await screen.findByRole("button", { name: "Gửi duyệt" });
  fillIn(container, new File(["x"], "cu.doc"));
  fireEvent.click(send);
  expect((await screen.findByRole("alert")).textContent).toContain(".docx");
  expect(posted()).toEqual([]);
});

it("shows the step of a document in processing, and says when the background worker is off", async () => {
  Object.assign(listing, { items: [item({ state: "PROCESSING", label: "Đang xử lý tài liệu", progress: { percent: 40, label: "Đang nhận dạng chữ trên ảnh quét" } })],
    worker: { running: false, state: "STOPPED", label: "Bộ xử lý nền không chạy.", seen_at: "2026-12-22T10:00:00Z" } });
  render(<KnowledgeDocuments />);
  expect(await screen.findByText(/Đang nhận dạng chữ trên ảnh quét \(40%\)/)).toBeTruthy();
  expect(screen.getByText(/Bộ xử lý nền không chạy/).textContent).toContain("Lần cuối hoạt động");
});

it("a scanned document sent for direct publication waits at the approval step with what to compare", async () => {
  listing = { items: [item({ mode: "DIRECT", can_approve: true, can_read_text: true,
    checks: [{ name: "reading", label: "Đọc được đầy đủ nội dung tệp", ok: true, detail: "trang 1 là ảnh quét" }] })], generation: 1, can_publish_directly: true };
  render(<KnowledgeDocuments />);
  expect((await screen.findByText(/Cần đối chiếu/)).textContent).toContain("trang 1 là ảnh quét");
  expect(within(screen.getByRole("list", { name: "Các bước" })).getByText(/Duyệt/).getAttribute("aria-current")).toBe("step");
  expect(screen.getByRole("button", { name: "Xem chữ hệ thống đọc được" })).toBeTruthy();
});

// A crawl brings many notices at once (2026-12-22): the reviewer picks what they have read and answers one question.
it("approves the chosen documents together, but never a scan that has to be compared", async () => {
  const scan = [{ name: "reading", label: "Đọc được đầy đủ nội dung tệp", ok: true, detail: "trang 1 là ảnh quét" }];
  listing = { generation: 1, can_publish_directly: true, items: [
    item({ version_id: "v1", title: "Thông báo A", can_approve: true }), item({ version_id: "v2", title: "Thông báo B", can_approve: true }),
    item({ version_id: "v3", title: "Bản quét C", can_approve: true, checks: scan }), item({ version_id: "v4", title: "Đang dùng D", state: "ACTIVE" })] };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByText("Duyệt nhiều tài liệu cùng lúc (3 đang chờ)"));
  const box = (name: RegExp) => screen.getByRole("checkbox", { name }) as HTMLInputElement;
  expect(box(/Bản quét C/).disabled).toBe(true);
  expect(screen.queryByRole("checkbox", { name: /Đang dùng D/ })).toBeNull();
  expect((screen.getByRole("button", { name: "Duyệt 0 tài liệu đã chọn" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Chọn hết" }));
  expect(box(/Thông báo A/).checked && box(/Thông báo B/).checked && !box(/Bản quét C/).checked).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Duyệt 2 tài liệu đã chọn" }));
  const card = await screen.findByRole("dialog");
  expect(within(card).getByText("Thông báo B")).toBeTruthy();
  expect(calls.some(call => call.init?.method === "POST")).toBe(false);
  fireEvent.click(within(card).getByRole("button", { name: "Duyệt 2 tài liệu" }));
  await waitFor(() => expect(calls.filter(call => call.init?.method === "POST").map(call => call.url)).toEqual(
    ["/v1/knowledge/platform/documents/v1/approve", "/v1/knowledge/platform/documents/v2/approve"]));
});

it("names the documents that could not be approved and goes on with the others", async () => {
  listing = { generation: 1, can_publish_directly: true, items: [item({ version_id: "v1", title: "Bản cũ", can_approve: true }), item({ version_id: "v2", title: "Bản tốt", can_approve: true })] };
  const usual = vi.mocked(globalThis.fetch).getMockImplementation()!;
  vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => String(url).endsWith("/v1/approve")
    ? new Response(JSON.stringify({ code: "NEWER_VERSION_EXISTS", detail: "Tài liệu này đã có bản mới hơn." }), { status: 409 }) : usual(url, init));
  render(<KnowledgeDocuments />);
  fireEvent.click(await screen.findByText(/Duyệt nhiều tài liệu cùng lúc/));
  fireEvent.click(screen.getByRole("button", { name: "Chọn hết" }));
  fireEvent.click(screen.getByRole("button", { name: "Duyệt 2 tài liệu đã chọn" }));
  expect(await screen.findByText("Bản cũ: Tài liệu này đã có bản mới hơn.")).toBeTruthy();
  expect(calls.some(call => call.url.endsWith("/v2/approve"))).toBe(true);
});

it("shows what a new version changes, and closes the version it replaced", async () => {
  listing = { generation: 1, can_publish_directly: true, items: [
    item({ version_id: "v2", title: "Học phí", flags: ["NEW_VERSION_OF_SERVED"], can_compare: true }), item({ version_id: "v1", title: "Học phí", state: "SUPERSEDED", label: "Không còn dùng" })] };
  const usual = vi.mocked(globalThis.fetch).getMockImplementation()!;
  vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => String(url).endsWith("/documents/v2/changes")
    ? new Response(JSON.stringify({ against: { filename: "hoc-phi.txt", serving: true, created_at: "2026-12-01T00:00:00Z" }, cut: 0,
        changes: [{ removed: ["Khóa 68 | 498.000 đồng/tín chỉ"], added: ["Khóa 68 | 512.000 đồng/tín chỉ"] }] })) : usual(url, init));
  render(<KnowledgeDocuments />);
  const past = (await screen.findByText("Không còn dùng, đã từ chối hoặc thu hồi (1)")).closest("details")!;
  expect(within(past).getByText(/Trợ lý không dùng bản này/)).toBeTruthy();
  expect(screen.getAllByRole("list", { name: "Các bước" })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Xem thay đổi so với bản trước" }));
  const region = await screen.findByRole("region", { name: "Thay đổi của Học phí" });
  expect(region.textContent).toContain("So với bản trợ lý đang dùng: hoc-phi.txt");
  expect(region.querySelector("del")?.textContent).toBe("Khóa 68 | 498.000 đồng/tín chỉ");
  expect(region.querySelector("ins")?.textContent).toBe("Khóa 68 | 512.000 đồng/tín chỉ");
});

// A crawl of 250 pages (2026-12-22): the list holds 200, and what still waits must not be lost behind it.
it("says how many documents there are when the list holds only a part of them", async () => {
  listing = { generation: 1, can_publish_directly: true, totals: { AWAITING_REVIEW: 230, ACTIVE: 18, PROCESSING: 3, INDEXING: 2 }, items: [item({ can_approve: true })] };
  render(<KnowledgeDocuments />);
  const line = await screen.findByText(/253 tài liệu/);
  expect(line.textContent).toBe("253 tài liệu: 18 trợ lý đang dùng, 230 chờ duyệt, 5 đang chạy. Danh sách hiện 1 tài liệu, tài liệu còn dở được xếp trước. Dùng ô tìm kiếm để thấy các tài liệu khác.");
});

it("asks the server for the documents a person searches for, and says so when none matches", async () => {
  listing = { generation: 1, can_publish_directly: true, totals: { ACTIVE: 300 }, items: [item({ state: "ACTIVE", label: "Chatbot đã dùng được" })] };
  render(<KnowledgeDocuments />);
  const box = await screen.findByRole("searchbox", { name: "Tìm trong danh sách" });
  listing = { ...listing, items: [] };
  fireEvent.change(box, { target: { value: " học phí " } });
  expect(await screen.findByText("Không có tài liệu nào khớp “học phí”.")).toBeTruthy();
  expect(calls.at(-1)!.url).toBe("/v1/knowledge/platform/documents?q=h%E1%BB%8Dc%20ph%C3%AD");
  expect(screen.getByRole("searchbox")).toBeTruthy();  // still there to try other words
});

it("does not carry the note of an approval over into the reason of a withdrawal", async () => {
  listing = { items: [item({ can_approve: true, can_reject: true })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt kèm ghi chú" }));
  const form = screen.getByRole("form", { name: "Ghi chú cho Quy định thử" });
  fireEvent.change(within(form).getByLabelText("Ghi chú khi duyệt"), { target: { value: "Đã đối chiếu bản gốc" } });
  fireEvent.click(within(form).getByRole("button", { name: "Duyệt kèm ghi chú" }));
  listing = { ...listing, items: [item({ state: "ACTIVE", label: "Chatbot đã dùng được", can_revoke: true })] };
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt và phát hành" }));
  fireEvent.click(await screen.findByRole("button", { name: "Thu hồi" }));
  expect((screen.getByLabelText("Lý do thu hồi") as HTMLTextAreaElement).value).toBe("");
});

it("keeps the reason a decision was refused on the page when the list reloads", async () => {
  listing = { items: [item({ can_approve: true, can_reject: true })], generation: 1, can_publish_directly: true };
  vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => {
    calls.push({ url: String(url), init });
    if (init?.method === "POST") return new Response(JSON.stringify({ detail: "Đã có bản mới hơn đang dùng.", code: "NEWER_VERSION_EXISTS" }), { status: 409 });
    return new Response(JSON.stringify(listing));
  });
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt" }));
  fireEvent.click(await screen.findByRole("button", { name: "Duyệt và phát hành" }));
  await screen.findByText("Đã có bản mới hơn đang dùng.");
  const before = calls.filter(call => !call.init?.method).length;
  fireEvent.click(screen.getByRole("button", { name: "Tải lại" }));
  await waitFor(() => expect(calls.filter(call => !call.init?.method).length).toBeGreaterThan(before));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(screen.getByText("Đã có bản mới hơn đang dùng.")).toBeTruthy();
});

it("a version that waits for its date can be stopped, and says when it would replace a newer one", async () => {
  listing = { items: [item({ state: "WAITING_EFFECTIVE", label: "Chờ tới ngày hiệu lực", effective_from: "2030-01-01T00:00:00Z", can_reject: true, replaces_newer: true })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  expect((await screen.findByText(/hãy từ chối bản này/)).textContent).toContain("thêm sau bản này");
  expect(screen.getByRole("button", { name: "Từ chối" })).toBeTruthy();
});

it("a document with possible personal data is never ticked together with others, and the list says what an approval replaces", async () => {
  const personal = { name: "personal_data", label: "Có phần giống dữ liệu cá nhân, người duyệt cần xem", ok: true, look: true, detail: "số điện thoại (3)" };
  listing = { items: [item({ can_approve: true, version_id: "v1", title: "Danh bạ khoa", checks: [personal] }),
    item({ can_approve: true, version_id: "v2", title: "Mức học phí mới", flags: ["NEW_VERSION_OF_SERVED", "EFFECTIVE_FROM_ASSUMED"] }),
    item({ can_approve: true, version_id: "v3", title: "Lịch nghỉ Tết", flags: ["NEW_VERSION_OF_SERVED"] })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByText("Duyệt nhiều tài liệu cùng lúc (3 đang chờ)"));
  const boxOf = (title: string) => within(screen.getAllByText(title).map(node => node.closest("label")).find(Boolean)!).getByRole("checkbox") as HTMLInputElement;
  expect(boxOf("Danh bạ khoa").disabled).toBe(true);
  expect(boxOf("Mức học phí mới").closest("label")!.textContent).toContain("Chưa có ngày hiệu lực, cần duyệt riêng để ghi ngày");
  expect(boxOf("Mức học phí mới").disabled).toBe(true);  // its date is written down one document at a time
  expect(boxOf("Lịch nghỉ Tết").closest("label")!.textContent).toContain("Lưu ý: thay bản đang dùng");
  fireEvent.click(screen.getByRole("button", { name: "Chọn hết" }));
  expect(screen.getByRole("button", { name: "Duyệt 1 tài liệu đã chọn" })).toBeTruthy();
  const check = screen.getByText("Có phần giống dữ liệu cá nhân, người duyệt cần xem").closest("li")!;
  expect(check.textContent).toContain("Cần xem");
  expect(check.textContent).toContain("số điện thoại (3)");
});

it("asks before the page is left with a reason typed for a document that the search leaves out", async () => {
  listing = { items: [item({ can_reject: true })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Từ chối" }));
  fireEvent.change(screen.getByLabelText("Lý do từ chối"), { target: { value: "Sai đơn vị ban hành" } });
  listing = { ...listing, items: [] };
  fireEvent.change(screen.getByRole("searchbox", { name: "Tìm trong danh sách" }), { target: { value: "học phí" } });
  expect(await screen.findByText("Không có tài liệu nào khớp “học phí”.")).toBeTruthy();
  const go = vi.fn();
  void leaveBy(go);
  expect(await screen.findByRole("dialog")).toBeTruthy();
  expect(go).not.toHaveBeenCalled();
});

it("does not send the reason written to refuse a document with a plain approval of it", async () => {
  listing = { items: [item({ can_approve: true, can_reject: true }), item({ version_id: "v2", title: "Quy định khác", can_approve: true, can_reject: true })], generation: 1, can_publish_directly: true };
  render(<ConfirmProvider><KnowledgeDocuments /></ConfirmProvider>);
  const row = async (title: string) => within((await screen.findByText(title, { selector: "li > div > strong" })).closest("li")!);
  fireEvent.click((await row("Quy định thử")).getByRole("button", { name: "Từ chối" }));
  fireEvent.change((await row("Quy định thử")).getByLabelText(/Lý do từ chối/), { target: { value: "Bản này thiếu trang 3" } });
  fireEvent.click((await row("Quy định khác")).getByRole("button", { name: "Từ chối" }));
  fireEvent.click((await row("Quy định thử")).getByRole("button", { name: "Duyệt" }));
  const card = await screen.findByRole("dialog", { name: "Duyệt và phát hành tài liệu?" });
  expect(within(card).queryByText("Bản này thiếu trang 3")).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: "Duyệt và phát hành" }));
  await waitFor(() => expect(calls.some(c => c.url.endsWith("/v1/approve"))).toBe(true));
  expect(JSON.parse(String(calls.find(c => c.url.endsWith("/v1/approve"))!.init!.body))).toEqual({ note: null });
});

it("tells who cannot run a document again who can, instead of naming a button that is not there", async () => {
  const stopped = { state: "NEEDS_ATTENTION" as const, label: "Cần xử lý", error_code: "EMBEDDING_UNAVAILABLE", error_detail: "Dịch vụ tìm kiếm theo nghĩa đang tạm ngừng. Bấm Thử lại sau vài phút." };
  listing = { items: [item({ ...stopped, can_retry: false })], can_publish_directly: false, generation: 1 };
  render(<KnowledgeDocuments />);
  const alert = await screen.findByText(/đang tạm ngừng/);
  expect(alert.textContent).toContain("Người duyệt tài liệu cho chạy lại được");
  expect(alert.textContent).not.toContain("Bấm Thử lại");
  cleanup();
  listing = { items: [item({ ...stopped, can_retry: true })], can_publish_directly: true, generation: 1 };
  render(<KnowledgeDocuments />);
  expect((await screen.findByText(/đang tạm ngừng/)).textContent).toContain("Bấm Thử lại sau vài phút");
});
