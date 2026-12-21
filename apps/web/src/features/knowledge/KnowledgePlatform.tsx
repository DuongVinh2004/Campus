"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { usePolling } from "@/lib/use-polling";
import { jobStageLabel, jobStateLabel, knowledgeErrorLabel, knowledgeStateLabel } from "@/lib/knowledge-errors";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, MessageSquare } from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { ApiClient } from "../../lib/api/client";
import { KnowledgeIntake } from "./KnowledgeIntake";
import { RenditionCorrection } from "./RenditionCorrection";
import { EditionWorkspace } from "./EditionWorkspace";
import { KnowledgeSchedules } from "./KnowledgeSchedules";
import { PreservedActivity } from "../learning/learning-session";

const base = "/v1/knowledge/platform";
const client = () => new ApiClient();
type Version = { version_id: string; source_id: string; filename: string; created_by: string; revision: number;
  review_state: string; publication_state: string; original_sha256: string; rendition_sha256: string | null;
  revoked_at: string | null; index_version: string | null; effective_from: string | null; effective_until?: string | null;
  applicability_basis?: string | null; is_in_desired_release?: boolean; is_historical?: boolean; review_note?: string | null };
type Job = { id: string; version_id: string; state: string; stage: string; progress: number; attempts: number;
  error_code: string | null; cancel_requested: boolean };
type Pointer = { release_id: string | null; generation: number; policy_generation: number };
type State = { mode: string; environment?: string; correction_history_available?: boolean; edition_decisions_available?: boolean; session_schedules_available?: boolean; sources: Array<{ id: string; title: string; canonical_uri: string;
  disposition?: { category: string; note: string; related_source_id: string | null } }>;
  versions: Version[]; jobs: Job[]; desired: Pointer; is_serving: boolean;
  serving: Array<{ instance_id: string; release_id: string; generation: number; valid_until: string }>;
  runtime: Array<{ instance_id: string; error_code: string | null; live: boolean }>;
  releases: Array<{ id: string; document_count: number; membership_sha256: string }> };
type Preview = { preview_id: string; confirmation_token: string; expires_at: string;
  payload: { operation: string; target_id: string; generation: number; members: unknown[] } };
type Rendition = { pages: Array<{ page: number | null; text: string }>; issues: Array<{ page: number | null; code: string }> };
type Hit = { chunk_id: string; title: string; content_text: string; page_start: number | null; section_path: string; release_id: string };
type KnowledgeActor = { user_id: string; roles: string[] };
const sameKnowledgeActor = (a: KnowledgeActor, b: KnowledgeActor) => a.user_id === b.user_id
  && JSON.stringify([...new Set(a.roles)].sort()) === JSON.stringify([...new Set(b.roles)].sort());
type VersionDraft = { note: string; applicableFrom: string; applicableUntil: string; basis: string };
const emptyVersionDraft: VersionDraft = { note: "", applicableFrom: "", applicableUntil: "", basis: "" };

async function checkedFetch(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof problem.detail === "string" ? problem.detail : response.status === 404
      ? "Runtime quản trị tri thức chưa được bật trên địa chỉ hiện tại."
      : response.status === 401 ? "Cần đăng nhập bằng phiên hợp lệ." : `Không thể thực hiện (${response.status}).`);
  }
  return response;
}

