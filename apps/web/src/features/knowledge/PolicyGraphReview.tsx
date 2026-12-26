"use client";

import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, CheckCircle2, FileSearch } from "lucide-react";
import { CheckedForm, Field, SearchField } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";
import { useOpened } from "@/lib/use-opened";
import { fullDate } from "@/lib/vn-date";
import { searchKey } from "./platform-model";

export interface GraphSource {
  source_id: string; document_version_id: string; chunk_id: string;
  content_sha256: string; locator: Record<string, unknown>; quote: string;
}
export interface GraphNode {
  id: string; kind: string; label: string; aliases: string[]; source: GraphSource;
  operator: "ALL" | "ANY" | null; members: string[];
  qualifiers: string[]; predicate?: { comparator: string; value: string; unit: string } | null;
}
export interface GraphEdge {
  id: string; from_id: string; to_id: string; relation: string;
  source: GraphSource; scope: { audiences: string[]; faculties: string[]; programs: string[] };
  interval: { status: string; start: string | null; end: string | null };
}
export interface GraphView {
  proposal: { id: string; origin: string; nodes: GraphNode[]; edges: GraphEdge[];
    index_fingerprint: string; source_fingerprint: string };
  reviews: { target: string; verdict: string; note: string; reviewer: string; revision: number }[];
  issues: { target: string; code: string }[]; revision: number;
  publication: Record<string, unknown> | null; raw_proposal: string;
}

const KIND: Record<string, string> = {
  PolicyDocument: "Văn bản", Clause: "Điều khoản", Procedure: "Thủ tục", Form: "Biểu mẫu", OrganizationUnit: "Đơn vị",
  Audience: "Đối tượng", ConditionGroup: "Nhóm điều kiện", Condition: "Điều kiện", Exception: "Ngoại lệ", EffectiveInterval: "Thời gian hiệu lực",
};
const RELATION: Record<string, string> = {
  requires: "cần", applies_to: "áp dụng cho", handled_by: "do đơn vị này giải quyết:", defined_by: "được quy định tại", has_exception: "có ngoại lệ", supersedes: "thay thế",
};
const VERDICTS: Record<string, { text: string; tone: string }> = {
  approved: { text: "Đã duyệt", tone: "success" }, needs_source: { text: "Thiếu nguồn", tone: "warning" }, conflicting: { text: "Mâu thuẫn", tone: "warning" }, rejected: { text: "Đã từ chối", tone: "danger" },
};
const CHOICES: [string, string][] = [["approved", "Đúng với nguồn"], ["needs_source", "Thiếu nguồn"], ["conflicting", "Mâu thuẫn"], ["rejected", "Từ chối"]];
// The codes of application/policy_graph/service.py.
const ISSUES: Record<string, string> = {
  DUPLICATE_ID: "Trùng mã", PREDICATE_SOURCE_MISMATCH: "Con số không khớp đoạn nguồn", DUPLICATE_ALIAS: "Trùng tên gọi khác", QUANTIFIER_SOURCE_MISMATCH: "Cách gộp điều kiện không khớp đoạn nguồn",
  INCOMPLETE_CONDITION_GROUP: "Nhóm điều kiện còn thiếu", DUPLICATE_CONDITION_SPAN: "Hai điều kiện trích cùng một đoạn", DUPLICATE_EDGE: "Quan hệ bị lặp", DANGLING_EDGE: "Quan hệ nối tới mục không có",
  EDGE_SCOPE_MISMATCH: "Phạm vi áp dụng không khớp", EFFECTIVE_DATE_SOURCE_MISMATCH: "Ngày hiệu lực không khớp đoạn nguồn", DIRECTED_CYCLE: "Các quan hệ nối thành vòng", TEMPORAL_CONFLICT: "Hai quy định cùng hiệu lực mà khác nhau",
  SOURCE_UNAVAILABLE: "Không mở được đoạn nguồn",
};
const SCOPE: Record<string, string> = { STUDENT: "sinh viên", LECTURER: "giảng viên", PUBLIC: "toàn trường", STAFF: "cán bộ" };
const PAGE = 30;

