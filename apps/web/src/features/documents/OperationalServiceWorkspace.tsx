"use client";

import { useT } from "@/lib/i18n";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ChevronRight, FileText } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiClient, ApiClientError } from "@/lib/api/client";
import { assistantClientId } from "@/lib/assistant-state-service";
import { ServiceCatalog } from "./ServiceCatalog";
import { OPS_ENABLED, problemMessage, ticketsApi, type ServiceKind } from "@/lib/campus-ops-api";
import { OpenRequestNotice } from "../tickets/OpenRequestNotice";
import { SubmittedTickets } from "../tickets/SubmittedTickets";
import { chatDraftActorScope, useActorRouteState, useTabDraftOwner } from "../chat/route-drafts";
import { handoverReason, takeHandover } from "../chat/case-intent";
import { useConfirm } from "@/components/shared/ConfirmProvider";

type Kind = "STUDENT_CERTIFICATE" | "GRADE_APPEAL" | "GENERAL_SUPPORT";
type Form = { kind: Kind; purpose: string; recipient: string; course: string; reason: string };
type Draft = { id: string; version: number; form: Form; status: "DRAFT"; sent_to_university: false; updated_at: string };
type Preview = { preview_id: string; confirmation_token: string; expires_at: string; payload: { id: string; form: Form } };
type Pending = { preview_id: string; confirmation_token: string; client_id: string; confirmed: true };
const titles: Record<Kind, string> = { STUDENT_CERTIFICATE: "Giấy xác nhận sinh viên đang học", GRADE_APPEAL: "Phúc khảo kết quả học tập", GENERAL_SUPPORT: "Hỗ trợ thủ tục học vụ" };
const blank = (kind: Kind): Form => ({ kind, purpose: "", recipient: "", course: "", reason: "" });
const endpoint = "/v1/student-preparations";
// The chat leaves the question (see features/chat/case-intent.ts) so the case form opens with it; the student still reviews and sends.
export { HANDOVER_KEY as HANDOVER_QUESTION_KEY } from "../chat/case-intent";
type Sent = { ok: boolean; message: string; ticketId?: string; code?: string; dueAt?: string | null; provisional?: boolean };
const dueText = (iso: string) => new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" });
const SENT_KEY = "campus:sent-drafts";
function readSentDrafts(): Record<string, string> {
  try { const value = JSON.parse(window.localStorage.getItem(SENT_KEY) || "{}"); return value && typeof value === "object" ? value : {}; } catch { return {}; }
}
function writeSentDrafts(value: Record<string, string>) {
  try { window.localStorage.setItem(SENT_KEY, JSON.stringify(value)); } catch { /* private mode: the badge is session-only */ }
}

/** A signed-in account that is not a student sees the catalogue only. Audit 2026-12-17: every such account was told it
 * "manages sources" and sent to source administration, and the cards asked an already signed-in officer to sign in. */
function NonStudentNotice({ roles }: { roles: readonly string[] }) {
  const t = useT();
  const own = roles.includes("SUPPORT_OFFICER") ? { href: "/staff", label: t("osw.5q") }
    : roles.some(role => role === "KNOWLEDGE_ADMIN" || role === "SYSTEM_ADMIN") ? { href: "/knowledge/sources", label: t("osw.5") }
      : roles.includes("KNOWLEDGE_CONTRIBUTOR") ? { href: "/knowledge/documents", label: t("osw.5d") } : null;
  return <p data-testid="non-student-notice">{t("osw.4")} {own && <><Link href={own.href} className="underline">{own.label}</Link> {t("osw.6")} </>}
    <Link href="/login" className="underline">{t(own ? "osw.7" : "osw.7b")}</Link> {t("osw.8")}</p>;
}

export function OperationalServiceWorkspace({ history = false }: { history?: boolean }) {
  const t = useT();
  return <AppShell activeNav={history ? "tickets" : "services"} userRole="guest"><ScopedServiceContent history={history} /></AppShell>;
}

