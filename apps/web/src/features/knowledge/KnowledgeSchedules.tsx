"use client";

import React, { useCallback, useRef, useState } from "react";
import { CalendarClock } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import { knowledgeErrorLabel } from "@/lib/knowledge-errors";
import { usePolling } from "@/lib/use-polling";
import { whenIn } from "@/lib/vn-date";
import { ApiClient } from "../../lib/api/client";
import { releaseName, type Release } from "./platform-model";

type Kind = "URL_REFRESH" | "RELEASE_DUE";
type Schedule = { id: string; kind: Kind; target_id: string; state: string; can_resume?: boolean;
  not_before: string; expires_at: string; interval_seconds: number;
  last_outcome: { state: string; code?: string; release_id?: string } | null };
type ScheduleState = { items: Schedule[]; session_expires_at: string; background_running: boolean };
type Intake = { id: string; filename: string; can_refresh_url?: boolean; original_sha256: string };
const base = "/v1/knowledge/platform/schedules";
const KINDS: { key: Kind; label: string }[] = [{ key: "URL_REFRESH", label: "Xem trang gốc có đổi không" }, { key: "RELEASE_DUE", label: "Nhắc khi bản phát hành tới ngày hiệu lực" }];
const STATES: Record<string, { text: string; tone: string }> = {
  ACTIVE: { text: "Đang theo dõi", tone: "success" }, SESSION_REQUIRED: { text: "Đang dừng", tone: "warning" },
  EXPIRED: { text: "Đã hết hạn", tone: "neutral" }, CANCELLED: { text: "Đã dừng", tone: "neutral" },
};
const OUTCOMES: Record<string, string> = { QUEUED: "Lần gần nhất đã tạo một hồ sơ để đối chiếu", WAITING_FOR_JOB: "Đang chờ việc trước xong",
  AWAITING_CONFIRMATION: "Đã tới ngày hiệu lực, cần bạn xem trước và xác nhận", BLOCKED: "Chưa làm được, cần đối chiếu lại căn cứ" };
const ENDED = ["CANCELLED", "EXPIRED"];

