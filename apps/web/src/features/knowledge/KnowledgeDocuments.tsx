"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock3, FileUp, History, Loader2, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { AgentReview } from "./AgentReview";
import { BulkApproval } from "./BulkApproval";
import { DocumentChanges, DocumentReading, WorkerNotice, type WorkerState } from "./PipelineParts";
import { knowledgeErrorLabel } from "@/lib/knowledge-errors";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { useConfirm } from "@/components/shared/ConfirmProvider";

const base = "/v1/knowledge/platform/documents";
// Same rule as the API (KnowledgePlatform.is_admin): these roles may publish without a second person.
const DIRECT_ROLES = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"] as const;
const ATTEST = "Tôi xác nhận đây là văn bản chính thức, đúng nguồn và đúng phạm vi áp dụng.";
const STEPS = ["PROCESSING", "AWAITING_REVIEW", "READY_TO_PUBLISH", "INDEXING", "ACTIVE"] as const;
const STEP_LABELS: Record<string, string> = { PROCESSING: "Xử lý", AWAITING_REVIEW: "Duyệt", READY_TO_PUBLISH: "Phát hành", INDEXING: "Cập nhật chatbot", ACTIVE: "Dùng được" };

const ENDED = ["REJECTED", "REVOKED", "SUPERSEDED"];

type Check = { name: string; label: string; ok: boolean; look?: boolean; detail: string };
export type PipelineItem = {
  version_id: string; title: string; filename: string; canonical_uri: string; mode: "DIRECT" | "REVIEW"; origin: string; state: string; label: string;
  flags: string[]; checks: Check[]; error_code: string | null; error_detail: string | null; created_at: string; state_changed_at: string;
  usable_at: string | null; effective_from: string | null; review_note: string | null; can_approve: boolean; can_retry: boolean; can_reject: boolean; can_revoke?: boolean; replaces_newer?: boolean;
  can_read_text?: boolean; can_compare?: boolean; progress?: { percent: number | null; label: string } | null;
};
type Listing = { items: PipelineItem[]; totals?: Record<string, number>; generation: number; can_publish_directly: boolean; worker?: WorkerState };
class CallError extends Error { constructor(message: string, readonly code: string | null) { super(message); } }

async function call(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new CallError(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body.detail === "string" ? body.detail : response.status === 403 ? "Tài khoản không có quyền thực hiện thao tác này."
      : response.status === 401 ? "Cần đăng nhập lại." : `Không thể thực hiện (${response.status}).`, typeof body.code === "string" ? body.code : null);
  }
  return response;
}

const when = (value: string | null) => value ? new Date(value).toLocaleString("vi-VN") : "—";

