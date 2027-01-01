"use client";

import { DoneMark } from "@/components/brand/DoneMark";
import { PageMark } from "@/components/brand/page-mark";
import { useT, type MessageKey } from "@/lib/i18n";
import React, { useEffect, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { usePageOpen } from "@/lib/features";
import { AlertCircle, ArrowLeft, ArrowRight, CheckCircle2, FileText, Info, Plus, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiClient, ApiClientError } from "@/lib/api/client";
import { assistantClientId } from "@/lib/assistant-state-service";
import { ServiceCatalog } from "./ServiceCatalog";
import { OPS_ENABLED, problemMessage, ticketsApi, type ServiceKind, type Ticket } from "@/lib/campus-ops-api";
import { OpenRequestNotice } from "../tickets/OpenRequestNotice";
import { SubmittedTickets } from "../tickets/SubmittedTickets";
import { stepBack } from "@/lib/history-guard";
import { chatDraftActorScope, useActorRouteState, useTabDraftOwner, useUnsentDraft } from "../chat/draft-store";
import { handoverReason, takeHandover } from "../chat/case-intent";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { useShellActor } from "@/lib/shell-actor";
import { IconButton } from "@/components/shared/IconButton";
import { whenIn } from "@/lib/vn-date";

type Kind = "STUDENT_CERTIFICATE" | "GRADE_APPEAL" | "GENERAL_SUPPORT";
type Form = { kind: Kind; purpose: string; recipient: string; course: string; reason: string };
type Draft = { id: string; version: number; form: Form; status: "DRAFT"; sent_to_university: false; updated_at: string };
type Preview = { preview_id: string; confirmation_token: string; expires_at: string; payload: { id: string; form: Form } };
type Pending = { preview_id: string; confirmation_token: string; client_id: string; confirmed: true };
const titles: Record<Kind, string> = { STUDENT_CERTIFICATE: "Giấy xác nhận sinh viên đang học", GRADE_APPEAL: "Phúc khảo kết quả học tập", GENERAL_SUPPORT: "Hỗ trợ thủ tục học vụ" };
const NEEDS: Record<Kind, MessageKey> = { STUDENT_CERTIFICATE: "svc.certNeeds", GRADE_APPEAL: "svc.appealNeeds", GENERAL_SUPPORT: "svc.supportNeeds" };
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1) + (text.endsWith(".") ? "" : ".");
const titleKeys: Record<Kind, MessageKey> = { STUDENT_CERTIFICATE: "svc.certTitle", GRADE_APPEAL: "svc.appealTitle", GENERAL_SUPPORT: "svc.supportTitle" };
const blank = (kind: Kind): Form => ({ kind, purpose: "", recipient: "", course: "", reason: "" });
const endpoint = "/v1/student-preparations";
// The chat leaves the question (see features/chat/case-intent.ts) so the case form opens with it; the student still reviews and sends.
export { HANDOVER_KEY as HANDOVER_QUESTION_KEY } from "../chat/case-intent";
type Sent = { ok: boolean; message: string; ticketId?: string; code?: string; dueAt?: string | null; provisional?: boolean };
/** What the officer reads: the filled parts of the form, one per line. */
const summaryLines = (form: Form) => [
  form.purpose.trim() && `Mục đích: ${form.purpose.trim()}`,
  form.recipient.trim() && `Đơn vị nhận: ${form.recipient.trim()}`,
  form.course.trim() && `Học phần: ${form.course.trim()}`,
  form.reason.trim() && `Nội dung: ${form.reason.trim()}`,
].filter(Boolean) as string[];
/** The one-stop queue takes at most this much text for a case (submit_ticket of the campus operations service). */
const SUMMARY_MAX = 4000;
const REASON_MIN = 10;
/** Room left for the reason once the other parts of the form are written down. */
const reasonMax = (form: Form) => Math.max(REASON_MIN, SUMMARY_MAX - summaryLines({ ...form, reason: "x" }).join("\n").length + 1);
const SENT_KEY = "campus:sent-drafts";
/** The case a draft became. It carries whole seconds, the draft fractions of one: sent right after saving, it would look older than its draft. */
const caseOf = (row: Draft, cases: Ticket[]) => cases.find(ticket => ticket.service_kind === row.form.kind
  && Date.parse(ticket.created_at) + 1000 > Date.parse(row.updated_at) && ticket.summary === summaryLines(row.form).join("\n"));