function localTime(date: Date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

/** Jobs that run in the background for as long as the sign-in lasts; nothing here publishes by itself. */
export function KnowledgeSchedules({ releases, generation, onPreview }: {
  releases: Release[]; generation: number; onPreview: (releaseId: string) => Promise<void>;
}) {
  const t = useT();
  const [state, setState] = useState<ScheduleState | null>(null);
  const [intakes, setIntakes] = useState<Intake[]>([]);
  const [kind, setKind] = useState<Kind>("URL_REFRESH");
  const [target, setTarget] = useState("");
  const [first, setFirst] = useState(() => localTime(new Date(Date.now() + 60_000)));
  const [until, setUntil] = useState(() => localTime(new Date(Date.now() + 20 * 60_000)));
  const [interval, setIntervalMinutes] = useState(15);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const ask = useConfirm();
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const requestKey = useRef<string | null>(null);
  const refresh = useCallback(async () => {
    const [next, sources] = await Promise.all([new ApiClient().get<ScheduleState>(base),
      new ApiClient().get<{ items: Intake[] }>("/v1/knowledge/platform/intakes")]);
    setState(next); setIntakes((sources.items || []).filter(item => item.can_refresh_url));
  }, []);
  usePolling(async () => { try { await refresh(); setLoadError(""); } catch (e) { setLoadError((e as Error).message); } }, 15_000, [refresh]);
  async function run(action: () => Promise<void>, done = "") {
    setBusy(true); setError(""); setNotice("");
    try { await action(); await refresh(); setNotice(done); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const create = () => void run(async () => {
    const original = intakes.find(item => item.id === target);
    requestKey.current ||= crypto.randomUUID();
    await new ApiClient().post(base, { kind, target_id: target, not_before: new Date(first).toISOString(),
      expires_at: new Date(until).toISOString(), interval_seconds: interval * 60, confirmed,
      ...(kind === "URL_REFRESH" ? { expected_original_sha256: original?.original_sha256 } : { expected_generation: generation }) },
    { "Idempotency-Key": requestKey.current });
    requestKey.current = null; setConfirmed(false);
  }, "Đã đặt lịch.");
  // Any change of what the schedule does takes the tick away: the person confirms what will really run.
  const edit = <T,>(set: (value: T) => void) => (value: T) => { set(value); setConfirmed(false); };

  const nameOf = (item: Schedule) => {
    if (item.kind === "URL_REFRESH") return intakes.find(intake => intake.id === item.target_id)?.filename ?? `Hồ sơ …${item.target_id.slice(-6)}`;
    const release = releases.find(r => r.id === item.target_id);
    return release ? releaseName(release) : `Bản phát hành …${item.target_id.slice(-6)}`;
  };
  const stop = async (item: Schedule) => {
    if (await ask({ title: "Dừng lịch này?", description: "Lịch sẽ không chạy nữa. Muốn chạy lại, bạn đặt lịch mới.", details: [{ label: "Theo dõi", value: nameOf(item) }], confirmLabel: "Dừng lịch", destructive: true }))
      void run(async () => { await new ApiClient().post(`${base}/${item.id}/cancel`); }, "Đã dừng lịch.");
  };
  const row = (item: Schedule) => {
    const status = STATES[item.state] ?? { text: item.state, tone: "neutral" };
    const outcome = item.last_outcome;
    return (
      <li key={item.id} className="campus-entry" data-muted={ENDED.includes(item.state) || undefined}>
        <div className="campus-entry-what"><strong>{nameOf(item)}</strong>
          <span>{KINDS.find(k => k.key === item.kind)?.label}, từ {whenIn(item.not_before, t)} đến {whenIn(item.expires_at, t)}</span>
          {outcome && <small role="status">{OUTCOMES[outcome.state] ?? STATES[outcome.state]?.text ?? outcome.state}{outcome.code ? `. ${knowledgeErrorLabel(outcome.code)}` : ""}.</small>}
          {item.state === "SESSION_REQUIRED" && <small>{item.can_resume ? "Lịch dừng vì phiên đăng nhập đã đổi." : "Lịch gắn với lần đăng nhập trước nên không chạy tiếp được. Hãy đặt lịch mới."}</small>}</div>
        <span className="campus-pill" data-tone={status.tone}>{status.text}</span>
        <div className="campus-entry-actions">
          {outcome?.state === "AWAITING_CONFIRMATION" && item.state === "ACTIVE" && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void run(() => onPreview(item.target_id))}>Xem trước khi phát hành</button>}
          {item.state === "SESSION_REQUIRED" && item.can_resume && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void run(async () => { await new ApiClient().post(base + "/resume"); }, "Lịch chạy tiếp.")}>Chạy tiếp</button>}
          {!ENDED.includes(item.state) && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void stop(item)}>Dừng<span className="sr-only"> lịch {nameOf(item)}</span></button>}
        </div>
      </li>
    );
  };

  const current = (state?.items ?? []).filter(item => !ENDED.includes(item.state)), ended = (state?.items ?? []).filter(item => ENDED.includes(item.state));
  return (
    <div className="kb-intake">
      <section className="campus-panel" aria-label="Đặt lịch tự động">
        <h2>Đặt lịch tự động</h2>
        <p className="campus-note">Lịch chạy nền trong khi phiên đăng nhập của bạn còn hiệu lực, kể cả khi đóng trang{state ? ` (phiên này đến ${whenIn(state.session_expires_at, t)})` : ""}. Lịch không tự phát hành: tới ngày hiệu lực, bạn vẫn xem trước và xác nhận.</p>
        {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
        {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
        {!state ? <AsyncState status={loadError ? "error" : "loading"} errorMessage={loadError} loadingMessage="Đang tải lịch…" onRetry={() => void run(async () => {})} />
          : !state.background_running ? <p className="campus-alert" data-tone="warning">Bộ chạy nền chưa hoạt động nên hiện chưa đặt được lịch mới.</p> : (
            <CheckedForm label="Đặt lịch tự động" submit="Đặt lịch" busy={busy} onEdit={() => { requestKey.current = null; }} onSubmit={create}>
              <Field label="Việc cần làm"><select value={kind} onChange={e => { edit(setKind)(e.target.value as Kind); setTarget(""); }}>{KINDS.map(k => <option key={k.key} value={k.key}>{k.label}</option>)}</select></Field>
              <Field label={kind === "URL_REFRESH" ? "Tài liệu lấy từ trang web" : "Bản phát hành"} hint={kind === "URL_REFRESH" && !intakes.length ? "Chưa có tài liệu nào được lấy từ trang web." : undefined}>
                <select required value={target} onChange={e => edit(setTarget)(e.target.value)}><option value="">Chọn một mục</option>
                  {kind === "URL_REFRESH" ? intakes.map(item => <option key={item.id} value={item.id}>{item.filename}</option>)
                    : releases.map(item => <option key={item.id} value={item.id}>{releaseName(item)}</option>)}</select></Field>
              <Field label="Bắt đầu"><DateInput type="datetime-local" required value={first} onChange={e => edit(setFirst)(e.target.value)} /></Field>
              <Field label="Kết thúc" hint="Không muộn hơn lúc phiên đăng nhập hết hạn."><DateInput type="datetime-local" required value={until} max={localTime(new Date(state.session_expires_at))} data-need="Kết thúc (trước khi phiên hết hạn)" onChange={e => edit(setUntil)(e.target.value)} /></Field>
              {kind === "URL_REFRESH" && <Field label="Xem lại sau mỗi"><select value={interval} onChange={e => edit(setIntervalMinutes)(Number(e.target.value))}>
                <option value={15}>15 phút</option><option value={30}>30 phút</option><option value={60}>60 phút</option></select></Field>}
              <label className="campus-check" data-wide><input type="checkbox" checked={confirmed} required data-need="ô xác nhận" onChange={e => setConfirmed(e.target.checked)} /><span>Tôi đã kiểm tra mục theo dõi và thời gian ở trên.</span></label>
            </CheckedForm>
          )}
      </section>
      {state && <section className="campus-panel" aria-label="Lịch đang chạy">
        <h2>Lịch đang chạy</h2>
        {current.length === 0 ? <div className="campus-empty-state"><CalendarClock aria-hidden="true" /><h2>Chưa có lịch nào đang chạy</h2></div> : <ul className="campus-entries">{current.map(row)}</ul>}
        {ended.length > 0 && <details className="campus-more"><summary>Lịch đã kết thúc ({ended.length})</summary><ul className="campus-entries">{ended.map(row)}</ul></details>}
      </section>}
    </div>
  );
}