export function KnowledgeDocuments() {
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  // Kept apart from `error`: the list reloads every 5 seconds, and a successful reload must not wipe the reason an action was refused.
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [direct, setDirect] = useState(true);
  const [attested, setAttested] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const key = useRef<string | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const latest = useRef(0);
  const load = useCallback(async () => {
    const turn = ++latest.current;  // the answer to an earlier search can come after the one to the present search
    try {
      const next = await (await call(query ? `${base}?q=${encodeURIComponent(query)}` : base)).json();
      if (turn === latest.current) { setListing(next); setLoadError(""); }
    } catch (failure) { if (turn === latest.current) setLoadError((failure as Error).message); }
  }, [query]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => { if (!document.hidden) void load(); }, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  const directByRole = shellAllows(useShellActor(), DIRECT_ROLES);
  const canDirect = listing ? listing.can_publish_directly : directByRole === true;
  // Until the listing says whether this account may publish directly, the form cannot know which way it would send.
  const modeKnown = listing !== null || loadError !== "";
  // Whether the publishing choice is shown is known once the app shell has the roles (or the listing came). Until then the
  // part of the page below the fields is not drawn, so the choice cannot appear later and push it down (audit N7: CLS 0.22).
  const layoutKnown = modeKnown || directByRole !== undefined;
  const publishDirectly = canDirect && direct;

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget; const data = new FormData(form);
    const file = (form.elements.namedItem("file") as HTMLInputElement).files?.[0];
    const problems: Array<[string, string]> = [];
    if (String(data.get("title") ?? "").trim().length < 3) problems.push(["title", "Tên tài liệu cần ít nhất 3 ký tự."]);
    if (String(data.get("owner_unit") ?? "").trim().length < 2) problems.push(["owner_unit", "Nhập đơn vị ban hành."]);
    if (!/^https:\/\/\S+$/.test(String(data.get("canonical_uri") ?? "").trim())) problems.push(["canonical_uri", "Địa chỉ nguồn phải bắt đầu bằng https://."]);
    if (!file?.size || file.size > 50 * 1024 * 1024) problems.push(["file", "Chọn tệp PDF, Word (.docx) hoặc TXT có nội dung, tối đa 50 MB."]);
    else if (/\.doc$/i.test(file.name)) problems.push(["file", "Tệp .doc cũ chưa đọc được: mở bằng Word rồi lưu lại dạng .docx hoặc PDF."]);
    if (problems.length) {
      setNotice(""); setError(problems.map(([, message]) => message).join(" "));
      (form.elements.namedItem(problems[0][0]) as HTMLElement | null)?.focus();
      return;
    }
    if (!file) return;
    if (publishDirectly && !attested) { setError("Cần tick xác nhận văn bản chính thức trước khi đăng."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const metadata = { title: data.get("title"), owner_unit: data.get("owner_unit"), canonical_uri: data.get("canonical_uri"),
        programs: ["PUBLIC"], audiences: ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"],
        effective_from: data.get("effective_from") ? new Date(String(data.get("effective_from"))).toISOString() : null,
        ...(publishDirectly ? { publish_directly: true, attested: true } : {}) };
      key.current ||= crypto.randomUUID();
      const send = async (extra: object = {}) => {
        const payload = new FormData(); payload.append("metadata", JSON.stringify({ ...metadata, ...extra })); payload.append("file", file);
        return (await call(base, { method: "POST", body: payload, headers: { "Idempotency-Key": key.current! } })).json();
      };
      let result;
      try { result = await send(); }
      catch (failure) {
        if (!(failure instanceof CallError) || failure.code !== "SOURCE_ALREADY_SERVED") throw failure;
        if (!await confirm({ title: "Thêm bản mới cho tài liệu đang dùng?", description: failure.message, details: [{ label: "Tệp mới", value: file.name }],
          confirmLabel: "Thay bằng bản mới", destructive: false })) return;
        result = await send({ replace_existing: true });
      }
      key.current = null; form.reset(); setAttested(false);
      setNotice(result.mode === "DIRECT" ? "Đã nhận. Hệ thống tự xử lý, phát hành và cập nhật chatbot; theo dõi tiến độ bên dưới."
        : "Đã gửi duyệt. Sau khi người duyệt bấm Duyệt, hệ thống tự phát hành và cập nhật chatbot.");
      await load();
    } catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  }

  // Approving publishes the document to the chatbot, so it takes a second, explicit answer in a floating card (audit 2026-12-17);
  // rejecting and revoking ask the same way.
  const confirm = useConfirm();
  const ASK = {
    approve: { title: "Duyệt và phát hành tài liệu?", description: "Duyệt xong, hệ thống tự phát hành và chatbot dùng tài liệu này.", confirmLabel: "Xác nhận duyệt và phát hành", destructive: false },
    reject: { title: "Từ chối tài liệu?", description: "Tài liệu không được phát hành; người gửi thấy lý do bạn ghi.", confirmLabel: "Từ chối", destructive: true },
    revoke: { title: "Thu hồi tài liệu?", description: "Chatbot thôi dùng tài liệu này ngay sau khi bạn xác nhận.", confirmLabel: "Thu hồi", destructive: true },
  } as const;

  async function act(item: PipelineItem, action: "approve" | "reject" | "retry" | "revoke") {
    const note = (notes[item.version_id] || "").trim();
    if ((action === "reject" || action === "revoke") && note.length < 5) { setError(action === "revoke" ? "Nhập lý do thu hồi (ít nhất 5 ký tự)." : "Nhập lý do từ chối (ít nhất 5 ký tự)."); return; }
    if (action !== "retry") {
      const ask = ASK[action];
      const ok = await confirm({ ...ask, details: [{ label: "Tài liệu", value: item.title }, ...(note ? [{ label: "Ghi chú", value: note }] : [])] });
      if (!ok) return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      await call(`${base}/${item.version_id}/${action}`, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: action === "retry" ? undefined : JSON.stringify({ note: note || null }) });
      setNotice(action === "approve" ? "Đã duyệt. Hệ thống tự phát hành và cập nhật chatbot." : action === "reject" ? "Đã từ chối tài liệu."
        : action === "revoke" ? "Đã thu hồi: chatbot không dùng tài liệu này nữa (có hiệu lực ngay)." : "Đã thử lại.");
      // The note belonged to this decision. Left in the box, the words of an approval would stand as the reason of a later withdrawal.
      setNotes(({ [item.version_id]: _done, ...others }) => others);
      await load();
    } catch (failure) { setError((failure as Error).message); void load(); } finally { setBusy(false); }
  }

  const approveOne = (versionId: string) =>
    call(`${base}/${versionId}/approve`, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ note: null }) });

  return <div className="space-y-6" data-testid="knowledge-documents">
    <form noValidate className="campus-panel space-y-4" onSubmit={submit} onChange={() => { key.current = null; }}>
      <h2 className="font-semibold">Thêm tài liệu</h2>
      <fieldset disabled={busy || !modeKnown} className="grid gap-4 md:grid-cols-2">
        <label>Tên tài liệu<input name="title" className="fluent-input w-full" required minLength={3} maxLength={300} /></label>
        <label>Đơn vị ban hành<input name="owner_unit" className="fluent-input w-full" required minLength={2} maxLength={160} /></label>
        <label>Địa chỉ nguồn (URI)<input name="canonical_uri" className="fluent-input w-full" required pattern="https://.*" placeholder="https://…huce.edu.vn/…" title="Địa chỉ nguồn phải bắt đầu bằng https://" /></label>
        <label>Bắt đầu hiệu lực (để trống = ngay)<input name="effective_from" type="datetime-local" className="fluent-input w-full" /></label>
        <label className="md:col-span-2 block text-sm font-medium text-[var(--text-primary)]">
          Tệp PDF, Word (.docx) hoặc TXT (UTF-8)
          <input name="file" type="file" accept=".pdf,.docx,.txt" required className="mt-1.5 flex h-11 min-h-[44px] w-full min-w-0 cursor-pointer items-center rounded-[10px] border border-[var(--border-color)] bg-[var(--surface-card)] px-3 py-1.5 text-sm text-[var(--text-secondary)] file:mr-3 file:h-8 file:cursor-pointer file:rounded-lg file:border file:border-[var(--border-color)] file:bg-[var(--surface-subtle)] file:px-3 file:text-xs file:font-medium file:text-[var(--text-primary)] hover:file:bg-[var(--surface-card)]" />
        </label>
        {layoutKnown && <>
        {canDirect && <div className="md:col-span-2 space-y-2" role="group" aria-label="Cách đưa tài liệu vào hệ thống">
          <label className="flex items-center gap-2"><input type="radio" name="mode" checked={direct} onChange={() => setDirect(true)} />Đăng trực tiếp — hệ thống tự phát hành, không cần người duyệt</label>
          <label className="flex items-center gap-2"><input type="radio" name="mode" checked={!direct} onChange={() => setDirect(false)} />Gửi duyệt — chờ một quản trị viên khác duyệt</label>
        </div>}
        {publishDirectly && <label className="md:col-span-2 flex items-start gap-2"><input type="checkbox" checked={attested} onChange={event => setAttested(event.target.checked)} /><span>{ATTEST}</span></label>}
        <p className="text-sm md:col-span-2"><ShieldCheck size={14} className="inline" aria-hidden="true" /> {publishDirectly
          ? "Sau khi bấm Đăng, hệ thống tự kiểm tra, phát hành và cập nhật chatbot (thường trong vài phút). Bạn có thể thu hồi bất cứ lúc nào."
          : "Tài liệu cần một người duyệt khác bạn. Sau khi họ bấm Duyệt, mọi bước còn lại tự chạy."}</p>
        <button type="submit" className="fluent-btn-primary" disabled={busy || (publishDirectly && !attested)}>
          {busy ? "Đang gửi…" : !modeKnown ? "Đang tải…" : publishDirectly ? "Đăng" : "Gửi duyệt"}</button>
        </>}
      </fieldset>
    </form>
    {[error, loadError].filter((message, index, all) => message && all.indexOf(message) === index).map(message =>
      <p key={message} role="alert" className="campus-alert text-sm" data-tone="danger">{message}</p>)}
    {notice && <p role="status" className="campus-alert text-sm" data-tone="success">{notice}</p>}
    {layoutKnown && <section className="campus-panel space-y-3" aria-label="Tiến độ tài liệu">
      <div className="flex items-center justify-between"><h2 className="font-semibold">Tiến độ tài liệu</h2>
        <IconButton label="Làm mới" variant="outline" onClick={() => void load()} icon={<RefreshCw size={18} />} /></div>
      <WorkerNotice worker={listing?.worker} />
      {listing?.totals && <Totals totals={listing.totals} shown={listing.items.length} searching={!!query} />}
      {listing && (!!search || !!listing.items.length) && <label className="block text-sm">Tìm trong danh sách
        <input type="search" className="fluent-input w-full" placeholder="Tên tài liệu, tên tệp hoặc địa chỉ" value={search} maxLength={200} onChange={event => setSearch(event.target.value)} /></label>}
      {listing && <BulkApproval busy={busy} approve={approveOne} onDone={load} items={listing.items.map(item => ({ ...item, note: toLookAt(item), facts: facts(item) }))} />}
      {!listing ? <p className="text-sm text-[var(--text-secondary)]">Đang tải…</p> : !listing.items.length && query ? <p role="status" className="text-sm text-[var(--text-secondary)]">Không có tài liệu nào khớp «{query}».</p> : !listing.items.length ? <p className="text-sm text-[var(--text-secondary)]">Chưa có tài liệu nào được thêm qua trang này. Tài liệu bạn thêm sẽ hiện ở đây.</p>
        : <ul className="space-y-3">{listing.items.map(item => <li key={item.version_id} className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-4 space-y-2.5" data-state={item.state}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0"><p className="font-semibold text-[var(--text-primary)]">{item.title}</p><p className="text-xs text-[var(--text-secondary)] break-all">{item.filename} · {item.canonical_uri}</p></div>
            <StateBadge item={item} />
          </div>
          {!ENDED.includes(item.state) && <ol className="flex flex-wrap gap-2 text-xs" aria-label="Các bước">{stepsOf(item).map(step => {
            const reached = stepIndex(item.state, item) >= stepIndex(step, item) && item.state !== "NEEDS_ATTENTION" && item.state !== "REJECTED";
            return <li key={step} aria-current={item.state === step ? "step" : undefined} className={reached ? "font-semibold text-[var(--color-primary)]" : "text-[var(--text-muted)]"}>{reached ? "● " : "○ "}{STEP_LABELS[step]}</li>;
          })}</ol>}
          {item.state === "ACTIVE" && <p className="text-xs text-[var(--text-secondary)]">Chatbot dùng được từ {when(item.usable_at)}.</p>}
          {item.state === "WAITING_EFFECTIVE" && <p className="text-xs text-[var(--text-secondary)]">Sẽ tự phát hành khi tới ngày hiệu lực: {when(item.effective_from)}.</p>}
          {item.state === "INDEXING" && <p className="text-xs text-[var(--text-secondary)]">Đã phát hành; đang cập nhật chỉ mục để chatbot trả lời được (thường vài phút, lâu hơn khi vừa duyệt nhiều tài liệu).</p>}
          {item.state === "READY_TO_PUBLISH" && <p className="text-xs text-[var(--text-secondary)]">Đã duyệt. Các tài liệu duyệt gần nhau được phát hành cùng lúc, sau khi lượt cập nhật chatbot đang chạy (nếu có) kết thúc.</p>}
          {item.progress && <p className="text-xs text-[var(--text-secondary)]">{item.progress.label}{item.progress.percent ? ` (${item.progress.percent}%)` : ""}</p>}
          {item.state === "WAITING_EFFECTIVE" && item.replaces_newer && <p className="text-xs text-[var(--color-warning)]">Chatbot đang dùng một bản thêm sau bản này. Tới ngày trên, bản này sẽ thay bản đó; nếu không đúng ý, hãy từ chối bản này.</p>}
          {item.state === "AWAITING_REVIEW" && toLookAt(item) && <p className="text-xs text-[var(--color-warning)]">{toLookAt(item)}.</p>}
          {item.flags.includes("NEW_VERSION_OF_SERVED") && item.state !== "ACTIVE" && !ENDED.includes(item.state) && <p className="text-xs text-[var(--text-secondary)]">Đây là bản mới của tài liệu chatbot đang dùng; khi phát hành, bản này thay bản cũ.</p>}
          {item.flags.includes("EFFECTIVE_FROM_ASSUMED") && item.state === "AWAITING_REVIEW" && <p className="text-xs text-[var(--color-warning)]">Ngày hiệu lực chưa nhập: lấy là lúc thêm tài liệu. Người duyệt cần xác nhận.</p>}
          {!!item.checks.length && <details><summary className="inline-flex min-h-[44px] items-center cursor-pointer text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]">Kết quả kiểm tra tự động</summary><ul className="mt-1 text-xs text-[var(--text-secondary)] space-y-0.5">{item.checks.map(check => <li key={check.name}>{!check.ok ? "✗" : check.look ? "!" : "✓"} {check.label}{check.detail ? ` — ${check.detail}` : ""}</li>)}</ul></details>}
          {item.state === "SUPERSEDED" && <p className="text-xs text-[var(--text-secondary)]">Chatbot không dùng bản này: tài liệu đã có bản khác, hoặc hệ thống đã quay về bản phát hành trước đó.</p>}
          {item.can_read_text && <DocumentReading versionId={item.version_id} filename={item.filename} />}
          {item.can_compare && <DocumentChanges versionId={item.version_id} title={item.title} />}
          {listing.can_publish_directly && item.state !== "PROCESSING" && <AgentReview versionId={item.version_id} />}
          {item.state === "NEEDS_ATTENTION" && <p role="alert" className="text-xs text-[var(--color-danger)] font-medium"><AlertTriangle size={12} className="inline mr-1" aria-hidden="true" />{item.error_detail || knowledgeErrorLabel(item.error_code)}</p>}
          {item.review_note && <p className="text-xs text-[var(--text-secondary)]">Ghi chú duyệt: {item.review_note}</p>}
          {(item.can_approve || item.can_reject || item.can_retry || item.can_revoke) && <div className="flex flex-wrap items-center gap-2">
            {(item.can_approve || item.can_reject || item.can_revoke) && <input aria-label={`Ghi chú cho ${item.title}`} className="fluent-input flex-1 min-w-48" placeholder={item.can_revoke ? "Lý do thu hồi (bắt buộc)" : "Ghi chú (bắt buộc khi từ chối)"}
              value={notes[item.version_id] || ""} onChange={event => setNotes(previous => ({ ...previous, [item.version_id]: event.target.value }))} />}
            {item.can_approve && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void act(item, "approve")}>Duyệt</button>}
            {item.can_reject && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void act(item, "reject")}>Từ chối</button>}
            {item.can_retry && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void act(item, "retry")}>Thử lại</button>}
            {item.can_revoke && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void act(item, "revoke")}>Thu hồi</button>}
          </div>}
        </li>)}</ul>}
    </section>}
  </div>;
}

