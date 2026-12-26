"use client";

import { ApiClient, SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { AlertTriangle, CheckCircle2, FileSearch, MessageSquare } from "lucide-react";
import { useOpened } from "@/lib/use-opened";
import { usePolling } from "@/lib/use-polling";
import { knowledgeErrorLabel } from "@/lib/knowledge-errors";
import { clock } from "@/lib/vn-date";
import { AsyncState } from "@/components/AsyncState";
import { leaveBy } from "@/components/shared/unsaved";
import { AppShell } from "../../components/AppShell";
import { PreservedActivity } from "../learning/learning-session";
import { ChangeCard } from "./ChangeCard";
import { EditionWorkspace } from "./EditionWorkspace";
import { KnowledgeArea } from "./KnowledgeArea";
import { KnowledgeIntake } from "./KnowledgeIntake";
import { KnowledgeSchedules } from "./KnowledgeSchedules";
import { ReleaseDesk } from "./ReleaseDesk";
import { RenditionCorrection } from "./RenditionCorrection";
import { MAX_UPLOAD, UploadForm, type UploadDraft } from "./UploadForm";
import { VersionCodes, VersionDetail, type Rendition, type VersionActions, type VersionDraft } from "./VersionDetail";
import { VersionList } from "./VersionList";
import { isWorking, releaseName, type ChangePreview, type Operation, type PlatformState } from "./platform-model";

const base = "/v1/knowledge/platform";
const client = () => new ApiClient();
type KnowledgeActor = { user_id: string; roles: string[] };
const sameKnowledgeActor = (a: KnowledgeActor, b: KnowledgeActor) => a.user_id === b.user_id
  && JSON.stringify([...new Set(a.roles)].sort()) === JSON.stringify([...new Set(b.roles)].sort());
const emptyVersionDraft: VersionDraft = { note: "", applicableFrom: "", applicableUntil: "", basis: "" };
type Part = "library" | "intake" | "release" | "schedule";
const PARTS: { key: Part; label: string }[] = [
  { key: "library", label: "Tài liệu" }, { key: "intake", label: "Tiếp nhận" }, { key: "release", label: "Phát hành" }, { key: "schedule", label: "Lịch" },
];

async function checkedFetch(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof problem.detail === "string" ? problem.detail : response.status === 404
      ? "Phần quản lý nguồn tài liệu chưa được bật ở địa chỉ này."
      : `Không thể thực hiện (${response.status}).`);
  }
  return response;
}