function ScopedServiceContent({ history }: { history: boolean }) {
  const t = useT();
  const owner = useTabDraftOwner();
  if (owner.enabled && !owner.scope) return (
    <div className="campus-workflow space-y-5">
      <header className="campus-page-heading">
        <div data-eyebrow={t("osw.35")}>
          <h1 className="text-2xl font-semibold">{history ? t("osw.33") : t("osw.34")}</h1>
          <p className="mt-2 text-sm">{t("oswx.1")}</p>
        </div>
      </header>
      <section className="campus-panel space-y-4">
        <p role="status" className="text-sm text-[var(--text-secondary)]">{t("osw.1")}</p>
        <div>
          <Link href={`/login?redirect=${encodeURIComponent(history ? "/tickets" : "/services")}`} className="fluent-btn-primary inline-flex">
            {t("osw.3")}
          </Link>
        </div>
      </section>
    </div>
  );
  return <ServiceContent key={owner.scope || "standalone"} history={history} ownerScope={owner.scope} />;
}

function ServiceContent({ history, ownerScope }: { history: boolean; ownerScope: string | null }) {
  const t = useT();
  type Actor = { user_id?: string; subject_id?: string; display_name: string; roles: string[] };
  const [actor, setActor] = useState<Actor | null>(null);
  const [rows, setRows] = useState<Draft[]>([]);
  const prefix = history ? "student-preparation:tickets:" : "student-preparation:services:";
  const [selected, setSelected] = useActorRouteState<Draft | null>(ownerScope, prefix + "selected", null);
  const [entries, setEntries] = useActorRouteState<Record<string, { selected: Draft | null; form: Form }>>(ownerScope, prefix + "entries", () => ({}));
  const [form, setForm] = useActorRouteState<Form>(ownerScope, prefix + "form", () => blank("GENERAL_SUPPORT"));
  const [editing, setEditing] = useActorRouteState(ownerScope, prefix + "editing", false);
  const [showHistory, setShowHistory] = useActorRouteState(ownerScope, prefix + "history", history);
  const [preview, setPreview] = useActorRouteState<Preview | null>(ownerScope, prefix + "preview", null);
  const [pending, setPending] = useActorRouteState<Pending | null>(ownerScope, prefix + "pending", null);
  const [reviewed, setReviewed] = useActorRouteState(ownerScope, prefix + "reviewed", false);
  const [uncertain, setUncertain] = useActorRouteState(ownerScope, prefix + "uncertain", false);
  const [error, setError] = useActorRouteState(ownerScope, prefix + "error", "");
  const [notice, setNotice] = useActorRouteState(ownerScope, prefix + "notice", "");
  const [working, setWorking] = useActorRouteState(ownerScope, prefix + "working", false);
  const [hasDraft, setHasDraft] = useActorRouteState(ownerScope, prefix + "has-draft", false);
  const [initializing, setInitializing] = useState(true);
  const busy = initializing || working;
  const [focusRequest, setFocusRequest] = useState(0);
  const confirm = useConfirm();
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [submitResult, setSubmitResult] = useState<Sent | null>(null);
  const [ticketsRefresh, setTicketsRefresh] = useState(0);
  // Notifications (in-app and push) link to /tickets?id=<case>; open that case.
  const [linkedTicketId, setLinkedTicketId] = useState<string | null>(null);
  useEffect(() => { setLinkedTicketId(new URLSearchParams(window.location.search).get("id")); }, []);
  // A draft stays on file after it is sent (the server has no draft deletion), so remember which version went out.
  const [sent, setSent] = useState<Record<string, string>>({});
  useEffect(() => { setSent(readSentDrafts()); }, []);
  const formPanel = useRef<HTMLElement>(null);
  const sendIntent = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const student = actor?.roles.includes("STUDENT");
  const api = () => new ApiClient();

  useEffect(() => {
    if (editing) {
      formPanel.current?.scrollIntoView({ block: "start", behavior: "instant" });
      formPanel.current?.focus({ preventScroll: true });
    }
  }, [editing, selected?.id, focusRequest]);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const user = await api().get<Actor>("/v1/users/me");
        if (!active) return;
        if (ownerScope && chatDraftActorScope(user) !== ownerScope) throw new Error("Tài khoản đã thay đổi; bản nháp riêng được giữ để đối chiếu.");
        if (!user.roles.includes("STUDENT")) { setActor(user); return; }
        const result = await api().get<{ items: Draft[] }>(endpoint);
        if (!active) return;
        const params = new URLSearchParams(window.location.search);
        const requestId = params.get("request");
        const kind = params.has("new") ? "STUDENT_CERTIFICATE" : params.get("kind");
        const requestedKind = !requestId && kind && Object.hasOwn(titles, kind) ? kind as Kind : null;
        const switchKind = requestedKind && (!hasDraft || form.kind !== requestedKind || selected !== null);
        const switchRecord = requestId && (!hasDraft || selected?.id !== requestId);
        const blocked = hasDraft && (switchKind || switchRecord) && (working || uncertain);
        let requested: Draft | null = null;
        if (switchRecord && !blocked) {
          requested = await api().get<Draft>(`${endpoint}/${encodeURIComponent(requestId!)}`);
          if (!active) return;
        }
        if (ownerScope) {
          const verified = await api().get<Actor>("/v1/users/me");
          if (!active) return;
          if (chatDraftActorScope(verified) !== ownerScope) throw new Error("Tài khoản đã thay đổi; bản nháp riêng được giữ để đối chiếu.");
        }
        setActor(user);
        setRows(result.items);
        if (blocked) { setError("Cần đọc lại kết quả lưu của bản nháp đang chờ trước khi chuyển sang hồ sơ khác."); return; }
        if (hasDraft && !requested && !switchKind) return;
        const retained = { ...entries, [selected?.id || "new:" + form.kind]: { selected, form } };
        if (requested) {
          const restored = retained[requested.id] || { selected: requested, form: requested.form };
          setEntries(retained); setSelected(restored.selected); setForm(restored.form);
          setEditing(true); setShowHistory(true); setHasDraft(true);
          setPreview(null); setPending(null); setReviewed(false);
        } else if (switchKind && requestedKind) {
          const restored = retained["new:" + requestedKind] || { selected: null, form: blank(requestedKind) };
          const handover = takeHandover();
          if (handover && !restored.form.reason.trim()) restored.form = { ...restored.form, reason: handoverReason(handover) };
          setEntries(retained); setSelected(restored.selected); setForm(restored.form);
          setEditing(true); setHasDraft(true); setPreview(null); setPending(null); setReviewed(false);
        }
      } catch (e) { if (active) setError(e instanceof Error ? e.message : "Chưa đọc được hồ sơ"); }
      finally { if (active) setInitializing(false); }
    })();
    return () => { active = false; };
  }, []);

  function activate(kind: Kind, row: Draft | null = null) {
    if (busy || uncertain) return;
    const retained = { ...entries, [selected?.id || "new:" + form.kind]: { selected, form } };
    const next = retained[row?.id || "new:" + kind] || { selected: row, form: row?.form || blank(kind) };
    setEntries(retained);
    setHasDraft(true);
    setSelected(next.selected); setForm(next.form); setEditing(true); setPreview(null); setPending(null); setReviewed(false); setError(""); setNotice("");
    setFocusRequest(value => value + 1);
    window.history.replaceState(window.history.state, "", row ? `${window.location.pathname}?request=${row.id}` : `${window.location.pathname}?kind=${kind}`);
  }
  function choose(kind: Kind) { activate(kind); }
  // Sends a saved draft to the internal one-stop workflow. The key is derived from the draft id and version, so a
  // retry (or a second click) of the same version replays the same ticket instead of creating a duplicate.
  async function submitDraft(row: Draft): Promise<boolean> {
    const lines = [
      row.form.purpose.trim() && `Mục đích: ${row.form.purpose.trim()}`,
      row.form.recipient.trim() && `Đơn vị nhận: ${row.form.recipient.trim()}`,
      row.form.course.trim() && `Học phần: ${row.form.course.trim()}`,
      row.form.reason.trim() && `Nội dung: ${row.form.reason.trim()}`,
    ].filter(Boolean) as string[];
    const summary = lines.join("\n");
    if (summary.length < 10) {
      setSubmitResult({ ok: false, message: "Nháp còn quá ngắn. Hãy mở nháp, bổ sung nội dung rồi lưu lại trước khi gửi." });
      return false;
    }
    if (!(await confirm({ title: t("osw.14") + "?", description: t("osw.12"),
      details: [{ label: "Loại hồ sơ", value: titles[row.form.kind] }, ...lines.map(line => { const [label, ...rest] = line.split(": "); return { label, value: rest.join(": ") }; })],
      confirmLabel: t("osw.29"), cancelLabel: t("osw.13") }))) return false;
    setSubmittingId(row.id); setSubmitResult(null);
    try {
      const fields = Object.fromEntries(Object.entries({ purpose: row.form.purpose, recipient: row.form.recipient, course: row.form.course, reason: row.form.reason })
        .filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()]));
      const ticket = await ticketsApi.submit({ service_kind: row.form.kind as ServiceKind, title: titles[row.form.kind], summary, fields }, `draft-${row.id}-v${row.version}`);
      setSubmitResult({ ok: true, message: `Đã gửi hồ sơ ${ticket.code} đến bộ phận Một cửa.`, ticketId: ticket.id, code: ticket.code,
        dueAt: ticket.due_at, provisional: !!ticket.sla_basis && ticket.sla_basis !== "WORKING_DAYS_APPROVED" });
      setSent(current => { const next = { ...current, [`${row.id}-v${row.version}`]: ticket.code }; writeSentDrafts(next); return next; });
      setTicketsRefresh(value => value + 1);
      window.dispatchEvent(new Event("campus:notifications-changed"));
      return true;
    } catch (e) {
      setSubmitResult({ ok: false, message: problemMessage(e, "Chưa gửi được hồ sơ. Nháp của bạn vẫn được giữ nguyên.") });
      return false;
    } finally { setSubmittingId(null); }
  }
  function edit(patch: Partial<Form>) { setHasDraft(true); setForm(current => ({ ...current, ...patch })); setPreview(null); setPending(null); setReviewed(false); setNotice(""); }
  async function prepare() {
    if (busy) return;
    setWorking(true); setError(""); setNotice("");
    try {
      const result = await api().post<Preview>(`${endpoint}/preview`, { form, document_id: selected?.id ?? null, expected_version: selected?.version ?? 0 });
      setPreview(result); setReviewed(false);
      setPending({ preview_id: result.preview_id, confirmation_token: result.confirmation_token, client_id: assistantClientId(), confirmed: true });
    } catch (e) { setError(e instanceof Error ? e.message : "Chưa xem trước được; nội dung được giữ"); }
    finally { setWorking(false); }
  }
  // send: after the reviewed draft is saved, it goes straight to the one-stop queue (one confirmation, same idempotent key
  // as the "Gửi hồ sơ" button of the drafts list). Without send it stays a draft in the student's account.
  async function save(send = false) {
    if (!pending || !reviewed || busy) return;
    setWorking(true); setUncertain(true); setError("");
    try {
      const result = await api().post<{ effect: string; document: Draft; receipt_id: string }>(`${endpoint}/save`, pending);
      if (result.effect !== "draft_saved" || result.document.id !== preview?.payload.id || result.document.sent_to_university !== false) throw new Error("Chưa xác nhận được kết quả lưu");
      setSelected(result.document); setForm(result.document.form);
      setEntries(current => ({ ...current, [result.document.id]: { selected: result.document, form: result.document.form },
        ...(!selected ? { ["new:" + result.document.form.kind]: { selected: null, form: blank(result.document.form.kind) } } : {}) }));
      setRows(current => [result.document, ...current.filter(r => r.id !== result.document.id)]);
      setPreview(null); setPending(null); setUncertain(false); setShowHistory(true);
      setNotice(send ? "" : `Đã lưu nháp · Biên nhận ${result.receipt_id}. Chưa gửi đến trường.`);
      if (mounted.current) window.history.replaceState(window.history.state, "", `${window.location.pathname}?request=${result.document.id}`);
      if (send && await submitDraft(result.document) && mounted.current) setEditing(false);
    } catch (e) {
      setUncertain(!(e instanceof ApiClientError && e.problem.status >= 400 && e.problem.status < 500));
      setError(e instanceof Error ? e.message : "Chưa rõ kết quả lưu; đọc lại bằng cùng mã lưu");
    } finally { setWorking(false); }
  }

  const visibleRows = selected && !rows.some(row => row.id === selected.id) ? [selected, ...rows] : rows;

  return <>
    <div className="campus-workflow space-y-5">
      <header className="campus-page-heading"><div data-eyebrow={t("osw.35")}><h1 className="text-2xl font-semibold">{history ? t("osw.33") : t("osw.34")}</h1><p className="mt-2 text-sm">{actor?.display_name ? `${actor.display_name} · ` : ""}{t("oswx.1")}</p></div></header>
      {history && <p className="campus-alert text-sm" data-tone="info" role="status">{t("oswx.2")}</p>}
      {!history && <p className="sr-only" role="status">{t("oswx.2")}</p>}
      {error && <p role="alert" className="campus-alert text-xs" data-tone="danger">{error} {t("oswx.3")}</p>}
      {busy && <p role="status" className="text-sm text-[var(--text-secondary)]">{t("osw.2")}</p>}
      {notice && <p role="status" className="campus-alert text-xs" data-tone="success">{notice}</p>}
      {submitResult && <div role={submitResult.ok ? "status" : "alert"} data-testid="draft-submit-result"
        className={"space-y-1 rounded-xl border p-3 text-sm " + (submitResult.ok ? "border-[var(--color-primary)] bg-[var(--color-primary-light)]" : "border-[var(--border-color)]")}>
        <p className="font-medium">{submitResult.message}</p>
        {submitResult.ok && submitResult.dueAt && <p data-testid="draft-submit-due">{t("oswx.7")}: <strong>{dueText(submitResult.dueAt)}</strong>{submitResult.provisional ? ` · ${t("stx.45")}` : ""}</p>}
        {submitResult.ok && submitResult.ticketId && !history && <Link className="underline" href={`/tickets?id=${encodeURIComponent(submitResult.ticketId)}`}>{t("oswx.8")}</Link>}
        {submitResult.ok && history && <p className="text-xs text-[var(--text-secondary)]">{t("oswx.9")}</p>}
      </div>}
      {!actor && !busy && <Link href="/login" className="fluent-btn-primary">{t("osw.3")}</Link>}
      {actor && !student && <NonStudentNotice roles={actor.roles} />}
      {!editing && history && !!student && <Link href="/services" className="fluent-btn-primary w-fit">{t("osw.9")}</Link>}
      {!editing && !history && <ServiceCatalog preparationOnly authenticated={!!student} signedIn={!!actor} onChoose={choose} onCertificate={() => choose("STUDENT_CERTIFICATE")} onHistory={() => setShowHistory(true)} />}
      {student && editing && <section ref={formPanel} tabIndex={-1} aria-label={t("osw.30")} className="campus-panel space-y-4">
        <button type="button" className="fluent-btn-secondary" disabled={busy || uncertain} onClick={() => { setEditing(false); setPreview(null); setPending(null); }}>{history ? t("osw.26") : t("osw.27")}</button>
        <h2 className="text-xl font-semibold">Chuẩn bị {titles[form.kind].toLocaleLowerCase("vi")}</h2>
        {!selected && <OpenRequestNotice kind={form.kind} />}
        {selected && <p className="text-sm">{t("oswx.6", { id: selected.id, v: selected.version })}</p>}
        {form.kind === "GRADE_APPEAL" && <p>{t("osw.15")}</p>}
        {form.kind === "STUDENT_CERTIFICATE" && <p>{t("osw.16")}</p>}
        <fieldset disabled={busy || uncertain} className="space-y-4">
          {form.kind === "STUDENT_CERTIFICATE" && <><label className="block">{t("osw.17")}<input className="fluent-input mt-1 w-full" maxLength={2000} value={form.purpose} onChange={e => edit({ purpose: e.target.value })} /></label><label className="block">{t("osw.18")}<input className="fluent-input mt-1 w-full" maxLength={500} value={form.recipient} onChange={e => edit({ recipient: e.target.value })} /></label></>}
          {form.kind === "GRADE_APPEAL" && <label className="block">{t("osw.19")}<input className="fluent-input mt-1 w-full" maxLength={500} value={form.course} onChange={e => edit({ course: e.target.value })} /></label>}
          <label className="block">{t("osw.20")}<span aria-hidden="true" className="text-[var(--color-danger,#b91c1c)]"> *</span><textarea className="fluent-input mt-1 w-full" rows={5} maxLength={6000} required aria-label={t("osw.20")} aria-describedby="osw-reason-hint" value={form.reason} onChange={e => edit({ reason: e.target.value })} /></label>
          <button type="button" className="fluent-btn-primary" disabled={!form.reason.trim()} onClick={() => void prepare()}>{t("osw.21")}</button>
          {/* The button stayed grey with no reason given; say what it waits for. */}
          {!form.reason.trim() && <p id="osw-reason-hint" className="text-xs text-[var(--text-secondary)]">{t("osw.36")}</p>}
        </fieldset>
        {preview && <section aria-label={t("osw.21")} className="space-y-4 rounded-2xl border border-[var(--border-color)] bg-[var(--surface-card)] p-4 sm:p-5">
          <div><h3 className="text-base font-semibold">{t("osw.22")}</h3><p className="text-sm text-[var(--text-secondary)]">{titles[preview.payload.form.kind]}</p></div>
          <dl className="grid grid-cols-1 gap-x-4 gap-y-2 rounded-xl bg-[var(--surface-subtle)] p-3 text-sm sm:grid-cols-[auto_1fr]">
            {actor?.display_name && <><dt className="text-[var(--text-secondary)]">{t("osw.37")}</dt><dd className="font-medium">{actor.display_name}</dd></>}
            {preview.payload.form.purpose && <><dt className="text-[var(--text-secondary)]">Mục đích</dt><dd className="font-medium break-words">{preview.payload.form.purpose}</dd></>}
            {preview.payload.form.recipient && <><dt className="text-[var(--text-secondary)]">Đơn vị nhận</dt><dd className="font-medium break-words">{preview.payload.form.recipient}</dd></>}
            {preview.payload.form.course && <><dt className="text-[var(--text-secondary)]">Học phần tự khai</dt><dd className="font-medium break-words">{preview.payload.form.course}</dd></>}
            {preview.payload.form.reason && <><dt className="text-[var(--text-secondary)]">Nội dung</dt><dd className="whitespace-pre-wrap break-words">{preview.payload.form.reason}</dd></>}
          </dl>
          <p className="text-xs text-[var(--text-secondary)]">{t(OPS_ENABLED ? "osw.40" : "osw.23")}</p>
          <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={reviewed} disabled={busy || uncertain} onChange={e => setReviewed(e.target.checked)} /> {t("osw.24")}</label>
          <div className="flex flex-wrap gap-2">{uncertain
          ? <button type="button" className="fluent-btn-primary" disabled={busy || !reviewed} onClick={() => void save(sendIntent.current)}>{t("osw.31")}</button>
          : <>{OPS_ENABLED && <button type="button" className="fluent-btn-primary" data-testid="preview-send" disabled={busy || !reviewed} onClick={() => { sendIntent.current = true; void save(true); }}>{submittingId ? t("osw.28") : t("osw.38")}</button>}
            <button type="button" className={OPS_ENABLED ? "fluent-btn-secondary" : "fluent-btn-primary"} data-testid="preview-save" disabled={busy || !reviewed} onClick={() => { sendIntent.current = false; void save(false); }}>{OPS_ENABLED ? t("osw.39") : t("osw.32")}</button></>}</div>
          {!reviewed && !busy && <p className="text-xs text-[var(--text-secondary)]" data-testid="preview-needs-review">Đánh dấu “{t("osw.24")}” để lưu hoặc gửi.</p>}
        </section>}
        <Link href="/chat" className="underline">{t("osw.25")}</Link>
      </section>}
      {student && showHistory && (
        <section className="campus-panel space-y-4">
          <h2 className="text-lg font-semibold">{t("osw.10")}</h2>
          {!visibleRows.length && !busy && (
            <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-[var(--border-color)] py-8 text-center">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-[var(--color-primary-light)] text-[var(--color-primary)]">
                <FileText className="h-5 w-5" aria-hidden="true" />
              </div>
              <p className="text-sm text-[var(--text-secondary)]">{t("osw.11")}</p>
            </div>
          )}
          <ul className="space-y-3">
            {visibleRows.map(row => (
              <li
                key={row.id}
                className="overflow-hidden rounded-[12px] border border-[var(--border-color)] bg-[var(--surface-card)] transition hover:border-[var(--color-border-strong)]"
              >
                <button
                  type="button"
                  disabled={busy || uncertain}
                  className="campus-record-option group flex min-h-[56px] w-full items-center justify-between gap-3 bg-transparent p-3.5 text-left transition hover:bg-[var(--surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--color-primary)] disabled:cursor-not-allowed disabled:opacity-50"
                  onClick={() => activate(row.form.kind, row)}
                >
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <strong className="font-semibold">{titles[row.form.kind]}</strong>
                    <span className="block truncate text-sm text-[var(--text-secondary)]">
                      {(row.form.reason.trim() || row.form.purpose).replace(/\s+/g, " ").trim().slice(0, 80)}
                    </span>
                    <span className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--color-primary-light)] px-2 py-0.5 font-medium text-[var(--color-primary)]">
                        <FileText className="h-3 w-3" aria-hidden="true" />
                        <span>{t("oswx.4", { v: row.version })}</span>
                      </span>
                      <span>{t("oswx.5")} · {new Date(row.updated_at).toLocaleString("vi-VN")}</span>
                    </span>
                  </div>
                  <ChevronRight className="h-5 w-5 shrink-0 text-[var(--text-secondary)] transition-colors group-hover:text-[var(--color-primary)]" aria-hidden="true" />
                </button>
                {OPS_ENABLED && (
                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border-color)] bg-[var(--surface-subtle)] px-3.5 py-2.5">
                    {sent[`${row.id}-v${row.version}`] ? (
                      <span className="text-sm text-[var(--color-success)]" role="status" data-testid={`draft-sent-${row.id}`}>Đã gửi hồ sơ {sent[`${row.id}-v${row.version}`]}</span>
                    ) : (
                      <button type="button" className="fluent-btn-secondary min-h-[44px]" data-testid={`draft-submit-${row.id}`} disabled={busy || uncertain || !!submittingId}
                        onClick={() => { setSubmitResult(null); void submitDraft(row); }}>{submittingId === row.id ? t("osw.28") : t("osw.14")}</button>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {student && history && OPS_ENABLED && <SubmittedTickets headingLevel={2} initialId={submitResult?.ticketId ?? linkedTicketId} refreshToken={ticketsRefresh} />}
    </div>
  </>;
}