/** How many documents there are, also when the list below holds only a part of them: a crawl can bring several hundred. */
function Totals({ totals, shown, searching }: { totals: Record<string, number>; shown: number; searching: boolean }) {
  const all = Object.values(totals).reduce((sum, count) => sum + count, 0), count = (state: string) => totals[state] ?? 0;
  if (!all) return null;
  const parts = [[count("ACTIVE"), "chatbot đang dùng"], [count("AWAITING_REVIEW"), "chờ duyệt"], [count("NEEDS_ATTENTION"), "cần xử lý"],
    [["PROCESSING", "READY_TO_PUBLISH", "WAITING_EFFECTIVE", "INDEXING"].reduce((sum, state) => sum + count(state), 0), "đang chạy"]] as const;
  return <p className="text-sm text-[var(--text-secondary)]">{all} tài liệu: {parts.filter(([number]) => number).map(([number, label]) => `${number} ${label}`).join(", ") || "không có tài liệu nào đang dùng"}.
    {all > shown && (searching ? ` Danh sách hiện ${shown} tài liệu khớp ô tìm kiếm.` : ` Danh sách hiện ${shown} tài liệu, tài liệu còn dở được xếp trước; dùng ô tìm kiếm để thấy các tài liệu khác.`)}</p>;
}

// A document sent for direct publication has no approval step, except when its text was read from a scan and has to be compared first.
function stepsOf(item: PipelineItem): readonly string[] {
  return item.mode === "DIRECT" && item.state !== "AWAITING_REVIEW" ? STEPS.filter(step => step !== "AWAITING_REVIEW") : STEPS;
}

