"use client";

import React, { useCallback, useEffect, useState } from "react";
import { GitCompareArrows, Scale } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { ApiClient } from "../../lib/api/client";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { FeatureGate, useFeature } from "../../lib/features";
import Link from "@/components/shared/PageLink";

interface Change { status: string; labels: string[]; severity: "HIGH" | "MEDIUM" | "LOW"; renumbered: boolean; family: string; path: string; similarity: number | null;
  old_unit_id?: string | null; new_unit_id?: string | null;
  numeric: { old: string | null; new: string | null }[] }
interface Report { old_release: string | null; new_release: string; status: "ANALYZED" | "BASELINE_ONLY"; summary: { by_status?: Record<string, number>; by_severity?: Record<string, number> };
  truncated?: boolean; items: Change[]; dependencies: { rules?: { rule_id: string; version?: number }[]; eval_cases?: unknown[] } }
interface Side { value: string; quote: string; doc_title?: string | null; path?: string | null }
interface Conflict { code: string; kind: string; subject: string; name?: string; a: Side; b: Side }
interface ConflictList { count: number; facts?: number; items: Conflict[] }

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });
const SEVERITY: Record<Change["severity"], { text: string; tone: string; hint: string }> = {
  HIGH: { text: "Cao", tone: "danger", hint: "Đổi số liệu, đối tượng áp dụng hoặc bị gỡ bỏ" }, MEDIUM: { text: "Vừa", tone: "warning", hint: "Đổi nội dung khác" }, LOW: { text: "Thấp", tone: "neutral", hint: "Chỉ đổi câu chữ hoặc vị trí" },
};
const RANK: Change["severity"][] = ["HIGH", "MEDIUM", "LOW"];
const STATUS: Record<string, string> = { ADDED: "Thêm mới", REMOVED: "Bị gỡ", MODIFIED: "Sửa đổi", MOVED: "Chuyển chỗ", UNCHANGED: "Giữ nguyên",
  UNCHANGED_TEXT_NEW_EDITION: "Văn bản mới, nội dung như cũ" };
// The labels of domain/policy_impact/diff.py.
const LABEL: Record<string, string> = { NUMERIC: "số liệu", DEADLINE: "thời hạn", NEGATION: "phủ định", SCOPE: "đối tượng áp dụng",
  EFFECTIVE: "hiệu lực", WORDING_ONLY: "chỉ câu chữ", TEXT_OTHER: "nội dung khác" };

function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "Không tải được dữ liệu.";
}

/** "20% thành 25%", "thêm 25%", "bỏ 20%". */
const numbersText = (numeric: Change["numeric"]): string =>
  (numeric ?? []).map(n => n.old && n.new ? `${n.old} thành ${n.new}` : n.new ? `thêm ${n.new}` : `bỏ ${n.old ?? ""}`).join("; ");

const MAX_DRAFT = 10, PAGE = 20;
const changeId = (c: Change) => c.new_unit_id || c.old_unit_id || "";
const place = (path: string) => path.split(/\s*>\s*/).join(", ");

