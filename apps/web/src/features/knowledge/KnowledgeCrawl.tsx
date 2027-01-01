"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, Globe, RefreshCw } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { IconButton } from "@/components/shared/IconButton";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { CrawlSourceSettings, MORE_DECISIONS } from "./CrawlParts";
import { WorkerNotice, type WorkerState } from "./PipelineParts";
import { useT } from "@/lib/i18n";
import { whenIn, whenText } from "@/lib/vn-date";

const base = "/v1/knowledge/platform/crawl-sources";
const DECISIONS: Record<string, { text: string; tone: string }> = {
  CREATED: { text: "Đã tạo tài liệu", tone: "success" }, UPDATED: { text: "Đã tạo phiên bản mới", tone: "success" },
  WOULD_CREATE: { text: "Sẽ tạo mới", tone: "info" }, WOULD_UPDATE: { text: "Sẽ tạo phiên bản mới", tone: "info" },
  UNCHANGED: { text: "Không đổi", tone: "neutral" }, EXISTS: { text: "Đã có trong kho", tone: "neutral" }, SKIPPED: { text: "Bỏ qua", tone: "neutral" },
  BLOCKED_PII: { text: "Loại: dữ liệu cá nhân", tone: "warning" }, BLOCKED_ROBOTS: { text: "Loại: trang không cho phép lấy tự động", tone: "warning" },
  UNSUPPORTED: { text: "Chưa đọc được định dạng", tone: "warning" }, MISSING: { text: "Trang không còn", tone: "warning" }, ERROR: { text: "Lỗi", tone: "danger" }, ...MORE_DECISIONS,
};
const RUN_STATES: Record<string, string> = { RUNNING: "đang chạy", DONE: "đã xong", FAILED: "bị lỗi" };

type Decision = { url: string; kind: string; decision: string; reason: string; title?: string };
type Run = { id: string; dry_run: boolean; state: string; counts: Record<string, number>; error: string | null; started_at: string; finished_at: string | null; decisions?: Decision[]; decisions_cut?: number };
export type CrawlSource = { id: string; name: string; seed_urls: string[]; kind: string; include: string[]; exclude: string[]; max_depth: number; max_pages: number;
  interval_hours: number; owner_unit: string; mode: "REVIEW" | "DIRECT"; active: boolean; ingest_enabled: boolean; next_run_at: string | null;
  last_run_at: string | null; last_status: string | null; last_status_label?: string; pending_run: string | null; last_run: Run | null };

class CallError extends Error { constructor(message: string, readonly status: number) { super(message); } }

async function call(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new CallError(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body.detail === "string" ? body.detail : response.status === 403 ? "Chỉ quản trị tri thức được quản lý nguồn tự động." : `Không thể thực hiện (${response.status}).`, response.status);
  }
  return response;
}
const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify(body) });
const lines = (value: FormDataEntryValue | null) => String(value || "").split(/\r?\n/).map(item => item.trim()).filter(Boolean);
const every = (hours: number) => hours % 24 === 0 ? (hours === 24 ? "mỗi ngày" : `${hours / 24} ngày một lần`) : `${hours} giờ một lần`;
const address = (url: string) => { try { const parsed = new URL(url); return parsed.hostname + (parsed.pathname === "/" ? "" : parsed.pathname) + parsed.search; } catch { return url; } };

