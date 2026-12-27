"use client";

import React, { useRef, useState } from "react";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field } from "@/components/shared/fields";
import { fullDate } from "@/lib/vn-date";
import { ApiClient } from "../../lib/api/client";
import { knowledgeStateLabel } from "../../lib/knowledge-errors";

const base = "/v1/knowledge/platform";
type Axis = { kind: "UNKNOWN" | "ALL" | "VALUES"; values: string[] };
type Witness = { artifact_id: string; artifact_sha256: string; locator: Record<string, unknown>; verbatim: string; text_sha256: string };
type Interval = { from_day: string | null; until_day: string | null; end_kind: "UNKNOWN" | "OPEN" | "KNOWN"; timezone: string; basis: Witness | null };
type Identity = { tenant_id: string; family_id: string; issuer: string; document_number: string | null; issued_on: string | null;
  verification: "CANDIDATE" | "VERIFIED"; identity_basis: Witness | null; effective: Interval;
  scope: Record<"programmes" | "cohorts" | "academic_years", Axis> };
const RELATION_KINDS: Record<string, string> = { REPLACES: "Thay thế toàn bộ", SUPPLEMENTS: "Bổ sung, giữ cả hai", ALIAS: "Cùng một văn bản, đăng ở nơi khác" };
type Relation = { from_edition: string; to_edition: string; kind: string; effective: Interval; witness: Witness; target_unit_ids: string[] };
type Workspace = { state: string; edition_id: string; source_id: string; identity: Identity; expected_revision: number; can_verify: boolean;
  basis_note?: string | null; recorded_at?: string;
  total_pages: number; page: { page_index: number; page: number | null; text: string } | null; page_witness: Witness | null;
  related_editions: Array<{ id: string; created_by: string; recorded_at: string }>;
  relations: Array<{ relation_id: string; revision: number; decision_state: string; created_by: string; relation: Relation; basis_note: string }> };
type Resolution = { state: string; segments: Array<{ scope: Record<string, string | null>;
  selected: Array<{ edition_id: string; unit_ids: string[] }>; excluded: Array<{ edition_id: string; reason: string }>;
  issues: Array<{ reason: string; fields?: string[]; edition_id?: string; edition_ids?: string[] }> }> };
const axes = { programmes: "Chương trình", cohorts: "Khóa", academic_years: "Năm học" } as const;
const names: Record<string, string> = {
  EFFECTIVE_START_UNKNOWN: "Chưa rõ ngày bắt đầu", EFFECTIVE_END_UNKNOWN: "Chưa rõ ngày kết thúc",
  FUTURE_EDITION: "Chưa tới ngày áp dụng", EXPIRED_FOR_QUERY: "Đã hết hiệu lực tại ngày hỏi", OUTSIDE_SCOPE: "Ngoài phạm vi hỏi",
  SCOPE_NEEDS_INFORMATION: "Cần bổ sung phạm vi", IDENTITY_UNVERIFIED: "Định danh chưa được xác minh", EDITION_CONFLICT: "Các bản còn mâu thuẫn",
  FAMILY_CONCLUSION_BLOCKED: "Chưa đủ căn cứ kết luận cho nhóm văn bản", EXPLICIT_REPLACEMENT: "Có căn cứ thay thế",
  DEPENDENCY_GRAPH_UNVERIFIED: "Phụ thuộc điều kiện chưa được xác minh", RELATION_UNVERIFIED: "Quan hệ chưa được xác minh",
  CURRENT_AUTHORIZATION_DENIED: "Quyền sử dụng hiện tại không cho phép", NOT_KNOWN_AT_QUERY_TIME: "Hệ thống chưa biết bản này tại thời điểm hỏi",
};