export function KnowledgePlatform() {
  const [state, setState] = useState<PlatformState | null>(null);
  const [actor, setActor] = useState<KnowledgeActor | null>(null);
  const actorScope = useRef<KnowledgeActor | null>(null);
  const loadAttempt = useRef(0);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState("");
  const [rendition, setRendition] = useState<Rendition | null>(null);
  // A version still waiting for (or failed in) processing has no rendition yet: say so, it is not an error.
  const [renditionMissing, setRenditionMissing] = useState(false);
  const [preview, setPreview] = useState<ChangePreview | null>(null);
  const [releaseId, setReleaseId] = useState("");
  const [versionDrafts, setVersionDrafts] = useState<Record<string, VersionDraft>>({});
  const [openedCorrections, setOpenedCorrections] = useState<string[]>([]);
  const [part, setPart] = useState<Part>("library");
  const draft = versionDrafts[selected] ?? emptyVersionDraft;
  const updateDraft = (patch: Partial<VersionDraft>) => setVersionDrafts(old => ({ ...old,
    [selected]: { ...(old[selected] ?? emptyVersionDraft), ...patch } }));
  const selectionRequest = useRef<AbortController | null>(null);
  const selectedRef = useRef(selected);
  useEffect(() => {
    selectedRef.current = selected;
    if (selected) setOpenedCorrections(old => old.includes(selected) ? old : [...old, selected]);
  }, [selected]);
  useEffect(() => () => selectionRequest.current?.abort(), []);
  const version = state?.versions.find(v => v.version_id === selected);
  const source = state?.sources.find(s => s.id === version?.source_id);
  const job = state?.jobs.find(j => j.version_id === selected);

  const load = useCallback(async () => {
    const attempt = ++loadAttempt.current;
    const currentActor = await client().get<KnowledgeActor>("/v1/users/me");
    if (actorScope.current && !sameKnowledgeActor(actorScope.current, currentActor)) return;
    const nextState = await client().get<PlatformState>(base + "/state");
    const confirmedActor = await client().get<KnowledgeActor>("/v1/users/me");
    if (attempt !== loadAttempt.current || !sameKnowledgeActor(currentActor, confirmedActor)
      || actorScope.current && !sameKnowledgeActor(actorScope.current, confirmedActor)) return;
    // AppShell owns the session notice. Background polling must retain the
    // original tab's actor and forms while that shell conceals another account.
    actorScope.current ??= currentActor;
    setState(nextState); setActor(currentActor);
  }, []);
  // A failed refresh says so until the next one works; it does not wipe out what an action answered.
  const refresh = useCallback(async () => { try { await load(); setLoadError(""); } catch (e) { setLoadError((e as Error).message); } }, [load]);
  usePolling(refresh, 5000, [refresh]);

  async function run(action: () => Promise<void>): Promise<boolean> {
    setBusy(true); setError(""); setNotice("");
    try { await action(); await load(); return true; } catch (e) { setError((e as Error).message); return false; }
    finally { setBusy(false); }
  }
  /** What the system read from the document. Only the newest request may answer; `quiet` leaves the page as it is. */
  async function read(identifier: string, quiet = false) {
    selectionRequest.current?.abort();
    const controller = new AbortController(); selectionRequest.current = controller;
    const current = () => !controller.signal.aborted && selectionRequest.current === controller;
    if (!quiet) setBusy(true);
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
      if (current() && !quiet) setError((error as Error).message);
    } finally {
      if (current()) setBusy(false);
    }
  }
  const address = useOpened("version", id => { if (!id) close(); else if (id !== selectedRef.current) void choose(id); });
  const alone = () => !window.matchMedia?.("(min-width: 861px)")?.matches; // the text takes the place of the list
  function choose(identifier: string) {
    selectedRef.current = identifier; address(identifier, { over: alone() });
    setPart("library"); setSelected(identifier); setPreview(null); setRendition(null); setRenditionMissing(false); setError(""); setNotice("");
    return read(identifier);
  }
  // The address names a document after a reload, or when somebody sent it.
  const named = useRef(false);
  useEffect(() => {
    if (!state || named.current) return;
    named.current = true;
    const id = new URLSearchParams(window.location.search).get("version");
    if (id && !selectedRef.current && state.versions.some(v => v.version_id === id)) void choose(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);
  // The text of a document that was still being processed appears by itself when the work is done.
  const working = isWorking(job);
  const wasWorking = useRef(false);
  useEffect(() => {
    if (wasWorking.current && !working && selectedRef.current && !rendition) void read(selectedRef.current, true);
    wasWorking.current = working;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [working]);
  function close() {
    selectionRequest.current?.abort(); selectionRequest.current = null; selectedRef.current = ""; address(null);
    setSelected(""); setPreview(null); setRendition(null); setRenditionMissing(false); setBusy(false); setError(""); setNotice("");
  }
  async function requestPreview(operation: Operation, target_id: string) {
    if (!state) return;
    setPreview(await client().post<ChangePreview>(base + "/previews", { operation, target_id, expected_generation: state.desired.generation }));
    if (operation !== "revoke") { setReleaseId(target_id); setPart("release"); }
  }
  const confirmPreview = () => void run(async () => {
    if (!preview) return;
    await client().post(base + "/confirmations", { preview_id: preview.preview_id, confirmation_token: preview.confirmation_token, confirmed: true },
      { "Idempotency-Key": `confirm:${preview.preview_id}` });
    setPreview(null); setNotice("Đã ghi thay đổi. Trợ lý chuyển sang bộ tài liệu mới khi hệ thống xác nhận đã nạp xong.");
  });

  const upload = (draft: UploadDraft, file: File, key: string) => run(async () => {
    if (!file.size || file.size > MAX_UPLOAD) throw new Error("Chọn tệp PDF hoặc TXT có nội dung, tối đa 50 MB.");
    const metadata = { title: draft.title, owner_unit: draft.owner_unit, canonical_uri: draft.canonical_uri,
      programs: ["PUBLIC"], audiences: ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"],
      effective_from: draft.effective_from ? new Date(draft.effective_from).toISOString() : null,
      ...(draft.source_id ? { source_id: draft.source_id } : {}) };
    const payload = new FormData(); payload.append("metadata", JSON.stringify(metadata)); payload.append("file", file);
    const response = await checkedFetch(base + "/uploads", { method: "POST", body: payload, headers: { "Idempotency-Key": key } });
    const result = await response.json(); setSelected(result.version_id); address(result.version_id, { over: alone() }); setRendition(null); setRenditionMissing(false); setPart("library");
    setNotice("Đã nhận tài liệu, hệ thống đang xử lý. Tài liệu chưa được phát hành.");
  });

  const actions: VersionActions = {
    download: () => void run(async () => {
      if (!version) return;
      const response = await checkedFetch(`${base}/versions/${version.version_id}/original`);
      const url = URL.createObjectURL(await response.blob()); const link = document.createElement("a");
      link.href = url; link.download = version.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30_000);
    }),
    cancelJob: item => void run(async () => { await client().post(`${base}/jobs/${item.id}/cancel`); }),
    retryJob: item => void run(async () => { await client().post(`${base}/jobs/${item.id}/retry`); }),
    review: verdict => void run(async () => {
      if (!version) return;
      await client().post(`${base}/versions/${version.version_id}/reviews`, { expected_revision: version.revision, verdict, note: draft.note }); setPreview(null);
      setNotice(verdict === "APPROVED" ? "Đã duyệt nội dung. Bước tiếp theo là đưa vào bản phát hành mới." : "Đã từ chối tài liệu.");
    }),
    build: () => void run(async () => {
      if (!version || !state) return;
      const result = await client().post<{ release_id: string }>(`${base}/versions/${version.version_id}/releases`, {},
        { "Idempotency-Key": `build:${version.version_id}:${version.revision}:${state.desired.generation}` });
      setReleaseId(result.release_id); setPart("release"); setNotice("Đã lập bản phát hành mới. Hãy thử vài câu hỏi rồi phát hành; trợ lý vẫn đang dùng bản cũ.");
    }),
    revoke: () => { if (version) void run(() => requestPreview("revoke", version.version_id)); },
    applicability: () => void run(async () => {
      if (!version) return;
      const { applicableFrom, applicableUntil, basis } = draft;
      const result = await client().post<{ version_id: string }>(`${base}/versions/${version.version_id}/applicability-versions`, {
        expected_revision: version.revision, effective_from: new Date(applicableFrom).toISOString(),
        effective_until: applicableUntil ? new Date(applicableUntil).toISOString() : null, basis,
      }, { "Idempotency-Key": `applicability:${version.version_id}:${version.revision}:${applicableFrom}:${applicableUntil}` });
      setSelected(result.version_id); setPreview(null); setNotice("Đã tạo phiên bản mới có ngày hiệu lực, cần người khác duyệt. Trợ lý vẫn dùng bản hiện tại.");
    }),
  };

  const card = (revoking: boolean) => state && preview && (preview.payload.operation === "revoke") === revoking
    ? <ChangeCard preview={preview} state={state} busy={busy} onConfirm={confirmPreview} onClose={() => setPreview(null)} /> : undefined;
  const parts = PARTS.filter(item => item.key !== "schedule" || state?.session_schedules_available);
  const message = error || loadError;
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => { if (error || notice) answer.current?.scrollIntoView?.({ block: "nearest" }); }, [error, notice]);

  return <AppShell userRole="admin" activeNav="knowledge" checkSessionOnResume>
    <KnowledgeArea current="sources" title="Nguồn tài liệu" description="Văn bản trợ lý học vụ dùng để trả lời, từ lúc nhận tệp, đối chiếu, duyệt đến khi phát hành.">
      {process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM !== "true" && <LocalSession actor={actor} busy={busy} onOpen={account => void run(async () => {
        await client().post(base + "/local-session", { account });
        setPreview(null); setState(null); setSelected(""); setRendition(null); setNotice(`Đã mở phiên ${account}.`);
      })} />}
      <div ref={answer} className="kb-answer">
      {message && state && <div role="alert" className="campus-alert" data-tone="danger"><div><p>{message}</p>
        {/phiên|đăng nhập/i.test(message) && <a href="/login">Đăng nhập lại</a>}</div></div>}
      {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      </div>
      {!state ? <AsyncState status={message ? "error" : "loading"} errorMessage={message} loadingMessage="Đang tải kho tài liệu…" onRetry={() => { setError(""); void refresh(); }} /> : <>
        {state.environment === "rehearsal" && <p className="campus-data-note" role="status">Bản chạy thử: tài liệu mới chỉ lưu trong kho thử riêng.</p>}
        <ServingStatus state={state} />
        <div className="campus-segments kb-parts" role="group" aria-label="Phần của trang">
          {parts.map(item => <button key={item.key} type="button" aria-pressed={part === item.key} onClick={() => setPart(item.key)}>{item.label}
            {item.key === "library" && <small>{state.versions.filter(v => !v.is_historical).length}</small>}</button>)}
        </div>
        {/* Every part stays mounted: what was typed or chosen in one is still there after visiting another. */}
        <div className="kb-library" data-open={version ? "" : undefined} hidden={part !== "library"}>
          <VersionList state={state} selected={selected} busy={busy} onChoose={id => void (id === selected ? choose(id) : leaveBy(() => { void choose(id); }, "switch"))} onAdd={() => setPart("intake")} />
          <section className="campus-panel kb-detail" aria-label="Chi tiết tài liệu" hidden={!version && state.versions.length === 0}>
            {!version && <div className="campus-empty-state"><FileSearch aria-hidden="true" /><h2>Chọn một tài liệu</h2><p>Phần chữ hệ thống đọc được, hiệu lực và bước duyệt tiếp theo sẽ hiện ở đây.</p></div>}
            {version && <VersionDetail version={version} source={source} job={job} mine={actor?.user_id === version.created_by} busy={busy} draft={draft} onDraft={updateDraft}
              rendition={rendition} missing={renditionMissing} actions={actions} change={card(true)} onClose={() => void leaveBy(close, "switch")}
              more={state.edition_decisions_available && actor ? <EditionWorkspace key={`edition:${version.version_id}`} versionId={version.version_id} actorId={actor.user_id} /> : undefined} />}
            {state.correction_history_available && actor && state.versions.filter(v => openedCorrections.includes(v.version_id)).map(item =>
              <PreservedActivity key={item.version_id} mode={selected === item.version_id && item.publication_state === "DRAFT" && !item.revoked_at ? "visible" : "hidden"}>
                <RenditionCorrection versionId={item.version_id} actorId={actor.user_id} authorId={item.created_by}
                  onCreated={id => { if (selectedRef.current === item.version_id) void choose(id); }} />
              </PreservedActivity>)}
            {version && <VersionCodes version={version} />}
          </section>
        </div>
        <div hidden={part !== "intake"}>
          <KnowledgeIntake onResolved={identifier => { void choose(identifier); }} fullForm={<UploadForm sources={state.sources} busy={busy} onUpload={upload} />} />
        </div>
        <div hidden={part !== "release"}>
          <ReleaseDesk state={state} releaseId={releaseId} busy={busy} run={run} change={card(false)}
            onChoose={id => { setReleaseId(id); setPreview(null); }} onPreview={(operation, id) => void run(() => requestPreview(operation, id))} />
        </div>
        {state.session_schedules_available && <div hidden={part !== "schedule"}>
          <KnowledgeSchedules releases={state.releases} generation={state.desired.generation} onPreview={async identifier => { await run(() => requestPreview("activate", identifier)); }} />
        </div>}
      </>}
    </KnowledgeArea>
  </AppShell>;
}

/** Whether the assistant really answers from the chosen release, in one sentence; the codes and machines are one tap away. */
function ServingStatus({ state }: { state: PlatformState }) {
  const release = state.releases.find(r => r.id === state.desired.release_id);
  const failures = state.runtime.filter(a => a.error_code && a.live);
  const [title, text] = state.is_serving ? ["Trợ lý đang trả lời từ bản phát hành hiện tại", release ? releaseName(release) : ""]
    : state.desired.release_id ? ["Chưa có xác nhận trợ lý đang dùng bản phát hành này", "Hệ thống đang nạp hoặc đang gặp lỗi. Trang này tự cập nhật."]
      : ["Chưa phát hành bộ tài liệu nào", "Trợ lý chưa có tài liệu từ kho này để trả lời."];
  return (
    <section className="campus-panel kb-serving" data-tone={state.is_serving ? "success" : "warning"} aria-label="Bản phát hành trợ lý đang dùng">
      <div role="status">{state.is_serving ? <CheckCircle2 aria-hidden="true" /> : <AlertTriangle aria-hidden="true" />}<div><h2>{title}</h2>{text && <p>{text}</p>}</div></div>
      <Link href="/chat" className="fluent-btn-secondary"><MessageSquare size={18} aria-hidden="true" />Hỏi thử trợ lý</Link>
      {/* Only a live instance reports a current problem; a dead instance keeps its last row forever (E2E 2026-12-21). */}
      {failures.map(a => <p key={a.instance_id} className="campus-alert" data-tone="danger">{knowledgeErrorLabel(a.error_code)}. Máy {a.instance_id}.</p>)}
      <details className="campus-more"><summary>Chi tiết kỹ thuật</summary>
        <dl className="campus-facts">
          <div><dt>Mã bản phát hành</dt><dd>{state.desired.release_id || "Chưa có"}</dd></div>
          <div><dt>Lần thay đổi</dt><dd>{state.desired.generation}</dd></div>
          <div><dt>Máy đang dùng</dt><dd>{state.serving.length ? state.serving.map(a => <span key={a.instance_id}>{a.instance_id}, xác nhận đến {clock(a.valid_until)}</span>) : "Chưa có máy nào xác nhận"}</dd></div>
        </dl></details>
    </section>
  );
}

/** Only where the app runs on a developer's machine: signing in as one of the trial accounts. */
function LocalSession({ actor, busy, onOpen }: { actor: KnowledgeActor | null; busy: boolean; onOpen: (account: string) => void }) {
  return (
    <details className="campus-panel"><summary>Phiên phát triển trên máy này</summary>
      <p className="campus-note">Tài khoản thử có vai trò thật trong phiên này: KA01 gửi tài liệu, KA02 duyệt và xác nhận. Tệp gửi lên được lưu thật.</p>
      <div className="campus-form-foot">{["KA01", "KA02", "SV01"].map(account => <button key={account} type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onOpen(account)}>Đăng nhập {account}</button>)}</div>
      {actor && <p className="campus-note">{actor.user_id}, {actor.roles.join(", ")}</p>}
    </details>
  );
}