export function KnowledgePlatform() {
  const [state, setState] = useState<State | null>(null);
  const [actor, setActor] = useState<KnowledgeActor | null>(null);
  const actorScope = useRef<KnowledgeActor | null>(null);
  const loadAttempt = useRef(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState("");
  const [rendition, setRendition] = useState<Rendition | null>(null);
  // A version still waiting for (or failed in) processing has no rendition yet: say so, it is not an error.
  const [renditionMissing, setRenditionMissing] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [releaseId, setReleaseId] = useState("");
  const [versionDrafts, setVersionDrafts] = useState<Record<string, VersionDraft>>({});
  const [openedCorrections, setOpenedCorrections] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [libraryFilter, setLibraryFilter] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const { note, applicableFrom, applicableUntil, basis } = versionDrafts[selected] ?? emptyVersionDraft;
  const updateDraft = (patch: Partial<VersionDraft>) => setVersionDrafts(old => ({ ...old,
    [selected]: { ...(old[selected] ?? emptyVersionDraft), ...patch } }));
  const setNote = (note: string) => updateDraft({ note });
  const setApplicableFrom = (applicableFrom: string) => updateDraft({ applicableFrom });
  const setApplicableUntil = (applicableUntil: string) => updateDraft({ applicableUntil });
  const setBasis = (basis: string) => updateDraft({ basis });
  const selectionRequest = useRef<AbortController | null>(null);
  const selectedRef = useRef(selected);
  useEffect(() => {
    selectedRef.current = selected;
    if (selected) setOpenedCorrections(old => old.includes(selected) ? old : [...old, selected]);
  }, [selected]);
  useEffect(() => () => selectionRequest.current?.abort(), []);
  const uploadKey = useRef<string | null>(null);
  const version = state?.versions.find(v => v.version_id === selected);
  const source = state?.sources.find(s => s.id === version?.source_id);
  const job = state?.jobs.find(j => j.version_id === selected);
  const mayReview = actor && version && actor.user_id !== version.created_by;

  const load = useCallback(async () => {
    const attempt = ++loadAttempt.current;
    const currentActor = await client().get<KnowledgeActor>("/v1/users/me");
    if (actorScope.current && !sameKnowledgeActor(actorScope.current, currentActor)) return;
    const nextState = await client().get<State>(base + "/state");
    const confirmedActor = await client().get<KnowledgeActor>("/v1/users/me");
    if (attempt !== loadAttempt.current || !sameKnowledgeActor(currentActor, confirmedActor)
      || actorScope.current && !sameKnowledgeActor(actorScope.current, confirmedActor)) return;
    // AppShell owns the session notice. Background polling must retain the
    // original tab's actor and forms while that shell conceals another account.
    actorScope.current ??= currentActor;
    setState(nextState); setActor(currentActor);
  }, []);
  usePolling(async () => { try { await load(); } catch (e) { setError((e as Error).message); } }, 5000, [load]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); await load(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function choose(identifier: string) {
    selectionRequest.current?.abort();
    const controller = new AbortController(); selectionRequest.current = controller;
    const current = () => !controller.signal.aborted && selectionRequest.current === controller;
    selectedRef.current = identifier;
    setSelected(identifier); setPreview(null); setRendition(null); setRenditionMissing(false); setBusy(true); setError(""); setNotice("");
    try {
      const response = await fetch(`${base}/versions/${identifier}/rendition`, { signal: controller.signal, credentials: "include", cache: "no-store" });
      const body = await response.json().catch(() => ({}));
      if (response.status === 404 && body?.code === "ARTIFACT_NOT_FOUND") { await load(); if (current()) setRenditionMissing(true); return; }
      if (!response.ok) throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body?.detail === "string" ? body.detail : `Không thể thực hiện (${response.status}).`);
      const data: Rendition = body;
      if (!current()) return;
      await load();
      if (current()) setRendition(data);
    } catch (error) {
      if (current()) setError((error as Error).message);
    } finally {
      if (current()) setBusy(false);
    }
  }
  async function requestPreview(operation: "activate" | "revoke" | "rollback", target_id: string) {
    if (!state) return;
    setPreview(await client().post<Preview>(base + "/previews", { operation, target_id, expected_generation: state.desired.generation }));
  }

  return <AppShell userRole="admin" activeNav="knowledge" checkSessionOnResume><div className="campus-knowledge space-y-5">
    <header className="campus-page-heading"><div data-eyebrow="Quản trị tri thức"><h1 className="text-2xl font-semibold">Kho tri thức RAG</h1>
      <p className="mt-2 text-sm">Tài liệu gốc → xử lý nền → duyệt độc lập → xuất bản → hệ thống xác nhận đang dùng.</p></div></header>
    {error && <div role="alert" className="campus-alert items-center justify-between" data-tone="danger">
      <span>{error}</span>
      <div className="flex flex-wrap items-center gap-2">
        <button className="fluent-btn-secondary" disabled={busy} onClick={() => void run(async () => {})}>Tải lại</button>
        {/phiên|đăng nhập/i.test(error) && <a className="fluent-btn-primary" href="/login">Đăng nhập tài khoản quản trị</a>}
      </div>
    </div>}
    {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
    {process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM !== "true" && <details className="campus-panel"><summary>Phiên phát triển local</summary>
      <p className="my-3 text-sm">Tài khoản thử có vai trò thật trong phiên local. KA01 tạo tài liệu; KA02 duyệt và xác nhận. Nội dung upload được lưu thật.</p>
      <div className="flex flex-wrap gap-3">{["KA01", "KA02", "SV01"].map(account => <button key={account} className="fluent-btn-secondary" disabled={busy} onClick={() => void run(async () => {
        await client().post(base + "/local-session", { account });
        setPreview(null); setState(null); setSelected(""); setRendition(null);
        setNotice(`Đã mở phiên ${account}.`);
      })}>Đăng nhập {account}</button>)}</div>
      {actor && <p className="mt-3 break-all text-xs">{actor.user_id} · {actor.roles.join(", ")}</p>}
    </details>}
    {state && <>
      {state.environment === "rehearsal" && <p className="campus-panel text-sm" role="status">Bản chạy thử tiếp nhận tài liệu · Hồ sơ mới được lưu trong kho thử riêng.</p>}
      <section className="campus-panel space-y-4"><h2 className="font-semibold">Xuất bản và phục vụ</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 min-w-0">
            <span className="block text-xs font-medium text-[var(--text-secondary)]">Bản phát hành mong muốn</span>
            <span className="mt-1 block font-mono text-xs break-all">{state.desired.release_id || "Chưa xuất bản"}</span>
          </div>
          <div className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 min-w-0">
            <span className="block text-xs font-medium text-[var(--text-secondary)]">Thế hệ chỉ mục</span>
            <span className="mt-1 block font-mono text-xs break-all">{state.desired.generation}</span>
          </div>
        </div>
        <div
          role="status"
          className={`flex items-start sm:items-center gap-2.5 rounded-xl border p-3 text-sm font-medium ${
            state.is_serving
              ? "border-emerald-200 bg-emerald-50/80 text-emerald-950 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200"
              : "border-amber-200 bg-amber-50/80 text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200"
          }`}
        >
          {state.is_serving ? (
            <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
          ) : (
            <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />
          )}
          <span>{state.is_serving ? "Runtime đã xác nhận phục vụ release hiện tại" : "Chưa có xác nhận phục vụ còn hiệu lực"}</span>
        </div>
        {state.serving.map(a => <p key={a.instance_id} className="text-xs break-all text-[var(--text-secondary)]">{a.instance_id} · ack đến {new Date(a.valid_until).toLocaleTimeString("vi-VN")}</p>)}
        {/* Only a live instance reports a current problem; a dead instance keeps its last row forever (E2E 2026-12-21). */}
        {state.runtime.filter(a => a.error_code && a.live).map(a => (
          <div
            key={a.instance_id}
            className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50/80 p-3 text-sm text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200 min-w-0"
          >
            <AlertTriangle className="h-4 w-4 shrink-0 text-red-600 dark:text-red-400 mt-0.5" aria-hidden="true" />
            <p className="break-words text-xs">{knowledgeErrorLabel(a.error_code)} <span className="break-all font-mono opacity-70">· {a.instance_id}</span></p>
          </div>
        ))}
        <div>
          <Link
            href="/chat"
            className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] px-4 py-2.5 text-sm font-medium text-[var(--color-primary)] hover:bg-[var(--surface-subtle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-primary)] transition-colors"
          >
            <MessageSquare className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Mở chatbot kiểm chứng nguồn</span>
          </Link>
        </div>
      </section>
      <KnowledgeIntake onResolved={identifier => { void choose(identifier); }} />
      {state.session_schedules_available && <KnowledgeSchedules releases={state.releases} generation={state.desired.generation}
        onPreview={identifier => run(() => requestPreview("activate", identifier))} />}
      <form className="campus-panel space-y-4" onChange={() => { uploadKey.current = null; }} onSubmit={event => {
        event.preventDefault(); const form = event.currentTarget; const data = new FormData(form); const file = data.get("file") as File;
        void run(async () => {
          if (!file?.size || file.size > 50 * 1024 * 1024) throw new Error("Chọn PDF/TXT, tối đa 50 MB.");
          const metadata = { title: data.get("title"), owner_unit: data.get("owner_unit"), canonical_uri: data.get("canonical_uri"),
            programs: ["PUBLIC"], audiences: ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"],
            effective_from: data.get("effective_from") ? new Date(String(data.get("effective_from"))).toISOString() : null,
            ...(data.get("source_id") ? { source_id: data.get("source_id") } : {}) };
          const payload = new FormData(); payload.append("metadata", JSON.stringify(metadata)); payload.append("file", file);
          uploadKey.current ||= crypto.randomUUID();
          const response = await checkedFetch(base + "/uploads", { method: "POST", body: payload, headers: { "Idempotency-Key": uploadKey.current } });
          const result = await response.json(); setSelected(result.version_id); form.reset(); uploadKey.current = null;
          setNotice(`Đã tiếp nhận, job ${result.job_id} đang chờ worker. Chưa xuất bản.`);
        });
      }}><h2 className="font-semibold">Upload tài liệu</h2><fieldset disabled={busy} className="grid gap-4 md:grid-cols-2">
        <label>Tên tài liệu<input name="title" className="fluent-input w-full" required minLength={3} maxLength={300} /></label>
        <label>Đơn vị ban hành<input name="owner_unit" className="fluent-input w-full" required minLength={2} maxLength={160} /></label>
        <label>URI gốc / xuất xứ<input name="canonical_uri" placeholder="https://…huce.edu.vn/…" pattern="https://.*" title="URI nguồn phải bắt đầu bằng https://" className="fluent-input w-full" required /></label>
        <label>Bắt đầu hiệu lực<input name="effective_from" type="datetime-local" className="fluent-input w-full" /></label>
        <label>Phiên bản của nguồn<select name="source_id" className="fluent-input w-full"><option value="">Nguồn mới</option>
          {state.sources.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}</select></label>
        <label className="block text-sm font-medium text-[var(--text-primary)]">File PDF/TXT UTF-8
          <input name="file" type="file" accept=".pdf,.txt" required className="mt-1.5 flex h-11 min-h-[44px] w-full min-w-0 cursor-pointer items-center rounded-[10px] border border-[var(--border-color)] bg-[var(--surface-card)] px-3 py-1.5 text-sm text-[var(--text-secondary)] file:mr-3 file:h-8 file:cursor-pointer file:rounded-lg file:border file:border-[var(--border-color)] file:bg-[var(--surface-subtle)] file:px-3 file:text-xs file:font-medium file:text-[var(--text-primary)] hover:file:bg-[var(--surface-card)]" />
        </label>
        <p className="text-sm text-[var(--text-secondary)] md:col-span-2">Phạm vi lát đầu: HUCE / FIT / PUBLIC, sinh viên và quản trị. Chỉ upload tài liệu được phép trong phạm vi này. Chưa rõ hiệu lực vẫn tiếp nhận, nhưng chưa thể xuất bản.</p>
        <button type="submit" className="fluent-btn-primary md:justify-self-start">{busy ? "Đang thực hiện…" : "Tiếp nhận và tạo job"}</button>
      </fieldset></form>
      <div className="campus-workflow-grid"><section className="campus-panel"><h2 className="font-semibold">Thư viện và jobs</h2>
        <p className="my-2 text-sm text-[var(--text-secondary)]">{state.sources.length} nguồn · {state.versions.filter(v => v.is_historical).length} phiên bản lịch sử được giữ lại.</p>
        <label className="flex items-center gap-2 my-2 text-sm text-[var(--text-primary)] cursor-pointer"><input type="checkbox" checked={showHistory} onChange={e => setShowHistory(e.target.checked)} /> Hiện cả phiên bản lịch sử</label>
        <label className="block my-3 text-sm font-medium text-[var(--text-primary)]">Lọc tên nguồn, tệp hoặc trạng thái<input className="fluent-input mt-1 w-full" value={libraryFilter} onChange={e => setLibraryFilter(e.target.value)} /></label>
        {!state.versions.length && <p className="my-4 text-sm text-[var(--text-secondary)]">Chưa có tài liệu. Tệp upload sẽ xuất hiện ở đây.</p>}
        <ul className="mt-4 space-y-3">{state.versions.filter(v => {
          if (!showHistory && v.is_historical) return false;
          const searchKey = (s: string) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
          return searchKey(`${state.sources.find(s => s.id === v.source_id)?.title} ${v.filename} ${v.review_state} ${v.publication_state} ${knowledgeStateLabel(v.review_state)} ${knowledgeStateLabel(v.publication_state)}`).includes(searchKey(libraryFilter));
        }).map(v => {
          const j = state.jobs.find(item => item.version_id === v.version_id);
          return <li key={v.version_id}><button disabled={busy} aria-pressed={selected === v.version_id} className="campus-record-option w-full rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-3 text-left transition-colors hover:bg-[var(--surface-subtle)]" onClick={() => void choose(v.version_id)}>
            <strong className="block font-semibold text-[var(--text-primary)]">{state.sources.find(s => s.id === v.source_id)?.title || v.filename}</strong><span className="block text-xs text-[var(--text-secondary)] break-all">{v.filename} · {v.version_id.slice(-8)}</span>
            <span className="block text-sm text-[var(--text-primary)]">{knowledgeStateLabel(v.review_state)} · {v.revoked_at ? knowledgeStateLabel("REVOKED") : knowledgeStateLabel(v.publication_state)}</span>
            <span className="block text-xs text-[var(--text-secondary)]">{v.is_in_desired_release ? "Trong release đích" : "Ngoài release đích"}</span>
            {v.is_historical && <span className="block text-xs text-[var(--text-muted)]">Bản lịch sử; nguồn đã có phiên bản mới hơn trong release.</span>}
            {!v.effective_from && !v.is_historical && <span className="block text-xs text-[var(--color-warning)]">Chưa xác minh ngày hiệu lực; chưa được phục vụ.</span>}
            {v.review_state === "NEEDS_REVIEW" && !v.is_historical && <span className="block text-xs text-[var(--color-warning)]">Cần đối chiếu nguyên bản, OCR/bảng và phạm vi; không phải tài liệu đã duyệt.</span>}
            {j && <span className="block text-xs text-[var(--text-secondary)]">{jobStateLabel(j.state)} · {jobStageLabel(j.stage)} · {j.progress}% {j.error_code ? `· ${knowledgeErrorLabel(j.error_code)}` : ""}</span>}
          </button></li>;
        })}</ul></section>
        <section className="campus-panel space-y-3"><h2 className="font-semibold">{source?.title || "Chọn tài liệu để đối chiếu"}</h2>
          {source?.disposition && <p className="campus-alert text-sm" data-tone="warning">{source.disposition.note}</p>}
          {version && <><p className="break-all text-xs text-[var(--text-secondary)]">Version {version.version_id} · revision {version.revision}</p>
            {version.review_note && <p className="campus-alert text-sm" data-tone="warning">Ghi nhận duyệt: {version.review_note}</p>}
            <p className="break-all text-xs text-[var(--text-secondary)]">Original SHA256: {version.original_sha256}</p>
            <p className="text-sm text-[var(--text-primary)]">Hiệu lực: {version.effective_from || "CHƯA XÁC MINH"} → {version.effective_until || "Chưa có ngày kết thúc đã ghi"}</p>
            {version.applicability_basis && <p className="text-sm text-[var(--text-secondary)]">Căn cứ hiệu lực: {version.applicability_basis}</p>}
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void run(async () => {
              const response = await checkedFetch(`${base}/versions/${version.version_id}/original`);
              const url = URL.createObjectURL(await response.blob()); const link = document.createElement("a");
              link.href = url; link.download = version.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30_000);
            })}>Tải original để đối chiếu</button>
            {renditionMissing && <p role="status" className="campus-alert text-sm" data-tone="info" data-testid="rendition-missing">Chưa có bản văn bản để đối chiếu: tài liệu này chưa xử lý xong hoặc xử lý lỗi. Xem trạng thái xử lý ở danh sách tài liệu.</p>}
            {rendition && <><p className="text-sm text-[var(--text-secondary)]">Rendition: {rendition.pages.length} trang/khối · {rendition.issues.length} lỗi cần xử lý</p>
              <div className="max-h-96 overflow-auto rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3">{rendition.pages.map((p, i) => <section key={i} className="mb-4">
                <h3 className="text-sm font-semibold">{p.page ? `Trang ${p.page}` : `Khối văn bản ${i + 1}`}</h3><pre className="whitespace-pre-wrap text-sm">{p.text}</pre></section>)}</div></>}
            {job && <div className="flex flex-wrap items-center gap-3"><progress aria-label="Tiến độ xử lý" value={job.progress} max={100} />
              {["QUEUED", "RUNNING", "RETRY_WAIT"].includes(job.state) && <button type="button" className="fluent-btn-secondary" disabled={busy || job.cancel_requested} onClick={() => void run(async () => { await client().post(`${base}/jobs/${job.id}/cancel`); })}>Hủy job</button>}
              {["FAILED", "CANCELLED"].includes(job.state) && <button type="button" className="fluent-btn-secondary" disabled={busy || job.attempts >= 3} onClick={() => void run(async () => { await client().post(`${base}/jobs/${job.id}/retry`); })}>Thử lại từ checkpoint</button>}
              {job.attempts >= 3 && <p className="text-sm text-[var(--text-secondary)]">Đã dùng hết ba lần xử lý; checkpoint được giữ để đối chiếu nguyên nhân.</p>}</div>}
          </>}
          {state.correction_history_available && actor && state.versions.filter(v => openedCorrections.includes(v.version_id)).map(correctionVersion =>
            <PreservedActivity key={correctionVersion.version_id} mode={selected === correctionVersion.version_id && correctionVersion.publication_state === "DRAFT" && !correctionVersion.revoked_at ? "visible" : "hidden"}>
              <RenditionCorrection versionId={correctionVersion.version_id} actorId={actor.user_id} authorId={correctionVersion.created_by}
                onCreated={id => { if (selectedRef.current === correctionVersion.version_id) void choose(id); }} />
            </PreservedActivity>)}
          {version && <>
            {state.edition_decisions_available && actor && <EditionWorkspace key={`edition:${version.version_id}`} versionId={version.version_id} actorId={actor.user_id} />}
            {version.index_version && !version.revoked_at && <details className="rounded-xl border border-[var(--border-color)] p-3 space-y-3"><summary className="cursor-pointer font-medium text-sm">Bổ sung hiệu lực bằng phiên bản mới</summary>
              <p className="my-3 text-sm text-[var(--text-secondary)]">Nhập ngày và căn cứ đã kiểm chứng từ nguồn. Bản mới dùng lại original/vector đúng input, cần người khác duyệt trước khi xuất bản.</p>
              <label className="block text-sm">Ngày bắt đầu đã xác minh<input type="datetime-local" className="fluent-input mt-1 w-full" value={applicableFrom} onChange={e => setApplicableFrom(e.target.value)} /></label>
              <label className="block text-sm">Ngày kết thúc nếu có<input type="datetime-local" className="fluent-input mt-1 w-full" value={applicableUntil} onChange={e => setApplicableUntil(e.target.value)} /></label>
              <label className="block text-sm">Căn cứ trong văn bản<textarea className="fluent-input mt-1 w-full" value={basis} maxLength={2000} onChange={e => setBasis(e.target.value)} /></label>
              <button type="button" className="fluent-btn-primary" disabled={busy || !applicableFrom || basis.trim().length < 10} onClick={() => void run(async () => {
                const result = await client().post<{ version_id: string }>(`${base}/versions/${version.version_id}/applicability-versions`, {
                  expected_revision: version.revision, effective_from: new Date(applicableFrom).toISOString(),
                  effective_until: applicableUntil ? new Date(applicableUntil).toISOString() : null, basis,
                }, { "Idempotency-Key": `applicability:${version.version_id}:${version.revision}:${applicableFrom}:${applicableUntil}` });
                setSelected(result.version_id); setPreview(null); setNotice("Đã tạo phiên bản metadata mới, cần duyệt độc lập; release đang phục vụ giữ nguyên.");
              })}>Tạo phiên bản để duyệt</button>
            </details>}
            <label className="block text-sm font-medium">Ghi chú đối chiếu original và rendition<textarea className="fluent-input mt-1 w-full" value={note} maxLength={2000} onChange={e => setNote(e.target.value)} /></label>
            <div className="flex flex-wrap gap-3">
              {mayReview && version.index_version && version.publication_state === "DRAFT" && ["APPROVED", "REJECTED"].map(verdict => <button type="button" className={verdict === "APPROVED" ? "fluent-btn-primary" : "fluent-btn-secondary"} key={verdict} disabled={busy || note.trim().length < 5} onClick={() => void run(async () => {
                await client().post(`${base}/versions/${version.version_id}/reviews`, { expected_revision: version.revision, verdict, note }); setPreview(null);
              })}>{verdict === "APPROVED" ? "Duyệt nội dung" : "Từ chối"}</button>)}
              {version.review_state === "APPROVED" && !version.revoked_at && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void run(async () => {
                const result = await client().post<{ release_id: string }>(`${base}/versions/${version.version_id}/releases`, {},
                  { "Idempotency-Key": `build:${version.version_id}:${version.revision}:${state.desired.generation}` });
                setReleaseId(result.release_id); setNotice("Release ứng viên đã dựng, chưa xuất bản.");
              })}>Dựng release ứng viên</button>}
              {mayReview && version.publication_state === "PUBLISHED" && !version.revoked_at && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void run(() => requestPreview("revoke", version.version_id))}>Xem trước thu hồi</button>}
            </div></>}
        </section></div>
      <section className="campus-panel space-y-4"><h2 className="font-semibold">Kiểm chứng và kích hoạt release</h2>
        <label className="block text-sm font-medium">Release<select className="fluent-input mt-1 w-full" value={releaseId} onChange={e => { setReleaseId(e.target.value); setPreview(null); setHits([]); }}>
          <option value="">Chọn release</option>{state.releases.map(r => <option key={r.id} value={r.id}>{r.id} · {r.document_count} tài liệu</option>)}</select></label>
        <label className="block text-sm font-medium">Câu hỏi kiểm chứng<input className="fluent-input mt-1 w-full" value={query} maxLength={2000} onChange={e => setQuery(e.target.value)} /></label>
        <div className="flex flex-wrap gap-3"><button type="button" className="fluent-btn-secondary" disabled={busy || !releaseId || query.trim().length < 3} onClick={() => void run(async () => {
          const result = await client().post<{ items: Hit[] }>(base + "/search-preview", { query, release_id: releaseId }); setHits(result.items);
          setNotice(`${result.items.length} đoạn ứng viên, cần đối chiếu nội dung và locator.`);
        })}>Tìm thử bằng BGE</button>
          <button type="button" className="fluent-btn-primary" disabled={busy || !releaseId} onClick={() => void run(() => requestPreview("activate", releaseId))}>Xem trước xuất bản</button>
          <button type="button" className="fluent-btn-secondary" disabled={busy || !releaseId} onClick={() => void run(() => requestPreview("rollback", releaseId))}>Xem trước quay về release</button></div>
        {hits.map(hit => <article key={hit.chunk_id} className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3"><h3 className="font-semibold">{hit.title} {hit.page_start ? `· trang ${hit.page_start}` : ""}</h3>
          <p className="text-xs text-[var(--text-secondary)] break-all">{hit.section_path} · release {hit.release_id}</p><p className="whitespace-pre-wrap text-sm mt-2">{hit.content_text}</p></article>)}
        {preview && <section className="rounded-xl border-2 border-[var(--color-primary-border)] bg-[var(--color-primary-subtle)] p-4 space-y-3"><h3 className="font-semibold">Xác nhận {preview.payload.operation}</h3>
          <p className="break-all text-sm">Đích: {preview.payload.target_id} · expected generation {preview.payload.generation}</p>
          <p className="text-sm">Membership: {preview.payload.members.length} tài liệu · hết hạn {new Date(preview.expires_at).toLocaleString("vi-VN")}</p>
          <pre className="text-xs whitespace-pre-wrap break-all max-h-48 overflow-auto rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] p-2">{JSON.stringify(preview.payload.members, null, 2)}</pre>
          <p className="text-sm text-[var(--text-secondary)]">Thao tác ghi desired pointer. Trạng thái phục vụ chỉ đổi sau khi runtime xác nhận đúng generation.</p>
          <div className="flex flex-wrap gap-3">
            <button type="button" disabled={busy} className="fluent-btn-primary" onClick={() => void run(async () => {
              await client().post(base + "/confirmations", { preview_id: preview.preview_id, confirmation_token: preview.confirmation_token, confirmed: true },
                { "Idempotency-Key": `confirm:${preview.preview_id}` }); setPreview(null); setNotice("Đã ghi thay đổi; đang chờ xác nhận runtime.");
            })}>Tôi xác nhận thao tác này</button>
            <button type="button" disabled={busy} className="fluent-btn-secondary" onClick={() => setPreview(null)}>Bỏ preview</button>
          </div>
        </section>}
      </section>
    </>}
  </div></AppShell>;
}