export function EditionWorkspace({ versionId, actorId }: { versionId: string; actorId: string }) {
  const [open, setOpen] = useState(false);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [draft, setDraft] = useState<Identity | null>(null);
  const [expected, setExpected] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [note, setNote] = useState("");
  const [resolution, setResolution] = useState<Resolution | null>(null);
  const [queryDay, setQueryDay] = useState("");
  const [queryScope, setQueryScope] = useState({ programmes: "", cohorts: "", academic_years: "" });
  const key = useRef<string | null>(null);
  async function load(page = 0, reset = true) {
    const data = await new ApiClient().get<Workspace>(`${base}/versions/${versionId}/edition-workspace?page_index=${page}`);
    setWorkspace(old => reset || !old ? data : { ...old, page: data.page, page_witness: data.page_witness, total_pages: data.total_pages });
    if (reset) { setDraft(data.identity ?? null); setExpected(data.expected_revision ?? 0); setResolution(null); key.current = null; }
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function post(path: string, body: unknown) {
    key.current ||= crypto.randomUUID();
    const result = await new ApiClient().post(path, body, { "Idempotency-Key": key.current });
    key.current = null; return result;
  }
  const forget = () => { key.current = null; };
  const save = (data: FormData) => {
    if (!workspace || !draft) return;
    void run(async () => {
      await post(`${base}/editions/${workspace.edition_id}/decisions`, { expected_revision: expected, identity: draft,
        basis_note: note, confirmed_source_basis: data.get("compared") === "on" });
      setNotice("Đã lưu thông tin văn bản. Trợ lý vẫn dùng bản hiện tại."); await load();
    });
  };
  const relate = (data: FormData) => {
    if (!workspace || !draft) return;
    if (!workspace.page_witness) { setError("Mở một trang có chữ làm căn cứ trước khi đề xuất quan hệ."); return; }
    void run(async () => {
      await post(`${base}/edition-relations/decisions`, { expected_revision: 0, from_edition: workspace.edition_id,
        to_edition: data.get("target"), kind: data.get("kind"), effective: draft.effective, witness: workspace.page_witness,
        basis_note: data.get("note"), decision_state: "PROPOSED", confirmed_source_basis: false });
      setNotice("Đã gửi đề xuất quan hệ, cần một người khác đối chiếu căn cứ."); await load();
    });
  };
  const decide = (item: Workspace["relations"][number], data: FormData) => void run(async () => {
    const { from_edition, to_edition, kind, effective, witness, target_unit_ids } = item.relation;
    await post(`${base}/edition-relations/decisions`, { relation_id: item.relation_id, expected_revision: item.revision,
      from_edition, to_edition, kind, effective, witness, target_unit_ids, decision_state: data.get("verdict"), basis_note: data.get("note"), confirmed_source_basis: data.get("compared") === "on" });
    setNotice("Đã lưu kết luận về quan hệ; các kết luận cũ vẫn được giữ."); await load();
  });
  const resolve = () => void run(async () => {
    if (!workspace) return;
    const scope = Object.fromEntries(Object.entries(queryScope).map(([name, value]) => [name, value ? value.split(",").map(v => v.trim()) : []]));
    setResolution(await new ApiClient().post<Resolution>(`${base}/resolve-preview`, { family_ids: [workspace.source_id], at_day: queryDay, ...scope }));
  });
  const editionName = (id: string) => {
    if (id === workspace?.edition_id) return "Bản đang xem";
    const found = workspace?.related_editions.find(item => item.id === id);
    return found ? `Bản ghi nhận ngày ${fullDate(found.recorded_at)} (mã …${id.slice(-6)})` : `Bản có mã …${id.slice(-6)}`;
  };
  if (!open) return <button type="button" className="fluent-btn-secondary kb-tool" onClick={() => { setOpen(true); void run(() => load()); }}>Đối chiếu số hiệu, phạm vi và quan hệ văn bản</button>;
  const page = workspace?.page;
  return (
    <section aria-label="Số hiệu, phạm vi và quan hệ văn bản" className="kb-workspace" data-ask="switch">
      <div className="campus-panel-head"><h3>Số hiệu, phạm vi và quan hệ văn bản</h3><button type="button" className="campus-text-button" onClick={() => setOpen(false)}>Đóng</button></div>
      <p className="campus-note">Để “Chưa rõ” khi văn bản không ghi. Phần này tách riêng với việc duyệt nội dung và phát hành.</p>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      {workspace?.state === "UNMAPPED" && <p className="campus-alert" data-tone="warning">Tài liệu cũ này chưa có thông tin phiên bản. Đừng suy ra bản mới nhất từ ngày tải lên.</p>}
      {workspace && page && (
        <section className="kb-reading" aria-label="Đọc văn bản gốc">
          <Field label="Trang làm căn cứ"><select disabled={busy} value={page.page_index} onChange={event => void run(() => load(Number(event.target.value), false))}>
            {Array.from({ length: workspace.total_pages }, (_, index) => <option key={index} value={index}>Trang {index + 1}</option>)}</select></Field>
          <div tabIndex={0} role="group" aria-label="Nội dung trang"><p>{page.text || "Trang này không có chữ để dùng làm căn cứ."}</p></div>
          {draft && workspace.page_witness && <div className="campus-form-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => { setDraft({ ...draft, identity_basis: workspace.page_witness }); forget(); }}>Dùng làm căn cứ số hiệu</button>
            {draft.effective.from_day && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => { setDraft({ ...draft, effective: { ...draft.effective, basis: workspace.page_witness } }); forget(); }}>Dùng làm căn cứ hiệu lực</button>}
          </div>}
        </section>
      )}
      {draft && workspace && <>
        {workspace.expected_revision > 0 && <p className="campus-quote"><strong>Lần lưu gần nhất{workspace.recorded_at ? `, ${fullDate(workspace.recorded_at)}` : ""}:</strong> {workspace.basis_note}</p>}
        <CheckedForm label="Thông tin văn bản" title="Thông tin văn bản" submit="Lưu thông tin văn bản" busy={busy} onEdit={forget} onSubmit={save}>
          <Field label="Nơi ban hành"><input required data-min={2} value={draft.issuer} onChange={event => setDraft({ ...draft, issuer: event.target.value })} /></Field>
          <Field label="Số hiệu (không bắt buộc)"><input value={draft.document_number ?? ""} onChange={event => setDraft({ ...draft, document_number: event.target.value || null })} /></Field>
          <Field label="Ngày ban hành (nếu văn bản ghi)"><DateInput value={draft.issued_on ?? ""} onChange={event => setDraft({ ...draft, issued_on: event.target.value || null })} /></Field>
          {(Object.keys(axes) as (keyof typeof axes)[]).map(axis => { const value = draft.scope[axis]; return (
            <React.Fragment key={axis}>
              <Field label={`${axes[axis]} áp dụng`}><select value={value.kind} onChange={event => setDraft({ ...draft, scope: { ...draft.scope, [axis]: { kind: event.target.value, values: [] } } })}>
                <option value="UNKNOWN">Chưa rõ</option><option value="ALL">Tất cả, có căn cứ</option><option value="VALUES">Chỉ một số</option></select></Field>
              {value.kind === "VALUES" && <Field label={`${axes[axis]} cụ thể`} hint="Cách nhau bằng dấu phẩy."><input required value={value.values.join(",")} onChange={event => setDraft({ ...draft, scope: { ...draft.scope, [axis]: { ...value, values: event.target.value.split(",").map(v => v.trim()) } } })} /></Field>}
            </React.Fragment>); })}
          <Field label="Bắt đầu áp dụng"><DateInput value={draft.effective.from_day ?? ""} onChange={event => setDraft({ ...draft, effective: { ...draft.effective, from_day: event.target.value || null, basis: null, until_day: null, end_kind: "UNKNOWN" } })} /></Field>
          <Field label="Kết thúc áp dụng" hint={draft.effective.from_day ? undefined : "Chọn ngày bắt đầu trước."}><select value={draft.effective.end_kind} onChange={event => setDraft({ ...draft, effective: { ...draft.effective, end_kind: event.target.value as Interval["end_kind"], until_day: null } })}>
            <option value="UNKNOWN">Chưa rõ</option><option value="OPEN" disabled={!draft.effective.from_day}>Không ấn định, có căn cứ</option><option value="KNOWN" disabled={!draft.effective.from_day}>Có ngày kết thúc</option></select></Field>
          {draft.effective.end_kind === "KNOWN" && <Field label="Ngày hết áp dụng" hint="Văn bản không còn áp dụng từ ngày này."><DateInput required value={draft.effective.until_day ?? ""} onChange={event => setDraft({ ...draft, effective: { ...draft.effective, until_day: event.target.value || null } })} /></Field>}
          <dl className="campus-facts" data-wide>
            <div><dt>Căn cứ số hiệu</dt><dd>{draft.identity_basis ? <Quote text={draft.identity_basis.verbatim} /> : "Chưa chọn trang"}</dd></div>
            <div><dt>Căn cứ hiệu lực</dt><dd>{draft.effective.basis ? <Quote text={draft.effective.basis.verbatim} /> : draft.effective.from_day ? "Chưa chọn trang" : "Chọn ngày bắt đầu áp dụng trước"}</dd></div>
          </dl>
          <Field label="Mức đối chiếu" hint={workspace.can_verify ? undefined : "Bạn là người gửi hoặc người lưu lần trước nên cần người khác xác nhận."}><select value={draft.verification} onChange={event => setDraft({ ...draft, verification: event.target.value as Identity["verification"] })}>
            <option value="CANDIDATE">Đề xuất, chưa xác minh</option><option value="VERIFIED" disabled={!workspace.can_verify}>Đã đối chiếu độc lập</option></select></Field>
          <Field label="Vì sao bạn kết luận như vậy" wide><textarea rows={3} required data-min={10} data-need="Vì sao bạn kết luận như vậy (ít nhất 10 ký tự)" maxLength={2000} value={note} onChange={event => setNote(event.target.value)} /></Field>
          <label className="campus-check" data-wide><input type="checkbox" name="compared" required={draft.verification === "VERIFIED"} data-need="ô xác nhận đã đối chiếu" /><span>Tôi đã đối chiếu số hiệu, các ngày và phạm vi với văn bản gốc.</span></label>
        </CheckedForm>
        <details className="campus-more"><summary>Quan hệ với bản khác của cùng văn bản{workspace.relations.length > 0 ? ` (${workspace.relations.length})` : ""}</summary>
          {workspace.relations.length > 0 && <ul className="campus-entries">{workspace.relations.map(item => {
            const own = item.created_by === actorId || workspace.related_editions.some(edition => [item.relation.from_edition, item.relation.to_edition].includes(edition.id) && edition.created_by === actorId);
            return (
              <li key={item.relation_id} className="campus-entry">
                <div className="campus-entry-what"><strong>{RELATION_KINDS[item.relation.kind] ?? item.relation.kind}</strong><span>{editionName(item.relation.from_edition)} và {editionName(item.relation.to_edition)}</span><small>{item.basis_note}</small></div>
                <span className="campus-pill" data-tone={item.decision_state === "VERIFIED" ? "success" : item.decision_state === "REJECTED" ? "danger" : "warning"}>{knowledgeStateLabel(item.decision_state)}</span>
                <div className="campus-entry-form"><Quote text={item.relation.witness.verbatim} />
                  {own ? <p className="campus-note">Cần một người khác đối chiếu quan hệ này.</p> : (
                    <CheckedForm label="Kết luận về quan hệ" submit="Lưu kết luận" busy={busy} onEdit={forget} onSubmit={data => decide(item, data)}>
                      <Field label="Kết luận"><select name="verdict"><option value="REJECTED">Từ chối</option><option value="VERIFIED">Đúng, đã đối chiếu độc lập</option></select></Field>
                      <Field label="Bạn đã đối chiếu những gì" wide><textarea name="note" rows={2} required data-min={10} data-need="Bạn đã đối chiếu những gì (ít nhất 10 ký tự)" maxLength={2000} /></Field>
                      <label className="campus-check" data-wide><input type="checkbox" name="compared" required data-need="ô xác nhận đã đối chiếu" /><span>Tôi đã mở đúng văn bản và đối chiếu căn cứ.</span></label>
                    </CheckedForm>)}</div>
              </li>); })}</ul>}
          {workspace.related_editions.some(item => item.id !== workspace.edition_id) ? (
            <CheckedForm label="Đề xuất quan hệ" title="Đề xuất quan hệ mới" submit="Gửi đề xuất" busy={busy} onEdit={forget} onSubmit={relate}
              note="Căn cứ là trang đang mở ở trên và khoảng hiệu lực đã khai.">
              <Field label="Loại quan hệ"><select name="kind">{Object.entries(RELATION_KINDS).map(([value, words]) => <option key={value} value={value}>{words}</option>)}</select></Field>
              <Field label="Với bản"><select name="target" required><option value="">Chọn một bản</option>{workspace.related_editions.filter(item => item.id !== workspace.edition_id).map(item => <option key={item.id} value={item.id}>{editionName(item.id)}</option>)}</select></Field>
              <Field label="Văn bản nói gì về quan hệ này" wide><textarea name="note" rows={2} required data-min={10} data-need="Văn bản nói gì về quan hệ này (ít nhất 10 ký tự)" maxLength={2000} /></Field>
            </CheckedForm>
          ) : <p className="campus-note">Chưa có bản nào khác của văn bản này để đối chiếu.</p>}
        </details>
        <details className="campus-more"><summary>Thử xem hệ thống chọn bản nào</summary>
          <CheckedForm label="Thử xem hệ thống chọn bản nào" submit="Xem kết quả" busy={busy} onSubmit={resolve} note="Để trống mục bạn chưa biết. Đây chỉ là xem thử, không thay đổi bản trợ lý đang dùng.">
            <Field label="Áp dụng vào ngày"><DateInput required value={queryDay} onChange={event => setQueryDay(event.target.value)} /></Field>
            {(Object.keys(axes) as (keyof typeof axes)[]).map(name => <Field key={name} label={axes[name]}><input value={queryScope[name]} onChange={event => setQueryScope({ ...queryScope, [name]: event.target.value })} /></Field>)}
          </CheckedForm>
          {resolution && <div role="status" aria-label="Kết quả chọn bản" className="campus-alert" data-tone={resolution.state === "RESOLVED" ? "success" : "warning"}><div>
            <p><strong>{resolution.state === "RESOLVED" ? "Có bản phù hợp" : resolution.state === "NEEDS_INFORMATION" ? "Cần thêm thông tin hoặc xác minh" : "Chưa có bản nào áp dụng"}</strong></p>
            {resolution.segments.map((segment, index) => <ul key={index}>
              {Object.values(segment.scope).some(Boolean) && <li>{Object.entries(segment.scope).filter(([, value]) => value).map(([name, value]) => `${axes[name as keyof typeof axes]} ${value}`).join(", ")}</li>}
              {segment.selected.map(item => <li key={item.edition_id}>Chọn: {editionName(item.edition_id)}</li>)}
              {[...segment.issues, ...segment.excluded].map((item, i) => <li key={i}>{names[item.reason] ?? item.reason}{"fields" in item && item.fields?.length ? `: ${item.fields.join(", ")}` : ""}</li>)}
            </ul>)}</div></div>}
        </details>
      </>}
      {workspace && <button type="button" className="campus-text-button" disabled={busy} onClick={() => void run(() => load())}>Tải lại thông tin đã lưu</button>}
    </section>
  );
}

function Quote({ text }: { text: string }) {
  return <blockquote className="kb-quote">{text}</blockquote>;
}