function ImpactReport() {
  const canDraft = useFeature("policy.impact_announcements");
  const [chosen, setChosen] = useState<string[]>([]);
  const [drafted, setDrafted] = useState(false);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const load = useCallback(async () => {
    try { setReport(await client().get<Report>("/v1/policy-impact/report")); setError(null); } catch (e) { setReport(null); setError(message(e)); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  async function snapshot() {
    setBusy(true);
    try { await client().post("/v1/policy-impact/snapshot", {}); await load(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const toggle = (id: string, on: boolean) => setChosen(now => on ? [...now, id].slice(0, MAX_DRAFT) : now.filter(x => x !== id));
  async function draft() {
    if (!report) return;
    setBusy(true); setDrafted(false);
    try {
      await client().post("/v1/policy-impact/announcement-draft", { release: report.new_release, unit_ids: chosen });
      setDrafted(true); setChosen(now => now.filter(id => !chosen.includes(id))); setError(null); // ticked meanwhile: for the next one
    } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const items = [...(report?.items ?? [])].sort((a, b) => RANK.indexOf(a.severity) - RANK.indexOf(b.severity));
  const anyNumbers = items.some(c => numbersText(c.numeric));
  const analysed = report?.status === "ANALYZED";
  const rules = report?.dependencies.rules?.length ?? 0, cases = report?.dependencies.eval_cases?.length ?? 0;
  return (
    <section aria-labelledby="impact-title" className="campus-panel">
      <h2 id="impact-title">Thay đổi so với bản phát hành trước</h2>
      <p className="campus-note">Hệ thống so từng đoạn của bộ tài liệu đang phát hành với bản trước, để biết luật và câu kiểm thử nào cần rà lại.</p>
      {!report && !error && <AsyncState status="loading" loadingMessage="Đang tải kết quả so sánh…" />}
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {report?.status === "BASELINE_ONLY" && <div className="campus-empty-state"><GitCompareArrows aria-hidden="true" /><h2>Chưa có bản trước để so</h2><p>Bản hiện tại đã được ghi lại. Lần phát hành sau sẽ được so với bản này.</p></div>}
      {report && analysed && items.length === 0 && <div className="campus-empty-state"><GitCompareArrows aria-hidden="true" /><h2>Không có thay đổi nào</h2><p>Nội dung quy chế giống hệt bản phát hành trước.</p></div>}
      {report && analysed && items.length > 0 && <>
        <div className="campus-figures kb-levels">{RANK.filter(key => report.summary.by_severity?.[key]).map(key => (
          <div key={key} className="campus-figure" data-tone={key === "HIGH" ? "danger" : undefined}><span>Mức {SEVERITY[key].text.toLowerCase()}</span><strong>{report.summary.by_severity![key]}</strong><small>{SEVERITY[key].hint}</small></div>))}</div>
        {(rules > 0 || cases > 0) && <div role="status" className="campus-alert" data-tone="warning"><div>
          {rules > 0 && <p><strong>{rules} luật trích đoạn đã đổi, cần rà lại.</strong> <Link href="/knowledge/policy-rules">Mở luật từ quy chế</Link></p>}
          {cases > 0 && <p>{cases} câu kiểm thử dùng đoạn đã đổi.</p>}</div></div>}
        {canDraft && <p className="campus-note">Đánh dấu tối đa {MAX_DRAFT} thay đổi để soạn nháp thông báo cho sinh viên. Bản nháp trích nguyên văn nội dung mới và không tự gửi.</p>}
        <table className="campus-table campus-rows kb-changes">
          <caption className="sr-only">Các đoạn thay đổi</caption>
          <thead><tr><th scope="col">Vị trí</th><th scope="col">Thay đổi</th>{anyNumbers && <th scope="col">Số liệu</th>}<th scope="col">Mức</th></tr></thead>
          <tbody>{items.slice(0, limit).map((c, i) => {
            const id = changeId(c), labels = c.labels.map(l => LABEL[l] ?? "nội dung khác").join(", "), numbers = numbersText(c.numeric);
            return (
              <tr key={i}>
                <th scope="row">{canDraft && id && (chosen.includes(id) || chosen.length < MAX_DRAFT)
                  ? <label className="kb-pick"><input type="checkbox" aria-label={`Chọn thay đổi ${c.path}`} checked={chosen.includes(id)} onChange={e => toggle(id, e.target.checked)} /><span>{place(c.path)}</span></label> : place(c.path)}</th>
                <td data-label="Thay đổi">{STATUS[c.status] ?? c.status}{labels ? `: ${labels}` : ""}{c.renumbered && <small>Đã đánh số lại</small>}</td>
                {anyNumbers && <td data-label="Số liệu" data-empty={numbers ? undefined : ""}>{numbers}</td>}
                {/* Red only where something a student may rely on is gone or has another number: on every row it would say nothing. */}
                <td data-label="Mức"><span className="campus-pill" data-tone={SEVERITY[c.severity]?.tone === "danger" && !numbers && c.status !== "REMOVED" ? undefined : SEVERITY[c.severity]?.tone}>{SEVERITY[c.severity]?.text ?? c.severity}</span></td>
              </tr>);
          })}</tbody>
        </table>
        {items.length > limit && <button type="button" className="fluent-btn-secondary kb-all" onClick={() => setLimit(n => n + PAGE)}>Xem thêm {Math.min(PAGE, items.length - limit)} thay đổi</button>}
        {report.truncated && <p className="campus-note">Danh sách rất dài nên chỉ hiện phần đầu.</p>}
        {canDraft && chosen.length > 0 && <div className="campus-form-foot kb-draftbar">
          <button className="fluent-btn-primary" type="button" disabled={busy} onClick={() => void draft()}>Soạn nháp từ {chosen.length} thay đổi</button>
          <button className="fluent-btn-secondary" type="button" onClick={() => setChosen([])}>Bỏ chọn</button></div>}
      </>}
      {drafted && <p role="status" className="campus-alert" data-tone="success"><span>Đã tạo bản nháp thông báo, chưa gửi cho ai. Hãy chọn lại người nhận và đọc lại nội dung trước khi gửi. <Link href="/announcements/manage">Mở trang quản lý thông báo</Link></span></p>}
      {(report || error) && <div className="campus-form-foot"><button className="fluent-btn-secondary" type="button" disabled={busy} onClick={() => void snapshot()}>{busy ? "Đang phân tích…" : "Phân tích lại bản đang phát hành"}</button></div>}
      {report && <details className="campus-more"><summary>Mã để tra cứu</summary><dl className="campus-facts">
        {report.old_release && report.old_release !== "unknown" && <div><dt>Bản trước</dt><dd>{report.old_release}</dd></div>}<div><dt>Bản hiện tại</dt><dd>{report.new_release === "unknown" ? "Chưa có" : report.new_release}</dd></div>
        {rules > 0 && <div><dt>Luật cần rà</dt><dd>{report.dependencies.rules!.map(r => r.rule_id).join(", ")}</dd></div>}</dl></details>}
    </section>
  );
}

function Conflicts() {
  const [data, setData] = useState<ConflictList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => { setError(null); client().get<ConflictList>("/v1/policy-conflicts").then(setData).catch(e => setError(message(e))); }, []);
  useEffect(() => { load(); }, [load]);
  return (
    <section aria-labelledby="conflicts-title" className="campus-panel">
      <h2 id="conflicts-title">Các nguồn ghi khác nhau</h2>
      {!data && <AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang đối chiếu các nguồn…" onRetry={load} />}
      {data && (data.facts === 0 ? <div className="campus-empty-state"><Scale aria-hidden="true" /><h2>Chưa có dữ kiện để đối chiếu</h2><p>Bộ tài liệu đang phát hành chưa có dữ kiện (mức phí, thời hạn, điểm số) được trích ra để so giữa các nguồn.</p></div>
        : data.count === 0 ? <div className="campus-empty-state"><Scale aria-hidden="true" /><h2>Các nguồn thống nhất với nhau</h2><p>Không thấy hai nguồn nào ghi khác nhau cho cùng một dữ kiện.</p></div> : (
        <ul className="campus-entries">{data.items.map((c, i) => (
          <li key={i} className="campus-entry">
            <div className="campus-entry-what"><strong>{c.name ?? c.subject}</strong><span>Một nguồn ghi <b>{c.a.value}</b>, nguồn khác ghi <b>{c.b.value}</b>.</span></div>
            <details className="campus-more"><summary>Xem hai đoạn</summary><div className="kb-pair">{[c.a, c.b].map((side, n) => <figure key={n}><figcaption>{side.value}{side.doc_title && <small>{[side.doc_title, side.path && place(side.path)].filter(Boolean).join(", ")}</small>}</figcaption><blockquote className="kb-quote">{side.quote}</blockquote></figure>)}</div></details>
          </li>
        ))}</ul>
      ))}
      {data && data.count > data.items.length && <p className="campus-note">Có {data.count} chỗ khác nhau; danh sách hiện {data.items.length} chỗ đầu.</p>}
    </section>
  );
}

/** For knowledge administrators: what changed in the regulation between releases, what depends on it, and conflicting facts. */
export function PolicyImpact() {
  return (
    <>
      <FeatureGate feature="policy.impact"><ImpactReport /></FeatureGate>
      <FeatureGate feature="policy.conflicts"><Conflicts /></FeatureGate>
    </>
  );
}
