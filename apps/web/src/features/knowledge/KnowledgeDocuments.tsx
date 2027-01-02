"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, FileText, RefreshCw } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { DateInput } from "@/components/shared/DateInput";
import { IconButton } from "@/components/shared/IconButton";
import { CheckedForm, Field, FilePick, SearchField } from "@/components/shared/fields";
import { useUnsaved } from "@/components/shared/unsaved";
import { AgentReview } from "./AgentReview";
import { BulkApproval } from "./BulkApproval";
import { DocumentChanges, DocumentReading, WorkerNotice, type WorkerState } from "./PipelineParts";
import { MAX_UPLOAD } from "./UploadForm";
import { knowledgeErrorText } from "@/lib/knowledge-errors";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { useT } from "@/lib/i18n";
import { fullDate, whenIn } from "@/lib/vn-date";
import { useConfirm } from "@/components/shared/ConfirmProvider";

const base = "/v1/knowledge/platform/documents";
// Same rule as the API (KnowledgePlatform.is_admin): these roles may publish without a second person.
const DIRECT_ROLES = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"] as const;
const STEPS = ["PROCESSING", "AWAITING_REVIEW", "READY_TO_PUBLISH", "INDEXING", "ACTIVE"] as const;
const STEP_LABELS: Record<string, string> = { PROCESSING: "Kiểm tra", AWAITING_REVIEW: "Duyệt", READY_TO_PUBLISH: "Phát hành", INDEXING: "Cập nhật trợ lý", ACTIVE: "Dùng được" };
const STATES: Record<string, { text: string; tone: string }> = {
  PROCESSING: { text: "Đang kiểm tra", tone: "info" }, AWAITING_REVIEW: { text: "Chờ người duyệt", tone: "warning" },
  READY_TO_PUBLISH: { text: "Đang phát hành", tone: "info" }, WAITING_EFFECTIVE: { text: "Chờ tới ngày hiệu lực", tone: "warning" },
  INDEXING: { text: "Đang cập nhật trợ lý", tone: "info" }, ACTIVE: { text: "Trợ lý đang dùng", tone: "success" },
  NEEDS_ATTENTION: { text: "Cần xử lý", tone: "danger" }, REJECTED: { text: "Đã từ chối", tone: "neutral" }, REVOKED: { text: "Đã thu hồi", tone: "neutral" },
  SUPERSEDED: { text: "Không còn dùng", tone: "neutral" },
};
const ENDED = ["REJECTED", "REVOKED", "SUPERSEDED"];
const EMPTY = { title: "", owner_unit: "", canonical_uri: "", effective_from: "" };

type Check = { name: string; label: string; ok: boolean; look?: boolean; detail: string };
export type PipelineItem = {
  version_id: string; title: string; filename: string; canonical_uri: string; mode: "DIRECT" | "REVIEW"; origin: string; state: string; label: string;
  flags: string[]; checks: Check[]; error_code: string | null; error_detail: string | null; created_at: string; state_changed_at: string;
  usable_at: string | null; effective_from: string | null; review_note: string | null; can_approve: boolean; can_retry: boolean; can_reject: boolean; can_revoke?: boolean; replaces_newer?: boolean;
  can_read_text?: boolean; can_compare?: boolean; progress?: { percent: number | null; label: string } | null;
};
type Listing = { items: PipelineItem[]; totals?: Record<string, number>; generation: number; can_publish_directly: boolean; worker?: WorkerState };
type Action = "approve" | "reject" | "retry" | "revoke";

class CallError extends Error { constructor(message: string, readonly code: string | null) { super(message); } }

async function call(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new CallError(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body.detail === "string" ? body.detail
      : response.status === 403 ? "Tài khoản không có quyền thực hiện thao tác này." : `Không thể thực hiện (${response.status}).`, typeof body.code === "string" ? body.code : null);
  }
  return response;
}

/** What needs this person first, then what is under way, then what is finished. */
const urgency = (item: PipelineItem) => item.can_approve || item.state === "NEEDS_ATTENTION" ? 0 : item.state === "ACTIVE" ? 2 : 1;

/** What a person has to compare or read before saying yes; such a document cannot be approved together with others. */
const toLookAt = (item: PipelineItem) => item.checks.filter(check => check.ok && check.detail && (check.look || check.name === "reading"))
  .map(check => `${check.name === "personal_data" ? "Có phần giống dữ liệu cá nhân" : "Cần đối chiếu"}: ${check.detail}`).join(". ");