function stepIndex(state: string, item: PipelineItem) {
  return stepsOf(item).indexOf(state === "WAITING_EFFECTIVE" ? "READY_TO_PUBLISH" : state);
}

/** What a person has to compare or read before saying yes; such a document cannot be approved together with others. */
const toLookAt = (item: PipelineItem) => item.checks.filter(check => check.ok && check.detail && (check.look || check.name === "reading"))
  .map(check => `${check.name === "personal_data" ? "Có phần giống dữ liệu cá nhân" : "Cần đối chiếu"}: ${check.detail}`).join(". ");

/** What else changes with the approval, in a few words for the list where several are approved at once. */
const facts = (item: PipelineItem) => [item.flags.includes("NEW_VERSION_OF_SERVED") && "thay bản đang dùng", item.flags.includes("EFFECTIVE_FROM_ASSUMED") && "ngày hiệu lực chưa nhập, lấy lúc thêm"].filter(Boolean).join("; ");

function StateBadge({ item }: { item: PipelineItem }) {
  const Icon = item.state === "ACTIVE" ? CheckCircle2 : item.state === "NEEDS_ATTENTION" ? AlertTriangle : item.state === "REJECTED" || item.state === "REVOKED" ? XCircle : item.state === "SUPERSEDED" ? History
    : item.state === "AWAITING_REVIEW" || item.state === "WAITING_EFFECTIVE" ? Clock3 : Loader2;
  const tone = item.state === "ACTIVE" ? "success" : item.state === "REJECTED" ? "danger" : item.state === "SUPERSEDED" || item.state === "REVOKED" ? "neutral" : item.state === "NEEDS_ATTENTION" || item.state === "AWAITING_REVIEW" || item.state === "WAITING_EFFECTIVE" ? "warning" : "info";
  return <span className="campus-pill" data-tone={tone}><Icon size={14} aria-hidden="true" /><FileUp size={0} aria-hidden="true" />{item.label}</span>;
}