const same = (a: Form, b: Form) => (Object.keys(b) as (keyof Form)[]).every(key => (a[key] ?? "").trim() === (b[key] ?? "").trim());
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
  const open = usePageOpen();
  return <p data-testid="non-student-notice" className="campus-alert" data-tone="info"><Info size={18} aria-hidden="true" /><span>{t("osw.4")} {own && open(own.href) && <><Link href={own.href}>{own.label}</Link> {t("osw.6")} </>}
    <Link href="/login">{t(own ? "osw.7" : "osw.7b")}</Link> {t("osw.8")}</span></p>;
}

export function OperationalServiceWorkspace({ history = false }: { history?: boolean }) {
  const t = useT();
  return <AppShell activeNav={history ? "tickets" : "services"} userRole="guest"><ScopedServiceContent history={history} /></AppShell>;
}

function ScopedServiceContent({ history }: { history: boolean }) {
  const t = useT();
  const owner = useTabDraftOwner();
  if (owner.enabled && !owner.scope) return (
    <div className="campus-page services-page">
      <PageHead history={history} />
      {!history && <ServiceCatalog authenticated={false} onChoose={() => undefined} />}
      {history && <section className="campus-panel campus-empty-state">
        <FileText aria-hidden="true" />
        <div role="status"><h2>{t("osw.1")}</h2></div>
        <Link href="/login?redirect=%2Ftickets" className="fluent-btn-primary">{t("osw.3")}</Link>
      </section>}
    </div>
  );
  return <ServiceContent key={owner.scope || "standalone"} history={history} ownerScope={owner.scope} />;
}

/** Title, what the page is for, and where a sent case really goes. */
function PageHead({ history, action = null }: { history: boolean; action?: React.ReactNode }) {
  const t = useT();
  return (
    <header className="campus-page-heading">
      <div>
        <h1><PageMark />{history ? t("osw.33") : t("osw.34")}</h1>
        <p className="campus-data-note"><Info size={16} aria-hidden="true" />{t("oswx.2")}</p>
      </div>
      {action}
    </header>
  );
}