/** Nobody has said since when the document applies: its approver has to read that in it and write it down. */
const undated = (item: PipelineItem) => item.state === "AWAITING_REVIEW" && item.flags.includes("EFFECTIVE_FROM_ASSUMED");

/** What else changes with the approval, in a few words for the list where several are approved at once. */
const facts = (item: PipelineItem) => [item.flags.includes("NEW_VERSION_OF_SERVED") && "thay bản đang dùng", undated(item) && "chưa có ngày hiệu lực"].filter(Boolean).join("; ");

// A document sent for direct publication has no approval step, except when its text was read from a scan and has to be compared first.
const stepsOf = (item: PipelineItem): readonly string[] => item.mode === "DIRECT" && item.state !== "AWAITING_REVIEW" ? STEPS.filter(step => step !== "AWAITING_REVIEW") : STEPS;

/** The server's sentence ends with "press Try again"; who sent the document has no such button, the reviewer does. */
const whatNow = (text: string, canRetry: boolean) => canRetry ? text : text.replace(/Bấm Thử lại[^.]*\./, "Người duyệt tài liệu cho chạy lại được, bạn không cần gửi lại.");

export function KnowledgeDocuments() {
  const t = useT();
  const [listing, setListing] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  // Kept apart from `error`: the list reloads every 5 seconds, and a successful reload must not wipe the reason an action was refused.
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState(EMPTY);
  const [file, setFile] = useState<File | null>(null);
  const [direct, setDirect] = useState(true);
  const [attested, setAttested] = useState(false);
  const [asking, setAsking] = useState<{ id: string; action: Action } | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [dates, setDates] = useState<Record<string, string>>({});
  useUnsaved(Object.values(notes).some(note => note.trim())); // also of a document the search leaves out just now
  const key = useRef<string | null>(null);
  const messages = useRef<HTMLDivElement>(null);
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
  // page holds one loading card, so the choice cannot appear later and push what is below it down (audit N7: CLS 0.22).
  const layoutKnown = modeKnown || directByRole !== undefined;
  const publishDirectly = canDirect && direct;
  const set = (name: keyof typeof EMPTY) => (event: { target: { value: string } }) => setDraft(old => ({ ...old, [name]: event.target.value }));
  const say = (kind: "error" | "notice", text: string) => {
    setError(kind === "error" ? text : ""); setNotice(kind === "notice" ? text : "");
    window.requestAnimationFrame(() => messages.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }));
  };

  async function send() {
    if (!file) return;
    if (!file.size) return say("error", "Tệp này trống. Hãy chọn tệp khác.");
    if (file.size > MAX_UPLOAD) return say("error", "Tệp lớn hơn 50 MB. Hãy chọn tệp nhỏ hơn.");
    if (/\.doc$/i.test(file.name)) return say("error", "Hệ thống chưa đọc được tệp .doc cũ. Hãy mở bằng Word rồi lưu lại dạng .docx hoặc PDF.");
    setBusy(true); setError(""); setNotice("");
    try {
      const metadata = { title: draft.title, owner_unit: draft.owner_unit, canonical_uri: draft.canonical_uri,
        programs: ["PUBLIC"], audiences: ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"],
        effective_from: draft.effective_from ? new Date(`${draft.effective_from}T00:00:00+07:00`).toISOString() : null,
        ...(publishDirectly ? { publish_directly: true, attested: true } : {}) };
      key.current ||= crypto.randomUUID();
      const post = async (extra: object = {}) => {
        const payload = new FormData(); payload.append("metadata", JSON.stringify({ ...metadata, ...extra })); payload.append("file", file);
        return (await call(base, { method: "POST", body: payload, headers: { "Idempotency-Key": key.current! } })).json();
      };
      let result;
      try { result = await post(); }
      catch (failure) {
        if (!(failure instanceof CallError) || failure.code !== "SOURCE_ALREADY_SERVED") throw failure;
        if (!await confirm({ title: "Thêm bản mới cho tài liệu đang dùng?", description: failure.message, details: [{ label: "Tệp mới", value: file.name }],
          confirmLabel: "Thay bằng bản mới", destructive: false })) return;
        result = await post({ replace_existing: true });
      }
      key.current = null; setDraft(EMPTY); setFile(null); setAttested(false);
      await load();
      say("notice", result.mode === "DIRECT" ? "Đã nhận tài liệu. Hệ thống tự kiểm tra, phát hành và cập nhật trợ lý."
        : "Đã gửi duyệt. Sau khi người duyệt đồng ý, hệ thống tự phát hành và cập nhật trợ lý.");
    } catch (failure) { say("error", (failure as Error).message); } finally { setBusy(false); }
  }

  // Approving publishes the document to the assistant, so it takes a second, explicit answer in a floating card (audit 2026-12-17);
  // rejecting and revoking ask the same way.
  const confirm = useConfirm();
  const ASK = {
    approve: { title: "Duyệt và phát hành tài liệu?", description: "Duyệt xong, hệ thống tự phát hành và trợ lý dùng tài liệu này.", confirmLabel: "Duyệt và phát hành", destructive: false },
    reject: { title: "Từ chối tài liệu?", description: "Tài liệu không được phát hành. Người gửi thấy lý do bạn ghi.", confirmLabel: "Từ chối", destructive: true },
    revoke: { title: "Thu hồi tài liệu?", description: "Trợ lý thôi dùng tài liệu này ngay khi thu hồi xong. Muốn dùng lại, bạn phải gửi và duyệt một bản mới.", confirmLabel: "Thu hồi", destructive: true },
  } as const;

  /** `note`: only from a form for this very action. What was written to refuse a document must not go out with "Duyệt". */
  async function act(item: PipelineItem, action: Action, note = "", day = "") {
    if (action !== "retry") {
      const ok = await confirm({ ...ASK[action], details: [{ label: "Tài liệu", value: item.title }, ...(day ? [{ label: "Bắt đầu hiệu lực", value: fullDate(day) }] : []), ...(note ? [{ label: "Ghi chú", value: note }] : [])] });
      if (!ok) return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      await call(`${base}/${item.version_id}/${action}`, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: action === "retry" ? undefined : JSON.stringify({ note: note || null, ...(day ? { effective_from: `${day}T00:00:00+07:00` } : {}) }) });
      setAsking(null); setNotes(old => ({ ...old, [item.version_id]: "" }));
      say("notice", action === "approve" ? "Đã duyệt. Hệ thống tự phát hành và cập nhật trợ lý." : action === "reject" ? "Đã từ chối tài liệu."
        : action === "revoke" ? "Đã thu hồi. Trợ lý không dùng tài liệu này nữa." : "Đang thử lại.");
      await load();
    } catch (failure) { say("error", (failure as Error).message); void load(); } finally { setBusy(false); }
  }

  const approveOne = (versionId: string) =>
    call(`${base}/${versionId}/approve`, { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ note: null }) });

  const row = (item: PipelineItem) => {
    const status = item.state === "PROCESSING" && listing?.worker?.running === false ? { text: "Đang chờ", tone: "neutral" }
      : STATES[item.state] ?? { text: item.label, tone: "neutral" };
    const steps = stepsOf(item);
    const at = steps.indexOf(item.state === "WAITING_EFFECTIVE" ? "READY_TO_PUBLISH" : item.state);
    const problem = item.state === "NEEDS_ATTENTION";
    const open = asking?.id === item.version_id ? asking.action : null, note = (notes[item.version_id] || "").trim();
    const ask = (action: Action) => setAsking(open === action ? null : { id: item.version_id, action });
    return (
      <li key={item.version_id} className="campus-entry kb-doc" data-state={item.state} data-muted={ENDED.includes(item.state) || undefined}>
        <div className="campus-entry-what">
          <strong>{item.title}</strong>
          <span>{item.filename}, gửi {whenIn(item.created_at, t)}</span>
          {item.state === "ACTIVE" && item.usable_at && <span>Trợ lý dùng được từ {whenIn(item.usable_at, t)}.</span>}
          {item.state === "WAITING_EFFECTIVE" && item.effective_from && <span>Tự phát hành khi tới ngày hiệu lực: {whenIn(item.effective_from, t)}.</span>}
          {item.state === "INDEXING" && <span>Đã phát hành. Trợ lý trả lời được sau vài phút, lâu hơn khi vừa duyệt nhiều tài liệu.</span>}
          {item.state === "READY_TO_PUBLISH" && <span>Đã duyệt. Các tài liệu duyệt gần nhau được phát hành cùng lúc, sau khi lượt cập nhật trợ lý đang chạy (nếu có) kết thúc.</span>}
          {item.state === "SUPERSEDED" && <span>Trợ lý không dùng bản này: tài liệu đã có bản khác, hoặc hệ thống đã quay về bản phát hành trước đó.</span>}
          {item.progress && <span>{item.progress.label}{item.progress.percent ? ` (${item.progress.percent}%)` : ""}</span>}
          {item.flags.includes("NEW_VERSION_OF_SERVED") && item.state !== "ACTIVE" && !ENDED.includes(item.state) && <span>Đây là bản mới của tài liệu trợ lý đang dùng. Khi phát hành, bản này thay bản cũ.</span>}
          {item.state === "WAITING_EFFECTIVE" && item.replaces_newer && <span className="campus-warn">Trợ lý đang dùng một bản thêm sau bản này. Tới ngày trên, bản này sẽ thay bản đó; nếu không đúng ý, hãy từ chối bản này.</span>}
          {item.state === "AWAITING_REVIEW" && toLookAt(item) && <span className="campus-warn">{toLookAt(item)}.</span>}
          {undated(item) && <span className="campus-warn">Chưa có ngày hiệu lực. Người duyệt ghi ngày theo văn bản rồi mới phát hành được.</span>}
          {item.review_note && <span>Ghi chú khi duyệt: {item.review_note}</span>}
        </div>
        <span className="campus-pill" data-tone={status.tone}>{status.text}</span>
        {at >= 0 && item.state !== "ACTIVE" && (
          <ol className="kb-steps" aria-label="Các bước">{steps.map((step, i) => (
            <li key={step} aria-current={i === at ? "step" : undefined} data-done={i < at || undefined}>{STEP_LABELS[step]}{i < at && <span className="sr-only"> (xong)</span>}</li>))}</ol>
        )}
        {problem && <p role="alert" className="campus-alert" data-tone="danger">{whatNow(knowledgeErrorText(item.error_detail, item.error_code), item.can_retry)}</p>}
        <div className="campus-entry-actions">
          {item.can_approve && <button type="button" className="fluent-btn-secondary" disabled={busy} aria-expanded={undated(item) ? open === "approve" : undefined} onClick={() => undated(item) ? ask("approve") : void act(item, "approve", open === "approve" ? note : "")}>Duyệt</button>}
          {item.can_retry && <button type="button" className={item.can_approve ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={busy} onClick={() => void act(item, "retry")}>Thử lại</button>}
          {item.can_reject && <button type="button" className="fluent-btn-secondary" aria-expanded={open === "reject"} onClick={() => ask("reject")}>Từ chối</button>}
          {item.can_approve && !undated(item) && <button type="button" className="campus-text-button" aria-expanded={open === "approve"} onClick={() => ask("approve")}>Duyệt kèm ghi chú</button>}
          {item.can_revoke && <button type="button" className="campus-text-button" data-tone="danger" aria-expanded={open === "revoke"} onClick={() => ask("revoke")}>Thu hồi</button>}
        </div>
        {open && (
          <div className="campus-entry-form">
            <CheckedForm label={`Ghi chú cho ${item.title}`} submit={open === "approve" ? undated(item) ? "Duyệt với ngày này" : "Duyệt kèm ghi chú" : open === "reject" ? "Từ chối tài liệu" : "Thu hồi tài liệu"} danger={open !== "approve"} busy={busy}
              onClose={() => { setAsking(null); setNotes(old => ({ ...old, [item.version_id]: "" })); }} onSubmit={() => void act(item, open, note, open === "approve" && undated(item) ? dates[item.version_id] : "")}>
              {open === "approve" && undated(item) && <Field label="Bắt đầu hiệu lực" hint="Theo điều khoản thi hành của văn bản. Ngày còn ở phía trước thì hệ thống chờ tới ngày đó mới phát hành.">
                <DateInput required data-need="ngày bắt đầu hiệu lực" value={dates[item.version_id] || ""} onChange={event => setDates(old => ({ ...old, [item.version_id]: event.target.value }))} /></Field>}
              <Field wide label={open === "revoke" ? "Lý do thu hồi" : open === "reject" ? "Lý do từ chối" : "Ghi chú khi duyệt"} hint={open === "reject" ? "Người gửi sẽ thấy lý do này." : undefined}>
                <textarea rows={2} maxLength={1000} required={!(open === "approve" && undated(item))} data-min={open === "approve" ? undefined : 5} data-need={open === "revoke" ? "Lý do thu hồi (ít nhất 5 ký tự)" : open === "reject" ? "Lý do từ chối (ít nhất 5 ký tự)" : undefined}
                  value={notes[item.version_id] || ""} onChange={event => setNotes(old => ({ ...old, [item.version_id]: event.target.value }))} />
              </Field>
            </CheckedForm>
          </div>
        )}
        <div className="kb-extra">
          {/^https?:/.test(item.canonical_uri) && <a href={item.canonical_uri} target="_blank" rel="noreferrer" className="campus-text-button">Mở trang gốc<ExternalLink size={16} aria-hidden="true" /><span className="sr-only"> (mở thẻ mới)</span></a>}
          {!!item.checks.length && <details className="campus-more"><summary>Kết quả kiểm tra tự động{item.checks.some(check => !check.ok) ? ` (${item.checks.filter(check => !check.ok).length} chưa đạt)` : ""}</summary>
            <ul className="kb-checks">{item.checks.map(check => <li key={check.name} data-ok={check.ok}><span>{check.label}</span><strong>{!check.ok ? "Chưa đạt" : check.look ? "Cần xem" : "Đạt"}</strong>{check.detail && <small>{check.detail}</small>}</li>)}</ul></details>}
          {item.can_read_text && <DocumentReading versionId={item.version_id} filename={item.filename} />}
          {item.can_compare && <DocumentChanges versionId={item.version_id} title={item.title} />}
          {listing?.can_publish_directly && item.state !== "PROCESSING" && <AgentReview versionId={item.version_id} />}
        </div>
      </li>
    );
  };

  if (!layoutKnown) return <div className="campus-panel" data-testid="knowledge-documents"><AsyncState status="loading" loadingMessage="Đang tải…" /></div>;
  const items = [...(listing?.items ?? [])].sort((a, b) => urgency(a) - urgency(b));
  const current = items.filter(item => !ENDED.includes(item.state)), ended = items.filter(item => ENDED.includes(item.state));
  const waiting = current.filter(item => item.can_approve).length;
  return (
    <div className="kb-documents kb-add" data-testid="knowledge-documents">
      <section className="campus-panel" aria-label="Thêm một tài liệu">
        <h2>Thêm một tài liệu</h2>
        <CheckedForm className="kb-wide" label="Thêm một tài liệu" submit={busy ? "Đang gửi…" : !modeKnown ? "Đang tải…" : publishDirectly ? "Đăng tài liệu" : "Gửi duyệt"} busy={busy || !modeKnown}
          onEdit={() => { key.current = null; }} onSubmit={() => void send()}>
          <Field label="Tên tài liệu"><input name="title" value={draft.title} onChange={set("title")} required data-min={3} data-need="Tên tài liệu (ít nhất 3 ký tự)" maxLength={300} /></Field>
          <Field label="Đơn vị ban hành"><input name="owner_unit" value={draft.owner_unit} onChange={set("owner_unit")} required data-min={2} maxLength={160} /></Field>
          <Field label="Địa chỉ trang gốc"><input name="canonical_uri" type="url" value={draft.canonical_uri} onChange={set("canonical_uri")} required pattern="https://.*" data-need="Địa chỉ trang gốc (bắt đầu bằng https://)" placeholder="https://…huce.edu.vn/…" /></Field>
          <Field label="Bắt đầu hiệu lực" hint={publishDirectly ? "Theo điều khoản thi hành của văn bản." : "Chưa rõ thì để trống, người duyệt sẽ ghi ngày theo văn bản."}><DateInput type="date" name="effective_from" required={publishDirectly} data-need="ngày bắt đầu hiệu lực" value={draft.effective_from} onChange={set("effective_from")} /></Field>
          <FilePick label="Tệp PDF, Word (.docx) hoặc TXT" name="file" accept=".pdf,.docx,.txt" hint="Tối đa 50 MB. Tệp chữ dùng bảng mã UTF-8." required file={file} onFile={setFile} />
          {canDirect && (
            <div className="campus-field" data-wide role="group" aria-label="Cách đưa tài liệu vào hệ thống">
              <span className="campus-field-name" aria-hidden="true">Ai duyệt tài liệu này?</span>
              <div className="campus-options">
                <label><input type="radio" name="mode" checked={direct} onChange={() => setDirect(true)} />Tôi tự xác nhận và đăng ngay</label>
                <label><input type="radio" name="mode" checked={!direct} onChange={() => setDirect(false)} />Gửi một quản trị viên khác duyệt</label>
              </div>
            </div>
          )}
          {publishDirectly && <label className="campus-check" data-wide><input type="checkbox" required data-need="ô xác nhận văn bản chính thức" checked={attested} onChange={event => setAttested(event.target.checked)} />
            <span>Tôi xác nhận đây là văn bản chính thức, đúng nguồn và đúng phạm vi áp dụng.</span></label>}
          <p className="campus-note" data-wide>{publishDirectly
            ? "Hệ thống tự kiểm tra, phát hành và cập nhật trợ lý, thường trong vài phút. Bạn có thể thu hồi bất cứ lúc nào."
            : "Tài liệu cần một người khác duyệt. Sau khi họ đồng ý, các bước còn lại tự chạy."}</p>
        </CheckedForm>
      </section>
      <div ref={messages} className="kb-answer">
        {[error, listing ? loadError : ""].filter((message, index, all) => message && all.indexOf(message) === index).map(message =>
          <p key={message} role="alert" className="campus-alert" data-tone="danger">{message}</p>)}
        {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      </div>
      <section className="campus-panel" aria-label="Tiến độ tài liệu">
        <div className="campus-panel-head kb-progress-head"><h2>Tiến độ tài liệu</h2>{waiting > 0 && <span className="campus-pill" data-tone="warning">{waiting} chờ bạn duyệt</span>}
          <IconButton label="Tải lại" variant="outline" onClick={() => void load()} icon={<RefreshCw size={18} />} /></div>
        <WorkerNotice worker={listing?.worker} />
        {listing?.totals && <Totals stopped={listing.worker?.running === false} totals={listing.totals} shown={listing.items.length} searching={!!query}
          others={waiting > 0 ? current.filter(item => item.state === "AWAITING_REVIEW").length - waiting : 0} />}
        {listing && (!!search || !!listing.items.length) && <SearchField label="Tìm trong danh sách" placeholder="Tên tài liệu, tên tệp hoặc địa chỉ" value={search} onChange={setSearch} />}
        {listing && <BulkApproval busy={busy} approve={approveOne} onDone={load} items={listing.items.map(item => ({ ...item, note: toLookAt(item) || (undated(item) ? "Chưa có ngày hiệu lực, cần duyệt riêng để ghi ngày" : ""), facts: facts(item) }))} />}
        {!listing ? <AsyncState status={loadError ? "error" : "loading"} errorMessage={loadError} loadingMessage="Đang tải…" onRetry={() => void load()} />
          : !items.length && query ? <p role="status" className="campus-note">Không có tài liệu nào khớp “{query}”.</p>
          : !items.length ? <div className="campus-empty-state"><FileText aria-hidden="true" /><h2>Chưa có tài liệu nào</h2><p>Tài liệu bạn gửi sẽ hiện ở đây cùng từng bước xử lý.</p></div>
          : <>
            {current.length > 0 && <ul className="campus-entries">{current.map(row)}</ul>}
            {ended.length > 0 && <details className="campus-more"><summary>Không còn dùng, đã từ chối hoặc thu hồi ({ended.length})</summary><ul className="campus-entries">{ended.map(row)}</ul></details>}
          </>}
      </section>
    </div>
  );
}

/** How many documents there are, also when the list below holds only a part of them: a crawl can bring several hundred. */
/** `others`: waiting for approval, but not from this person: what somebody sent in, somebody else approves. */
function Totals({ totals, shown, searching, stopped, others }: { totals: Record<string, number>; shown: number; searching: boolean; stopped: boolean; others: number }) {
  const all = Object.values(totals).reduce((sum, count) => sum + count, 0), count = (state: string) => totals[state] ?? 0;
  if (!all) return null;
  const parts = [[count("ACTIVE"), "trợ lý đang dùng"], [count("AWAITING_REVIEW"), others > 0 ? `chờ duyệt (${others} tài liệu do bạn gửi, người khác duyệt)` : "chờ duyệt"], [count("NEEDS_ATTENTION"), "cần xử lý"],
    [["PROCESSING", "READY_TO_PUBLISH", "WAITING_EFFECTIVE", "INDEXING"].reduce((sum, state) => sum + count(state), 0), stopped ? "đang chờ bộ xử lý" : "đang chạy"]] as const;
  return <p className="campus-note">{all} tài liệu: {parts.filter(([number]) => number).map(([number, label]) => `${number} ${label}`).join(", ") || "không có tài liệu nào đang dùng"}.
    {all > shown && (searching ? ` Danh sách hiện ${shown} tài liệu khớp ô tìm kiếm.` : ` Danh sách hiện ${shown} tài liệu, tài liệu còn dở được xếp trước. Dùng ô tìm kiếm để thấy các tài liệu khác.`)}</p>;
}