export function KnowledgeCrawl() {
  const t = useT();
  const [sources, setSources] = useState<CrawlSource[] | null>(null);
  const [worker, setWorker] = useState<WorkerState>();
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");  // apart from `error`: a reload every 8 seconds must not wipe why an action was refused
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const ask = useConfirm();
  const [report, setReport] = useState<{ source: string; runs: Run[] | null; error?: string } | null>(null);
  const messages = useRef<HTMLDivElement>(null);
  // 403: the account cannot manage crawl sources. Audit 2026-12-17: the page kept the form, showed "Đang tải…" forever
  // and asked the server again every 8 seconds.
  const [denied, setDenied] = useState(false);

  const load = useCallback(async () => {
    try { const listed = await (await call(base)).json(); setSources(listed.items); setWorker(listed.worker); setLoadError(""); } catch (failure) {
      setLoadError((failure as Error).message);
      if (failure instanceof CallError && failure.status === 403) setDenied(true);
    }
  }, []);
  useEffect(() => {
    if (denied) return;
    void load(); const timer = window.setInterval(() => { if (!document.hidden) void load(); }, 8000); return () => window.clearInterval(timer);
  }, [load, denied]);
  if (denied) return <div data-testid="knowledge-crawl"><p role="alert" className="campus-alert" data-tone="danger">{loadError}</p></div>;

  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true); setError(""); setNotice("");
    try { await work(); setNotice(done); await load(); return true; } catch (failure) { setError((failure as Error).message); return false; } finally {
      setBusy(false);
      window.requestAnimationFrame(() => messages.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }));
    }
  }
  const settings = (source: CrawlSource, body: { active?: boolean; ingest_enabled?: boolean }, done: string) => void run(() => call(`${base}/${source.id}/settings`, json(body)), done);

  const create = (data: FormData) => void run(async () => {
    await call(base, json({ name: data.get("name"), owner_unit: data.get("owner_unit"), seed_urls: lines(data.get("seed_urls")), kind: data.get("kind"),
      include: lines(data.get("include")), exclude: lines(data.get("exclude")), max_depth: Number(data.get("max_depth")), max_pages: Number(data.get("max_pages")),
      interval_hours: Number(data.get("interval_hours")), mode: "REVIEW" }));
    setAdding(false);
  }, "Đã thêm nguồn. Nguồn mới chỉ chạy thử cho tới khi bạn xem báo cáo và bật lấy tài liệu.");

  async function openReport(source: CrawlSource) {
    if (report?.source === source.id) { setReport(null); return; }
    setReport({ source: source.id, runs: null });
    try {
      const runs = (await (await call(`${base}/${source.id}/runs`)).json()).items as Run[];
      setReport(old => old?.source === source.id ? { source: source.id, runs } : old);
    } catch (failure) { setReport(old => old?.source === source.id ? { source: source.id, runs: null, error: (failure as Error).message } : old); }
  }
  const runNow = async (source: CrawlSource) => {
    if (await ask({ title: "Lấy tài liệu ngay?", description: "Lượt chạy này tạo tài liệu thật và đưa vào hàng chờ duyệt.", details: [{ label: "Nguồn", value: source.name }], confirmLabel: "Lấy ngay" }))
      void run(() => call(`${base}/${source.id}/run`, json({ dry_run: false })), "Đã xếp lượt chạy. Tài liệu mới sẽ vào hàng chờ duyệt.");
  };
  const switchIngest = async (source: CrawlSource) => {
    const on = source.ingest_enabled;
    if (await ask({ title: on ? "Tắt lấy tài liệu từ nguồn này?" : "Bật lấy tài liệu từ nguồn này?", description: on ? "Nguồn chỉ còn chạy thử, không tạo tài liệu mới." : "Từ lượt chạy tới, tài liệu tìm thấy sẽ vào hàng chờ duyệt.",
      details: [{ label: "Nguồn", value: source.name }], confirmLabel: on ? "Tắt" : "Bật", destructive: on }))
      settings(source, { ingest_enabled: !on }, on ? "Đã tắt. Nguồn này chỉ còn chạy thử." : "Đã bật. Lượt chạy tới sẽ đưa tài liệu vào hàng chờ duyệt.");
  };
  const switchActive = async (source: CrawlSource) => {
    if (!source.active || await ask({ title: "Tạm dừng nguồn này?", description: "Nguồn không chạy theo lịch cho tới khi bạn bật lại.", details: [{ label: "Nguồn", value: source.name }], confirmLabel: "Tạm dừng", destructive: true }))
      settings(source, { active: !source.active }, source.active ? "Đã tạm dừng nguồn." : "Nguồn chạy lại theo lịch.");
  };

  const row = (source: CrawlSource) => {
    const open = report?.source === source.id;
    const counts = Object.entries(source.last_run?.counts ?? {}).filter(([, count]) => count > 0);
    return (
      <li key={source.id} className="campus-entry" data-muted={!source.active || undefined}>
        <div className="campus-entry-what"><strong>{source.name}</strong>
          <span>{source.seed_urls.map(address).join(", ")}</span>
          <span>{source.last_run_at ? `Chạy gần nhất ${whenIn(source.last_run_at, t)}${source.last_status_label ? ` (${source.last_status_label})` : ""}` : "Chưa chạy lần nào"}{!source.active ? "." : source.pending_run ? ". Lượt mới đang chờ chạy." : source.next_run_at ? `, lần tới ${whenIn(source.next_run_at, t)}.` : `, lặp lại ${every(source.interval_hours)}.`}</span>
        </div>
        <span className="campus-pill" data-tone={!source.active ? "neutral" : source.ingest_enabled ? "success" : "warning"}>{!source.active ? "Đang tạm dừng" : source.ingest_enabled ? "Đang lấy tài liệu" : "Chỉ chạy thử"}</span>
        {counts.length > 0 && <ul className="kb-tags" aria-label="Kết quả lần chạy gần nhất">{counts.map(([key, count]) => <li key={key} className="campus-pill" data-tone={DECISIONS[key]?.tone ?? "neutral"}>{DECISIONS[key]?.text ?? key}: {count}</li>)}</ul>}
        {source.active && !source.ingest_enabled && <p className="campus-note">Hệ thống chưa tạo tài liệu nào từ nguồn này. {source.last_run ? "Hãy xem báo cáo chạy thử rồi mới bật lấy tài liệu." : "Hãy chạy thử và xem báo cáo trước."}</p>}
        <div className="campus-entry-actions">
          {source.active && !source.ingest_enabled && source.last_run && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void switchIngest(source)}>Bật lấy tài liệu</button>}
          {source.active && source.ingest_enabled && <button type="button" className="fluent-btn-secondary" disabled={busy || !!source.pending_run} onClick={() => void runNow(source)}>Lấy ngay</button>}
          {source.active && <button type="button" className={source.last_run || source.ingest_enabled ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={busy || !!source.pending_run} onClick={() => void run(() => call(`${base}/${source.id}/run`, json({ dry_run: true })), "Đã xếp lượt chạy thử. Báo cáo có sau ít phút.")}>Chạy thử</button>}
          {source.last_run && <button type="button" className="fluent-btn-secondary" aria-expanded={open} onClick={() => void openReport(source)}>{open ? "Đóng báo cáo" : "Xem báo cáo"}</button>}
          {source.active && source.ingest_enabled && <button type="button" className="campus-text-button" disabled={busy} onClick={() => void switchIngest(source)}>Tắt lấy tài liệu</button>}
          <button type="button" className={source.active ? "campus-text-button" : "fluent-btn-primary"} data-tone={source.active ? "danger" : undefined} disabled={busy} onClick={() => void switchActive(source)}>{source.active ? "Tạm dừng" : "Bật lại"}</button>
          <CrawlSourceSettings source={source} busy={busy} onSave={body => run(() => call(`${base}/${source.id}/settings`, json(body)), "Đã lưu cấu hình nguồn.")} />
        </div>
        {open && report && <div className="campus-entry-form"><RunReport runs={report.runs} error={report.error} name={source.name} /></div>}
      </li>
    );
  };

  return (
    <div className="kb-documents" data-testid="knowledge-crawl">
      <div ref={messages} className="kb-answer">
        {[error, sources ? loadError : ""].filter((message, index, all) => message && all.indexOf(message) === index).map(message =>
          <p key={message} role="alert" className="campus-alert" data-tone="danger">{message}</p>)}
        {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      </div>
      {adding && (
        <section className="campus-panel" aria-label="Thêm nguồn tự động">
          <h2>Thêm nguồn tự động</h2>
          <CheckedForm className="kb-wide" label="Thêm nguồn tự động" submit="Thêm nguồn" busy={busy} onClose={() => setAdding(false)} onSubmit={create}
            note="Chỉ dùng cho trang công khai của trường. Hệ thống tôn trọng trang không cho phép lấy tự động, tải chậm và bỏ qua trang có dữ liệu cá nhân. Tệp đính kèm trong bài được lấy cùng bài, mẫu địa chỉ chỉ lọc trang. Tài liệu lấy về luôn chờ người duyệt.">
            <Field label="Tên nguồn"><input name="name" required data-min={3} data-need="Tên nguồn (ít nhất 3 ký tự)" maxLength={160} placeholder="Ví dụ: Thông báo của Phòng Đào tạo" /></Field>
            <Field label="Đơn vị ban hành"><input name="owner_unit" required data-min={2} maxLength={160} /></Field>
            <Field label="Địa chỉ bắt đầu" hint="Mỗi dòng một địa chỉ của trường, bắt đầu bằng https://" wide><textarea name="seed_urls" rows={2} required placeholder="https://…huce.edu.vn/thong-bao" /></Field>
            <Field label="Đây là"><select name="kind" defaultValue="LIST"><option value="LIST">Trang danh sách bài viết</option><option value="SITEMAP">Sơ đồ trang (sitemap)</option><option value="PAGE">Một trang duy nhất</option></select></Field>
            <Field label="Chạy lại sau mỗi (giờ)" hint="24 giờ là mỗi ngày một lần."><input name="interval_hours" type="number" inputMode="numeric" min={1} max={720} defaultValue={24} required data-need="Chạy lại sau mỗi (1 đến 720 giờ)" /></Field>
            <details className="campus-more" data-wide><summary>Tùy chọn nâng cao</summary>
              <div className="campus-fields">
                <Field label="Chỉ lấy địa chỉ khớp mẫu" hint="Mỗi dòng một mẫu. Để trống là lấy tất cả."><textarea name="include" rows={2} placeholder="^/thong-bao" /></Field>
                <Field label="Bỏ qua địa chỉ khớp mẫu" hint="Mỗi dòng một mẫu."><textarea name="exclude" rows={2} placeholder="page=\d+" /></Field>
                <Field label="Đi sâu tối đa (số lần bấm)"><input name="max_depth" type="number" inputMode="numeric" min={0} max={4} defaultValue={2} required data-need="Đi sâu tối đa (0 đến 4)" /></Field>
                <Field label="Số trang tối đa mỗi lượt"><input name="max_pages" type="number" inputMode="numeric" min={1} max={1000} defaultValue={200} required data-need="Số trang tối đa mỗi lượt (1 đến 1000)" /></Field>
              </div>
            </details>
          </CheckedForm>
        </section>
      )}
      <section className="campus-panel" aria-label="Danh sách nguồn tự động">
        <div className="campus-panel-head"><h2>Các nguồn đang khai báo</h2>
          <IconButton label="Tải lại" onClick={() => void load()} icon={<RefreshCw size={18} />} />
          {!adding && sources && sources.length > 0 && <button type="button" className="fluent-btn-primary" onClick={() => setAdding(true)}>Thêm nguồn</button>}</div>
        <WorkerNotice worker={worker} />
        {!sources ? <AsyncState status={loadError ? "error" : "loading"} errorMessage={loadError} loadingMessage="Đang tải…" onRetry={() => void load()} />
          : !sources.length ? <div className="campus-empty-state"><Globe aria-hidden="true" /><h2>Chưa có nguồn tự động nào</h2><p>Khai báo một trang thông báo công khai, hệ thống sẽ tự tìm văn bản mới và đưa vào hàng chờ duyệt.</p>
            {!adding && <button type="button" className="fluent-btn-primary" onClick={() => setAdding(true)}>Thêm nguồn</button>}</div>
          : <ul className="campus-entries">{sources.map(row)}</ul>}
      </section>
    </div>
  );
}