function ServiceContent({ history, ownerScope }: { history: boolean; ownerScope: string | null }) {
  const t = useT();
  type Actor = { user_id?: string; subject_id?: string; display_name: string; roles: string[] };
  const [actor, setActor] = useState<Actor | null>(null);
  // The server failed rather than refused: signing in again would not help, asking once more may.
  const [unread, setUnread] = useState(false);
  const [attempt, setAttempt] = useState(0);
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
  const unsent = (draft: { selected: Draft | null; form: Form }) => !!draft.form.reason.trim() && draft.form.reason.trim() !== (draft.selected?.form.reason ?? "").trim();
  useUnsentDraft(ownerScope, prefix + "form", unsent({ selected, form }) || Object.entries(entries).some(([key, draft]) => key !== (selected?.id || "new:" + form.kind) && unsent(draft)));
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
  // A draft stays on file after it is sent, until its owner deletes it, so remember which version went out.
  const [sent, setSent] = useState<Record<string, string>>({});
  useEffect(() => { setSent(readSentDrafts()); }, []);
  // On another device that memory is empty: a case with the same words, sent after the draft was last saved, is that draft.
  const [cases, setCases] = useState<Ticket[] | null>(null);
  // A send whose answer never came may have arrived all the same: the draft as it went out, until that is known.
  const [unsure, setUnsure] = useActorRouteState<Record<string, Draft>>(ownerScope, "student-preparation:unsure", () => ({}));
  const formPanel = useRef<HTMLElement>(null);
  const sendIntent = useRef(false);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const student = actor?.roles.includes("STUDENT");
  const api = () => new ApiClient();
  // The shell has just read the account: a student's drafts and cases are asked for with it, not one after the other.
  // Who is signed in is still checked below, and once more after everything has been read.
  const shell = useShellActor();
  const knownStudent = !!ownerScope && !!shell?.loaded && shell.roles.includes("STUDENT");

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
        const readDrafts = () => api().get<{ items: Draft[] }>(endpoint);
        const readCases = () => ticketsApi.mine().catch(() => null);
        const early = knownStudent ? { drafts: readDrafts(), cases: OPS_ENABLED && history ? readCases() : null } : null;
        early?.drafts.catch(() => undefined); // reported where it is awaited
        const user = await api().get<Actor>("/v1/users/me");
        if (!active) return;
        if (ownerScope && chatDraftActorScope(user) !== ownerScope) throw new Error(t("oswe.account"));
        if (!user.roles.includes("STUDENT")) { setActor(user); return; }
        const result = await (early?.drafts ?? readDrafts());
        const mine = OPS_ENABLED && (history || result.items.length > 0) ? await (early?.cases ?? readCases()) : null;
        if (!active) return;
        const params = new URLSearchParams(window.location.search);
        const requestId = params.get("request");
        const course = params.get("course")?.trim();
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
          if (chatDraftActorScope(verified) !== ownerScope) throw new Error(t("oswe.account"));
        }
        setActor(user);
        setRows(result.items);
        setCases(mine?.items ?? null);
        // A send that was never answered turns out to have arrived: what is sent from here on is meant to be another case.
        if (mine) for (const row of Object.values(unsure)) {
          const arrived = caseOf(row, mine.items);
          if (arrived) { rememberSent(row, arrived.code); setUnsure(({ [row.id]: _known, ...others }) => others); }
        }
        if (blocked) { setError(t("oswe.pending")); return; }
        if (hasDraft && !requested && !switchKind) {
          // Saved again elsewhere since, on this site or on another device, and nothing typed here: the newer one is on show.
          const newer = result.items.find(row => row.id === selected?.id && row.version > selected.version);
          if (newer && same(form, selected!.form)) { setSelected(newer); setForm(newer.form); setPreview(null); setPending(null); setReviewed(false); setNotice(""); }
          return;
        }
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
          // The mark page names the course the student wants marked again.
          if (requestedKind === "GRADE_APPEAL" && course && !restored.form.course.trim()) restored.form = { ...restored.form, course: course.slice(0, 500) };
          setEntries(retained); setSelected(restored.selected); setForm(restored.form);
          setEditing(true); setHasDraft(true); setPreview(null); setPending(null); setReviewed(false);
        }
      } catch (e) {
        if (!active) return;
        setError(e instanceof Error ? e.message : t("oswe.read"));
        setUnread(e instanceof ApiClientError && e.status !== 401 && e.status !== 403);
      }
      finally { if (active) setInitializing(false); }
    })();
    return () => { active = false; };
  }, [attempt]);

  function activate(kind: Kind, row: Draft | null = null) {
    if (busy || uncertain) return;
    const retained = { ...entries, [selected?.id || "new:" + form.kind]: { selected, form } };
    const next = retained[row?.id || "new:" + kind] || { selected: row, form: row?.form || blank(kind) };
    setEntries(retained);
    setHasDraft(true);
    setSelected(next.selected); setForm(next.form); setEditing(true); setPreview(null); setPending(null); setReviewed(false); setError(""); setNotice("");
    setFocusRequest(value => value + 1);
    // The form takes the place of the lists: a step back returns to them.
    const address = `${window.location.pathname}?${row ? `request=${row.id}` : `kind=${kind}`}`;
    if (editing) window.history.replaceState(window.history.state, "", address); else window.history.pushState({ opened: "form" }, "", address);
  }
  const closeForm = () => { setEditing(false); setPreview(null); setPending(null); };
  const goBack = () => {
    closeForm();
    if (window.history.state?.opened === "form") stepBack(); else window.history.replaceState(null, "", window.location.pathname);
  };
  // Sent: the browser returns to the lists first, and closes the form there. The case just sent then opens over them like any other, and no step is left over.
  const returning = useRef(false);
  const formSent = () => { if (window.history.state?.opened === "form") { returning.current = true; stepBack(); } else goBack(); };
  const moved = useRef<() => void>(() => {}), formAddress = useRef("");
  useEffect(() => { if (editing) formAddress.current = window.location.href; });
  moved.current = () => {
    const address = new URLSearchParams(window.location.search);
    if (address.has("request") || address.has("kind")) { if (!editing) { setEditing(true); setAttempt(value => value + 1); } }
    else if (editing && (busy || uncertain) && !returning.current) window.history.pushState({ opened: "form" }, "", formAddress.current); // it is being saved: the button is locked as well
    else if (editing) closeForm();
    returning.current = false;
  };
  useEffect(() => {
    const path = window.location.pathname, pop = () => { if (window.location.pathname === path) moved.current(); };
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);
  function choose(kind: Kind) { activate(kind); }
  // Sends a saved draft to the internal one-stop workflow. The key is derived from the draft id and version, so a
  // retry (or a second click) of the same version replays the same ticket instead of creating a duplicate.
  // `reviewed`: the student has just read the whole case back and ticked it, so it is not asked a second time.
  async function submitDraft(row: Draft, reviewed = false): Promise<boolean> {
    const lines = summaryLines(row.form);
    const summary = lines.join("\n");
    if (summary.length < 10) {
      setSubmitResult({ ok: false, message: t("oswe.short") });
      return false;
    }
    if (!reviewed && !(await confirm({ title: t("osw.14") + "?", description: t("osw.12"),
      details: [{ label: t("oswx.21"), value: t(titleKeys[row.form.kind]) }, ...lines.map(line => { const [label, ...rest] = line.split(": "); return { label, value: rest.join(": ") }; })],
      confirmLabel: t("osw.29"), cancelLabel: t("osw.13") }))) return false;
    setSubmittingId(row.id); setSubmitResult(null);
    let before: Draft | undefined = unsure[row.id];
    try {
      if (before && before.version !== row.version) { // the draft was saved since, so it would go out as another case
        const arrived = caseOf(before, (await ticketsApi.mine()).items);
        setUnsure(({ [row.id]: _known, ...others }) => others);
        const old = before; before = undefined;
        if (arrived) rememberSent(old, arrived.code);
        if (arrived && arrived.status !== "CANCELLED") {
          if (summaryLines(old.form).join("\n") !== summary) { setSubmitResult({ ok: false, message: t("oswe.arrived", { code: arrived.code }) }); return false; }
          return wasSent(row, arrived);
        }
      }
      const fields = Object.fromEntries(Object.entries({ purpose: row.form.purpose, recipient: row.form.recipient, course: row.form.course, reason: row.form.reason })
        .filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()]));
      const ticket = await ticketsApi.submit({ service_kind: row.form.kind as ServiceKind, title: titles[row.form.kind], summary, fields }, `draft-${row.id}-v${row.version}`);
      setUnsure(({ [row.id]: _known, ...others }) => others);
      if (ticket.status === "CANCELLED") { // the case of the first send, cancelled since: nothing went out now
        rememberSent(row, ticket.code);
        setSubmitResult({ ok: false, message: t("oswe.cancelled", { code: ticket.code }) });
        return false;
      }
      return wasSent(row, ticket);
    } catch (e) {
      const refused = e instanceof ApiClientError && e.status >= 400 && e.status < 500, first = before ?? row;
      if (!refused) setUnsure(current => ({ ...current, [row.id]: first }));
      setSubmitResult({ ok: false, message: problemMessage(e, t("oswe.send")) + (refused ? "" : ` ${t("oswe.again")}`) });
      return false;
    } finally { setSubmittingId(null); }
  }
  const rememberSent = (row: Draft, code: string) => setSent(current => { const next = { ...current, [`${row.id}-v${row.version}`]: code }; writeSentDrafts(next); return next; });
  function wasSent(row: Draft, ticket: Ticket) {
    setSubmitResult({ ok: true, message: t("oswe.sent", { code: ticket.code }), ticketId: ticket.id, code: ticket.code,
      dueAt: ticket.due_at, provisional: !!ticket.sla_basis && ticket.sla_basis !== "WORKING_DAYS_APPROVED" });
    rememberSent(row, ticket.code);
    setTicketsRefresh(value => value + 1);
    window.dispatchEvent(new Event("campus:notifications-changed"));
    return true;
  }
  async function discard(row: Draft) {
    const code = sentCode(row);
    if (!(await confirm({ title: t("oswx.23"), description: code ? t("oswx.25", { code }) : t("oswx.24"), destructive: true,
      details: [{ label: t("oswx.21"), value: t(titleKeys[row.form.kind]) }, ...(excerpt(row) ? [{ label: t("osw.20"), value: excerpt(row) }] : [])],
      confirmLabel: t("oswx.23"), cancelLabel: t("osw.13") }))) return;
    setWorking(true); setError(""); setNotice("");
    try {
      await api().post(`${endpoint}/${encodeURIComponent(row.id)}/discard`, { expected_version: row.version });
      setRows(current => current.filter(r => r.id !== row.id));
      setEntries(({ [row.id]: _gone, ...others }) => others);
      if (selected?.id === row.id) {
        setSelected(null); setForm(blank("GENERAL_SUPPORT")); setHasDraft(false);
        const url = new URL(window.location.href); url.searchParams.delete("request"); url.searchParams.delete("kind");
        window.history.replaceState(window.history.state, "", url.pathname + url.search);
      }
      setNotice(t("oswx.26"));
    } catch (e) { setError(e instanceof Error ? e.message : t("oswx.27")); }
    finally { setWorking(false); }
  }
  function edit(patch: Partial<Form>) { setHasDraft(true); setForm(current => ({ ...current, ...patch })); setPreview(null); setPending(null); setReviewed(false); setNotice(""); }
  async function prepare() {
    if (busy) return;
    const short = form.reason.trim().length < REASON_MIN, long = summaryLines(form).join("\n").length > SUMMARY_MAX;
    if (short || long) { setNotice(""); setError(short ? t("oswe.reasonShort", { n: REASON_MIN }) : t("oswe.long", { n: reasonMax(form).toLocaleString("vi-VN") })); return; }
    setWorking(true); setError(""); setNotice("");
    try {
      const result = await api().post<Preview>(`${endpoint}/preview`, { form, document_id: selected?.id ?? null, expected_version: selected?.version ?? 0 });
      setPreview(result); setReviewed(false); setFocusRequest(value => value + 1);
      setPending({ preview_id: result.preview_id, confirmation_token: result.confirmation_token, client_id: assistantClientId(), confirmed: true });
    } catch (e) { setError(e instanceof Error ? e.message : t("oswe.preview")); }
    finally { setWorking(false); }
  }
  // send: after the reviewed draft is saved, it goes straight to the one-stop queue (one confirmation, same idempotent key
  // as the "Gửi hồ sơ" button of the drafts list). Without send it stays a draft in the student's account.
  async function save(send = false) {
    if (!pending || !reviewed || busy) return;
    // The very words whose sending was never answered: under the same number they can only become the same case.
    if (send && selected && unsure[selected.id]?.version === selected.version && same(form, selected.form)) {
      setWorking(true); setError(""); setPreview(null); setPending(null);
      const done = await submitDraft(selected, true); setWorking(false);
      if (done && mounted.current) formSent();
      return;
    }
    setWorking(true); setUncertain(true); setError("");
    try {
      const result = await api().post<{ effect: string; document: Draft; receipt_id: string }>(`${endpoint}/save`, pending);
      if (result.effect !== "draft_saved" || result.document.id !== preview?.payload.id || result.document.sent_to_university !== false) throw new Error(t("oswe.unsure"));
      setSelected(result.document); setForm(result.document.form);
      setEntries(current => ({ ...current, [result.document.id]: { selected: result.document, form: result.document.form },
        ...(!selected ? { ["new:" + result.document.form.kind]: { selected: null, form: blank(result.document.form.kind) } } : {}) }));
      setRows(current => [result.document, ...current.filter(r => r.id !== result.document.id)]);
      setPreview(null); setPending(null); setUncertain(false); setShowHistory(true);
      setNotice(send ? "" : t("oswe.saved", { id: result.receipt_id }));
      if (mounted.current) window.history.replaceState(window.history.state, "", `${window.location.pathname}?request=${result.document.id}`);
      if (send && await submitDraft(result.document, true) && mounted.current) formSent();
    } catch (e) {
      setUncertain(!(e instanceof ApiClientError && e.problem.status >= 400 && e.problem.status < 500));
      setError(e instanceof Error ? e.message : t("oswe.unsure"));
    } finally { setWorking(false); }
  }

  const sentCode = (row: Draft) => sent[`${row.id}-v${row.version}`] ?? (cases ? caseOf(row, cases)?.code : undefined);
  const isSent = (row: Draft) => Boolean(sentCode(row));
  const already = selected ? sentCode(selected) : undefined;
  const visibleRows = selected && !rows.some(row => row.id === selected.id) ? [selected, ...rows] : rows;
  const waiting = visibleRows.filter(row => !isSent(row));
  const excerpt = (row: Draft) => (row.form.reason.trim() || row.form.purpose).replace(/\s+/g, " ").trim().slice(0, 80);
  const draftRow = (row: Draft) => (
    <li key={row.id} className="campus-entry" data-muted={isSent(row) || undefined}>
      <button type="button" className="campus-entry-what draft-open" disabled={busy || uncertain} onClick={() => activate(row.form.kind, row)}>
        <strong>{t(titleKeys[row.form.kind])}</strong>
        {excerpt(row) && <span>{excerpt(row)}</span>}
        <small>{t("oswx.10", { when: whenIn(row.updated_at, t) })}</small>
      </button>
      {OPS_ENABLED && (isSent(row)
        ? <span className="campus-pill" data-tone="success" role="status" data-testid={`draft-sent-${row.id}`}>{t("oswx.11", { code: sentCode(row)! })}</span>
        : <div className="campus-entry-actions"><button type="button" className="fluent-btn-secondary" data-testid={`draft-submit-${row.id}`} disabled={busy || uncertain || !!submittingId}
            onClick={() => { setSubmitResult(null); void submitDraft(row); }}>{submittingId === row.id ? t("osw.28") : t("osw.14")}</button></div>)}
      <IconButton label={`${t("oswx.23")}: ${excerpt(row) || t(titleKeys[row.form.kind])}`} icon={<Trash2 size={18} aria-hidden="true" />} variant="danger" data-testid={`draft-discard-${row.id}`}
        disabled={busy || uncertain || !!submittingId} onClick={() => void discard(row)} />
    </li>
  );
  const draftLists = <>
    {waiting.length > 0 ? <ul className="campus-entries">{waiting.slice(0, 3).map(draftRow)}</ul> : <p className="case-none">{t("osw.11")}</p>}
    {waiting.length > 3 && <details className="campus-more"><summary>{t("oswx.19", { n: waiting.length - 3 })}</summary><ul className="campus-entries">{waiting.slice(3).map(draftRow)}</ul></details>}
    {visibleRows.length > waiting.length && <details className="campus-more"><summary>{t("oswx.20", { n: visibleRows.length - waiting.length })}</summary><ul className="campus-entries">{visibleRows.filter(isSent).map(draftRow)}</ul></details>}
  </>;
  const field = (id: string, label: MessageKey, key: "purpose" | "recipient" | "course", max: number, hint?: MessageKey, required = false) => (
    <div className="campus-field">
      <label htmlFor={id}>{t(label)}</label>
      <input id={id} data-keeps-text required={required} maxLength={max} value={form[key]} aria-describedby={hint && `${id}-hint`} onChange={e => edit({ [key]: e.target.value })} />
      {hint && <small id={`${id}-hint`}>{t(hint)}</small>}
    </div>
  );
  const messages = <>
    {error && <p role="alert" className="campus-alert" data-tone="danger"><span>{error} {editing && t("oswx.3")}</span></p>}
    {busy && <p role="status" className="sr-only">{t("osw.2")}</p>}
    {editing && already && !submitResult?.ok && <p role="status" className="campus-alert" data-tone="info"><Info size={18} aria-hidden="true" /><span>{t("oswe.already", { code: already })}</span></p>}
    {notice && !(editing && already) && <p role="status" className="campus-alert" data-tone="success"><CheckCircle2 size={18} aria-hidden="true" /><span>{notice}</span></p>}
    {submitResult && <div role={submitResult.ok ? "status" : "alert"} data-testid="draft-submit-result" className={submitResult.ok ? "sent-card" : "campus-alert"} data-tone={submitResult.ok ? "success" : "danger"}>
      {submitResult.ok && <DoneMark />}
      <div>
        <strong>{submitResult.message}</strong>
        {submitResult.ok && submitResult.dueAt && <p data-testid="draft-submit-due">{t("oswx.7")}: <strong>{whenIn(submitResult.dueAt, t)}</strong>.{submitResult.provisional ? ` ${t("stx.45")}` : ""}</p>}
        {submitResult.ok && <p>{t("oswx.28")}</p>}
        {submitResult.ok && submitResult.ticketId && !history && <Link className="fluent-btn-primary" href={`/tickets?id=${encodeURIComponent(submitResult.ticketId)}`}>{t("oswx.8")}<ArrowRight size={17} aria-hidden="true" /></Link>}
        {!submitResult.ok && editing && selected && !isSent(selected) && <button type="button" className="fluent-btn-secondary" data-testid={`draft-submit-${selected.id}`} disabled={busy || !!submittingId}
          onClick={() => void submitDraft(selected).then(done => { if (done && mounted.current) formSent(); })}>{submittingId ? t("osw.28") : t("oswx.22")}</button>}
      </div>
    </div>}
  </>;

  // Preparing a case is one job: the form has the page to itself, and the lists come back when it is closed or sent.
  if (student && editing) return (
    <div className="campus-page services-page" aria-busy={busy}>
      <section ref={formPanel} tabIndex={-1} aria-label={t("osw.30")} className="draft">
        <button type="button" className="case-back" data-always disabled={busy || uncertain} onClick={goBack}><ArrowLeft size={18} aria-hidden="true" />{history ? t("osw.26") : t("osw.27")}</button>
        <header>
          <h1><PageMark />{t(titleKeys[form.kind])}</h1>
          <ol className="campus-steps">
            <li aria-current={preview ? undefined : "step"} data-done={preview ? true : undefined}><span>1</span>{t("oswx.12")}</li>
            <li aria-current={preview ? "step" : undefined}><span>2</span>{t("oswx.13")}</li>
          </ol>
        </header>
        {messages}
        <div className="draft-body">
        <div className="campus-panel">
          {!preview && !selected && <OpenRequestNotice kind={form.kind} />}
          {/* Kept in the page while the preview is open, so what was typed is there again when going back. */}
          <form hidden={!!preview} className="campus-form" onSubmit={e => { e.preventDefault(); if (form.reason.trim()) void prepare(); }}>
            <fieldset disabled={busy || uncertain} className="campus-form">
              {form.kind === "STUDENT_CERTIFICATE" && <>{field("osw-purpose", "osw.17", "purpose", 2000, "oswx.14")}{field("osw-recipient", "osw.18", "recipient", 500, "oswx.15")}</>}
              {form.kind === "GRADE_APPEAL" && field("osw-course", "osw.19", "course", 500, "oswx.16", true)}
              <div className="campus-field">
                <label htmlFor="osw-reason">{t("osw.20")}</label>
                <textarea id="osw-reason" data-keeps-text rows={6} maxLength={reasonMax(form)} required aria-describedby="osw-reason-hint" value={form.reason} onChange={e => edit({ reason: e.target.value })} />
                <small id="osw-reason-hint">{t(form.kind === "GRADE_APPEAL" ? "osw.15" : form.kind === "STUDENT_CERTIFICATE" ? "osw.16" : "osw.36")}</small>
              </div>
              <div className="draft-foot">
                <Link href="/chat">{t("osw.25")}</Link>
                <button type="submit" className="fluent-btn-primary" disabled={!form.reason.trim()}>{t("osw.21")}</button>
              </div>
            </fieldset>
          </form>
          {preview && <section aria-label={t("osw.21")} className="campus-form">
            <h2>{t("osw.22")}</h2>
            <dl className="campus-facts">
              {actor?.display_name && <div><dt>{t("osw.37")}</dt><dd>{actor.display_name}</dd></div>}
              {preview.payload.form.purpose && <div><dt>{t("osw.17")}</dt><dd>{preview.payload.form.purpose}</dd></div>}
              {preview.payload.form.recipient && <div><dt>{t("osw.18")}</dt><dd>{preview.payload.form.recipient}</dd></div>}
              {preview.payload.form.course && <div><dt>{t("osw.19")}</dt><dd>{preview.payload.form.course}</dd></div>}
              {preview.payload.form.reason && <div><dt>{t("osw.20")}</dt><dd className="whitespace-pre-wrap">{preview.payload.form.reason}</dd></div>}
            </dl>
            <p className="draft-note">{t(OPS_ENABLED ? "osw.40" : "osw.23")}</p>
            <label className="campus-check"><input type="checkbox" checked={reviewed} disabled={busy || uncertain} onChange={e => setReviewed(e.target.checked)} /><span>{t("osw.24")}</span></label>
            {!reviewed && !busy && <p className="draft-note" data-testid="preview-needs-review">{t("oswx.17", { label: t("osw.24") })}</p>}
            <div className="draft-foot">{uncertain
              ? <button type="button" className="fluent-btn-primary" disabled={busy || !reviewed} onClick={() => void save(sendIntent.current)}>{t("osw.31")}</button>
              : <>
                <button type="button" className="campus-text-button" disabled={busy} onClick={() => { setPreview(null); setPending(null); setReviewed(false); }}>{t("oswx.18")}</button>
                <button type="button" className={OPS_ENABLED ? "fluent-btn-secondary" : "fluent-btn-primary"} data-testid="preview-save" disabled={busy || !reviewed} onClick={() => { sendIntent.current = false; void save(false); }}>{OPS_ENABLED ? t("osw.39") : t("osw.32")}</button>
                {OPS_ENABLED && <button type="button" className="fluent-btn-primary" data-testid="preview-send" disabled={busy || !reviewed} onClick={() => { sendIntent.current = true; void save(true); }}>{submittingId ? t("osw.28") : t("osw.38")}</button>}
              </>}</div>
          </section>}
        </div>
        <aside className="draft-aside" aria-label={t("draft.aside")}>
          <h2>{t("svc.needs").replace(/:$/, "")}</h2>
          <p>{sentence(t(NEEDS[form.kind]))}</p>
          <h2>{t("draft.after")}</h2>
          <ol>{(["draft.after1", "draft.after2", "draft.after3"] as const).map(key => <li key={key}>{t(key)}</li>)}</ol>
        </aside>
        </div>
      </section>
    </div>
  );

  return (
    <div className="campus-page services-page" aria-busy={busy}>
      <PageHead history={history} action={history && student ? <Link href="/services" className="fluent-btn-primary"><Plus size={18} aria-hidden="true" />{t("osw.9")}</Link> : null} />
      {unread ? (
        <section role="alert" className="campus-panel campus-empty-state">
          <AlertCircle aria-hidden="true" />
          <p>{error}</p>
          <button type="button" className="fluent-btn-secondary" onClick={() => { setError(""); setUnread(false); setInitializing(true); setAttempt(value => value + 1); }}>{t("asx.retry")}</button>
        </section>
      ) : messages}
      {history && initializing && !actor && <div className="case-board" aria-hidden="true">
        <div className="campus-panel case-list">{[0, 1, 2, 3].map(row => <span key={row} className="campus-skeleton case-skeleton" />)}</div>
        <div className="campus-panel case-placeholder"><span className="campus-skeleton case-skeleton" /><span className="campus-skeleton case-skeleton" data-tall /></div>
      </div>}
      {!actor && !busy && !unread && <Link href="/login" className="fluent-btn-primary w-fit">{t("osw.3")}</Link>}
      {actor && !student && <NonStudentNotice roles={actor.roles} />}
      {!history && <ServiceCatalog authenticated={!!student} signedIn={!!actor} loading={initializing || unread} onChoose={choose} onCertificate={() => choose("STUDENT_CERTIFICATE")} />}
      {/* Beside sent cases the drafts wait folded: a case that needs an answer comes first. */}
      {student && visibleRows.length > 0 && (history || showHistory || waiting.length > 0) && (history && cases?.length
        ? <details key="folded" className="campus-panel drafts" open={Boolean(notice) || undefined}><summary><h2 id="drafts-title">{t("osw.10")} {waiting.length > 0 && <small>{waiting.length}</small>}</h2></summary>{draftLists}</details>
        : <section className="campus-panel drafts" aria-labelledby="drafts-title"><h2 id="drafts-title">{t("osw.10")} {waiting.length > 0 && <small>{waiting.length}</small>}</h2>{draftLists}</section>)}
      {student && history && OPS_ENABLED && <SubmittedTickets loaded={cases} initialId={submitResult?.ticketId ?? linkedTicketId} refreshToken={ticketsRefresh} />}
    </div>
  );
}