/** Checking the proposed graph record by record against the quoted passage, then publishing the whole version. */
export function PolicyGraphReview({ view, onReview, onPreview, onPublish, onExtract }: {
  view: GraphView;
  onReview: (target: string, verdict: string, note: string, revision: number) => Promise<void>;
  onPreview: (revision: number) => Promise<{ confirmation: string; preview: Record<string, unknown> }>;
  onPublish: (revision: number, confirmation: string) => Promise<void>;
  onExtract?: (target: string) => Promise<void>;
}) {
  const nodes = view.proposal.nodes, edges = view.proposal.edges;
  const labels = new Map(nodes.map(n => [n.id, n.label]));
  const latest = new Map(view.reviews.map(r => [r.target, r]));
  const nameOf = (id: string) => labels.get(id) ?? id;
  const sentence = (e: GraphEdge) => `${nameOf(e.from_id)} ${RELATION[e.relation] ?? e.relation} ${nameOf(e.to_id)}`;
  const rows = [...edges.map(e => ({ id: e.id, kind: "Quan hệ", title: sentence(e) })), ...nodes.map(n => ({ id: n.id, kind: KIND[n.kind] ?? "Mục khác", title: n.label }))];
  const titleOf = (id: string) => rows.find(r => r.id === id)?.title ?? id;
  const left = rows.filter(r => latest.get(r.id)?.verdict !== "approved");

  const [selected, setSelected] = useState(left[0]?.id ?? rows[0]?.id ?? "");
  const [shown, setShown] = useState(false);
  const [onlyLeft, setOnlyLeft] = useState(false);
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [verdict, setVerdict] = useState("approved");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<{ confirmation: string; preview: Record<string, unknown> } | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (shown) { heading.current?.focus({ preventScroll: true }); heading.current?.scrollIntoView?.({ block: "nearest" }); } }, [shown, selected]);

  const node = nodes.find(n => n.id === selected), edge = edges.find(e => e.id === selected);
  const record = node ?? edge;
  const review = latest.get(selected);
  const complete = left.length === 0 && view.issues.length === 0;
  const wanted = searchKey(query.trim());
  const found = (onlyLeft ? left : rows).filter(r => !wanted || searchKey(`${r.kind} ${r.title}`).includes(wanted));
  const problems = view.issues.filter(i => i.target === selected);

  async function action(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); } catch { setError("Chưa thực hiện được. Hãy tải lại trang để lấy phiên bản mới nhất rồi thử lại."); }
    finally { setBusy(false); }
  }
  const turnTo = (id: string) => { if (id !== selected) { setSelected(id); setNote(""); setVerdict("approved"); } setShown(true); };
  const address = useOpened("item", id => { if (!id) setShown(false); else if (rows.some(row => row.id === id)) turnTo(id); }, { keeps: true });
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("item");
    if (id && rows.some(row => row.id === id)) turnTo(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, for the address the page was opened with
  }, []);
  const show = (id: string) => { turnTo(id); address(id, { over: !window.matchMedia?.("(min-width: 861px)")?.matches }); };
  const choose = (id: string) => id === selected ? show(id) : void leaveBy(() => show(id));
  const where = record ? Object.entries(record.source.locator).filter(([, value]) => value !== null && value !== "").map(([key, value]) =>
    key === "page_start" || key === "page" ? `Trang ${String(value)}` : key === "page_end" ? "" : typeof value === "string" ? value : "").filter(Boolean).join(", ") : "";
  const scopeOf = (e: GraphEdge) => [...new Set([...e.scope.audiences, ...e.scope.faculties, ...e.scope.programs].map(value => SCOPE[value] ?? value))].join(", ");

  return (
    <section aria-label="Đối chiếu đồ thị quy chế" className="kb-documents">
      <section className="campus-panel" aria-label="Tiến độ đối chiếu">
        <div className="campus-panel-head"><h2>{view.publication ? "Phiên bản đã công bố" : left.length ? `Còn ${left.length} trong ${rows.length} mục chưa duyệt` : "Đã duyệt mọi mục"}</h2>
          <span className="campus-pill" data-tone={view.publication ? "success" : "warning"}>{view.publication ? "Đã công bố" : "Chưa công bố"}</span></div>
        {!view.publication && <progress className="kb-progress" aria-label="Số mục đã duyệt" value={rows.length - left.length} max={rows.length} />}
        <p className="campus-note">{view.publication ? "Phiên bản đã công bố không sửa được nữa. Muốn thay đổi, hãy tạo đề xuất mới." : "So từng quan hệ với đoạn nguồn nguyên văn. Đồ thị chỉ giúp tìm đúng điều khoản, không thay cho việc xét hồ sơ."}</p>
        {view.issues.length > 0 && <div role="alert" className="campus-alert" data-tone="warning"><div><strong>{view.issues.length} lỗi phải xử lý trước khi công bố</strong>
          <ul>{view.issues.slice(0, 8).map((i, n) => <li key={n}><button type="button" className="campus-text-button" onClick={() => choose(i.target)}>{titleOf(i.target)}</button>: {(ISSUES[i.code] ?? "Cần kiểm tra lại").toLowerCase()}</li>)}</ul></div></div>}
        {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
        {!view.publication && complete && !preview && <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => action(async () => setPreview(await onPreview(view.revision)))}>Công bố phiên bản này</button></div>}
        {!view.publication && preview && (
          <section className="kb-change" aria-label="Công bố phiên bản này?"><h3>Công bố phiên bản này?</h3>
            <p className="campus-note">{edges.length} quan hệ và {nodes.length} mục đã duyệt sẽ được dùng. Các phiên bản trước vẫn được giữ lại.</p>
            <div className="campus-form-foot"><button type="button" className="fluent-btn-primary" disabled={busy || !complete} onClick={() => action(async () => { await onPublish(view.revision, preview.confirmation); setPreview(null); })}>Công bố</button>
              <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => setPreview(null)}>Quay lại</button></div></section>
        )}
      </section>
      <div className="kb-library" data-open={shown ? "" : undefined}>
        <section className="campus-panel kb-list" aria-label="Danh sách quan hệ và mục">
          <SearchField label="Tìm quan hệ hoặc mục" value={query} placeholder="Tên thủ tục, điều khoản" onChange={value => { setQuery(value); setLimit(PAGE); }} />
          {left.length > 0 && left.length < rows.length && <div className="campus-quick" role="group" aria-label="Lọc theo trạng thái">
            <button type="button" aria-pressed={!onlyLeft} onClick={() => setOnlyLeft(false)}>Tất cả <small>{rows.length}</small></button>
            <button type="button" aria-pressed={onlyLeft} onClick={() => setOnlyLeft(true)}>Chưa duyệt <small>{left.length}</small></button></div>}
          {found.length === 0 && <p role="status" className="campus-note">Không có mục nào khớp.</p>}
          <ul>{found.slice(0, limit).map(row => {
            const done = VERDICTS[latest.get(row.id)?.verdict ?? ""];
            return <li key={row.id}><button type="button" aria-pressed={row.id === selected} onClick={() => choose(row.id)}><strong>{row.title}</strong><span>{row.kind}</span>
              <em className="campus-pill" data-tone={done?.tone ?? "neutral"}>{done?.text ?? "Chưa đối chiếu"}</em></button></li>; })}</ul>
          {found.length > limit && <button type="button" className="fluent-btn-secondary" onClick={() => setLimit(n => n + PAGE)}>Xem thêm {Math.min(PAGE, found.length - limit)} mục</button>}
        </section>
        <section className="campus-panel kb-detail" aria-label="Chi tiết để đối chiếu">
          {!record ? <div className="campus-empty-state"><FileSearch aria-hidden="true" /><h2>Chọn một mục</h2></div> : <>
            <button type="button" className="campus-text-button kb-back" onClick={() => { setShown(false); address(null); }}><ArrowLeft size={18} aria-hidden="true" />Về danh sách</button>
            <div className="campus-panel-head"><h2 ref={heading} tabIndex={-1}>{titleOf(selected)}</h2>{review && <span className="campus-pill" data-tone={VERDICTS[review.verdict]?.tone}>{VERDICTS[review.verdict]?.text ?? review.verdict}</span>}</div>
            {problems.map((i, n) => <p key={n} className="campus-alert" data-tone="warning">{ISSUES[i.code] ?? "Cần kiểm tra lại"}.</p>)}
            <figure className="kb-source"><figcaption>Đoạn nguồn nguyên văn{where ? `, ${where.toLowerCase()}` : ""}</figcaption><blockquote className="kb-quote">{record.source.quote}</blockquote></figure>
            {edge && <dl className="campus-facts">
              <div><dt>Áp dụng cho</dt><dd className="kb-first">{scopeOf(edge) || "chưa ghi rõ"}</dd></div>
              <div><dt>Hiệu lực</dt><dd>{edge.interval.status === "unknown" || !edge.interval.start ? "Chưa xác minh ngày hiệu lực" : `Từ ${fullDate(edge.interval.start)}${edge.interval.end ? ` đến ${fullDate(edge.interval.end)}` : ", chưa có ngày kết thúc"}`}</dd></div></dl>}
            {nodes.filter(n => n.id === selected || n.id === edge?.to_id || n.id === edge?.from_id).filter(n => n.operator || n.predicate || n.qualifiers.length).map(n => <div key={n.id} className="campus-quote">
              <strong>{n.label}</strong>
              {n.operator && <><p>{n.operator === "ALL" ? "Cần đủ mọi điều kiện:" : "Chỉ cần một trong các điều kiện:"}</p><ul>{n.members.map(k => <li key={k}>{nameOf(k)}</li>)}</ul></>}
              {n.predicate && <p>{n.predicate.comparator} {n.predicate.value} {n.predicate.unit}</p>}
              {n.qualifiers.map(q => <p key={q}>{q}</p>)}
            </div>)}
            {review && <p className="campus-quote"><strong>Lần duyệt gần nhất:</strong> {review.note}</p>}
            {!view.publication && (
              <CheckedForm label="Kết luận sau khi đối chiếu" title="Kết luận của bạn" submit="Lưu kết luận" busy={busy} onSubmit={() => void action(async () => { setPreview(null); await onReview(selected, verdict, note, view.revision); setNote(""); })}>
                <div className="campus-options" data-wide role="group" aria-label="Kết luận">{CHOICES.filter(([value]) => value !== "approved" || view.issues.length === 0).map(([value, label]) => (
                  <label key={value}><input type="radio" name="graph-verdict" checked={verdict === value} required onChange={() => setVerdict(value)} data-need="Kết luận" />{label}</label>))}</div>
                {view.issues.length > 0 && <p className="campus-note" data-wide>Còn lỗi phải xử lý nên chưa chọn được “Đúng với nguồn”.</p>}
                <Field label="Bạn đã đối chiếu những gì" wide hint="Nguồn, điều kiện và ngày hiệu lực."><textarea rows={3} required data-min={8} data-need="Bạn đã đối chiếu những gì (ít nhất 8 ký tự)" value={note} onChange={e => setNote(e.target.value)} /></Field>
              </CheckedForm>
            )}
            {view.publication && <p className="campus-note kb-quiet"><CheckCircle2 size={18} aria-hidden="true" />Mục này đã công bố.</p>}
            {onExtract && <details className="campus-more"><summary>Tạo đề xuất mới từ đoạn này</summary>
              <p className="campus-note">Trợ lý AI đọc lại đoạn nguồn đang mở và đề xuất một phiên bản mới để bạn đối chiếu. Phiên bản hiện tại không đổi.</p>
              <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => action(async () => { setPreview(null); await onExtract(selected); })}>{busy ? "Đang thực hiện…" : "Tạo đề xuất"}</button></details>}
            <details className="campus-more"><summary>Mã để tra cứu</summary><dl className="campus-facts">
              <div><dt>Mã mục</dt><dd>{record.id}</dd></div><div><dt>Mã nguồn</dt><dd>{record.source.source_id}</dd></div><div><dt>Mã phiên bản tài liệu</dt><dd>{record.source.document_version_id}</dd></div><div><dt>Mã kiểm đoạn trích</dt><dd>{record.source.content_sha256}</dd></div></dl></details>
          </>}
        </section>
      </div>
      <section className="campus-panel kb-raw" aria-label="Chi tiết kỹ thuật"><details className="campus-more"><summary>Chi tiết kỹ thuật của phiên bản</summary>
        <dl className="campus-facts"><div><dt>Mã phiên bản</dt><dd>{view.proposal.id}</dd></div><div><dt>Lần duyệt</dt><dd>{view.revision}</dd></div><div><dt>Dấu vân tay chỉ mục</dt><dd>{view.proposal.index_fingerprint}</dd></div><div><dt>Dấu vân tay nguồn</dt><dd>{view.proposal.source_fingerprint}</dd></div></dl>
        <pre tabIndex={0} aria-label="Đề xuất nguyên bản">{view.raw_proposal}</pre></details></section>
    </section>
  );
}