/** What the latest run found, address by address: pages with something to do first, unchanged ones folded away. */
function RunReport({ runs, error, name }: { runs: Run[] | null; error?: string; name: string }) {
  const t = useT();
  if (!runs) return <AsyncState status={error ? "error" : "loading"} errorMessage={error} loadingMessage="Đang tải báo cáo…" />;
  const latest = runs[0];
  if (!latest) return <AsyncState status="empty" emptyMessage="Chưa có lần lấy tài liệu nào." />;
  const found = latest.decisions ?? [];
  const quiet = found.filter(item => ["UNCHANGED", "EXISTS", "SKIPPED", "DUPLICATE"].includes(item.decision)), main = found.filter(item => !quiet.includes(item));
  const table = (items: Decision[]) => (
    <ul className="campus-lines">{items.map((item, index) => (
      <li key={index}><strong>{item.title || address(item.url)}</strong>
        <span>{item.reason}{" "}<a href={item.url} target="_blank" rel="noreferrer">Mở trang<ExternalLink size={14} aria-hidden="true" /><span className="sr-only"> {item.title ?? address(item.url)} (mở thẻ mới)</span></a></span>
        <span className="campus-pill" data-tone={DECISIONS[item.decision]?.tone ?? "neutral"}>{DECISIONS[item.decision]?.text ?? item.decision}</span></li>))}</ul>
  );
  return (
    <section aria-label={`Báo cáo lượt chạy: ${name}`} className="kb-report">
      <h3>{latest.dry_run ? "Lượt chạy thử, chưa lấy tài liệu nào" : "Lượt lấy tài liệu"}</h3>
      <p className="campus-note">{whenText(latest.started_at, t)}, {RUN_STATES[latest.state] ?? latest.state}.{latest.error ? ` ${latest.error}` : ""}</p>
      {found.length === 0 && <p className="campus-note">Lượt này không tìm thấy trang nào.</p>}
      {main.length > 0 && table(main)}
      {quiet.length > 0 && <details className="campus-more"><summary>Không đổi hoặc bỏ qua ({quiet.length})</summary>{table(quiet)}</details>}
      {!!latest.decisions_cut && <p className="campus-note">Còn {latest.decisions_cut} địa chỉ không hiện ở đây, phần lớn là địa chỉ bỏ qua.</p>}
    </section>
  );
}
