"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { FileCheck2, Scale } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { CheckedForm, Field } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { Forbidden } from "@/components/Forbidden";
import { useT } from "@/lib/i18n";
import { useSaveOver } from "@/lib/one-key";
import { roleGate, shellAllows, useShellActor } from "@/lib/shell-actor";
import { clock, fullDate, whenIn, whenText } from "@/lib/vn-date";
import { policyRulesApi, type DraftView, type Preview, type Review, type RuleList, type RuleSource, type RuleView, type RuleStatus } from "../../lib/policy-rules-api";

const STATUS: Record<RuleStatus, { text: string; tone: string }> = {
  PUBLISHED: { text: "Đang áp dụng", tone: "success" }, STALE: { text: "Cần rà lại", tone: "warning" }, RETIRED: { text: "Đã ngừng", tone: "neutral" },
};
const VERDICT: Record<Review["verdict"], string> = { approved: "Duyệt", rejected: "Từ chối", needs_source: "Cần thêm nguồn" };
// The codes of domain/policy_rules/rule.py, in words for the person who writes the rule.
const ISSUES: Record<string, string> = {
  BAD_RULE_ID: "Mã luật chưa đúng dạng", BAD_TOPIC: "Chủ đề không có trong danh sách", BAD_CONCLUSION: "Phần kết luận chưa đúng", CONCLUSION_SOURCE_MISSING: "Kết luận chưa có đoạn căn cứ",
  MISSING_WHEN: "Chưa có điều kiện áp dụng", BAD_OR_DUPLICATE_NODE_ID: "Mã điều kiện sai hoặc trùng", TOO_DEEP: "Điều kiện lồng nhau quá nhiều tầng", BAD_NODE_KIND: "Loại điều kiện không hợp lệ",
  EMPTY_GROUP: "Có nhóm điều kiện để trống", UNKNOWN_VARIABLE: "Điều kiện dùng thông tin hệ thống không biết", BAD_OPERATOR: "Phép so sánh không hợp lệ", BAD_VALUE: "Giá trị so sánh không hợp lệ",
  BAD_OPERATOR_FOR_TYPE: "Phép so sánh không hợp với loại giá trị", ENUM_VALUE_UNKNOWN: "Giá trị không có trong danh sách", UNIT_MISMATCH: "Sai đơn vị tính", PREDICATE_SOURCE_MISSING: "Điều kiện chưa có đoạn căn cứ",
  TOO_MANY_PREDICATES: "Quá nhiều điều kiện", NO_PREDICATES: "Chưa có điều kiện nào", BAD_EXCEPTION: "Trường hợp ngoại lệ chưa đúng", MISSING_AUDIENCES: "Chưa ghi luật áp dụng cho ai",
  UNIT_NOT_FOUND: "Không tìm thấy đoạn quy chế được trích", QUOTE_NOT_VERBATIM: "Đoạn trích không khớp nguyên văn quy chế", VALUE_NOT_IN_QUOTE: "Con số không có trong đoạn trích",
  SCOPE_SOURCE_INVALID: "Phạm vi khóa chưa có đoạn căn cứ",
};
type RuleBody = { conclusion?: { label?: string } };

function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "Không thực hiện được. Hãy thử lại.";
}

const pretty = (json: string) => { try { return JSON.stringify(JSON.parse(json), null, 2); } catch { return json; } };

function issueText(issue: unknown): string {
  if (typeof issue === "string") return ISSUES[issue] ?? issue;
  const { code, target, detail } = issue as { code?: string; target?: string | null; detail?: string };
  return `${ISSUES[code ?? ""] ?? "Cần kiểm tra lại"}${target ? ` (ở ${target === "conclusion" ? "phần kết luận" : target === "cohorts" ? "phạm vi khóa" : `điều kiện ${target}`})` : ""}${detail ? `. ${detail}` : ""}`;
}

/** Confirm step shared by publish and retire: the change is shown first, nothing happens until the button is pressed. */
function ConfirmChange({ preview, name, onDone, onCancel }: { preview: Preview; name: string; onDone: () => void; onCancel: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const change = preview.change;
  const retire = !!change.retire;
  return (
    <AccessibleDialog open onClose={onCancel} preventClose={busy} labelledBy="policy-change-title" className="campus-sheet confirm-card">
      <h2 id="policy-change-title">{retire ? "Ngừng áp dụng luật này?" : "Công bố luật này?"}</h2>
      <p className="confirm-text">{retire ? "Công cụ kiểm tra điều kiện sẽ không dùng luật này nữa." : "Sinh viên dùng công cụ kiểm tra điều kiện sẽ thấy kết quả theo luật này."}</p>
      <dl className="campus-facts confirm-facts">
        <div><dt>Luật</dt><dd>{name}</dd></div>
        <div><dt>Phiên bản</dt><dd>{String(change.version)}{change.supersedes_version ? `, thay phiên bản ${String(change.supersedes_version)}` : ""}</dd></div>
        {typeof change.vectors === "number" && <div><dt>Đã thử</dt><dd>{change.vectors} trường hợp đều đúng</dd></div>}
        <div><dt>Cần trả lời trước</dt><dd>{clock(preview.expires_at)}, {fullDate(preview.expires_at)}</dd></div>
      </dl>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      <div className="campus-sheet-foot">
        <button className="fluent-btn-secondary" type="button" disabled={busy} onClick={onCancel}>Quay lại</button>
        <button className={retire ? "btn-danger" : "fluent-btn-primary"} type="button" disabled={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { await policyRulesApi.confirm(preview); onDone(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
        }}>{retire ? "Ngừng áp dụng" : "Công bố"}</button>
      </div>
    </AccessibleDialog>
  );
}

/** The words of the regulation a rule rests on: what a reviewer compares, and where the text has changed since. */
function Quotes({ sources }: { sources: RuleSource[] }) {
  if (sources.length === 0) return null;
  return (
    <ul aria-label="Căn cứ nguyên văn" className="kb-quotes">{sources.map((s, i) => (
      <li key={i}>
        <blockquote className="kb-quote">{s.quote}</blockquote>
        <small>{s.target === "conclusion" ? "Căn cứ của kết luận" : s.target === "cohorts" ? "Phạm vi khóa" : `Điều kiện ${s.target}`}, {s.path.replace(/\s*>\s*/g, ", ")}</small>
        {!s.verbatim && <div className="campus-alert" data-tone="warning"><div><strong>{s.now ? "Đoạn này không còn đúng nguyên văn. Quy chế hiện ghi:" : "Đoạn này không còn trong bản quy chế đang dùng."}</strong>{s.now && <p>{s.now}</p>}</div></div>}
      </li>))}</ul>
  );
}

function DraftPanel({ draftId, name, onChanged }: { draftId: string; name: string; onChanged: () => void }) {
  const t = useT();
  const [draft, setDraft] = useState<DraftView | null>(null);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [verdict, setVerdict] = useState<Review["verdict"]>("approved");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const confirm = useConfirm();
  const saveOver = useSaveOver<{ row_version: number }>();
  const typed = useRef(""), base = useRef({ text: "", version: 0 }); // what stands in the box, and the saved text it started from
  const put = (value: string) => { typed.current = value; setText(value); };

  const load = useCallback(async () => {
    try {
      const value = await policyRulesApi.draft(draftId), saved = JSON.stringify(value.body, null, 2);
      setDraft(value); setError(null);
      // Words that are not saved yet stay in the box, over the version they started from.
      if (typed.current === base.current.text || pretty(typed.current) === saved) { base.current = { text: saved, version: value.row_version }; put(saved); }
    } catch (e) { setError(message(e)); }
  }, [draftId]);
  useEffect(() => { void load(); }, [load]);

  async function run(action: () => Promise<unknown>, done: string) {
    setError(null); setStatus(null); setBusy(true);
    try { await action(); setStatus(done); await load(); onChanged(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }

  if (!draft) return <AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang tải bản nháp…" onRetry={() => void load()} />;
  const ready = draft.issues.length === 0 && draft.mismatches.length === 0, unsaved = text !== base.current.text;
  const discard = async () => {
    if (!await confirm({ title: "Bỏ bản nháp này?", description: <p>Bản nháp <strong>{name}</strong> sẽ rời danh sách chờ duyệt. Luật đang áp dụng không thay đổi.</p>, confirmLabel: "Bỏ bản nháp", destructive: true })) return;
    setError(null); setBusy(true);
    try { await policyRulesApi.discardDraft(draft.id); onChanged(); } catch (e) { setError(message(e)); setBusy(false); }
  };
  return (
    <section aria-label={`Bản nháp ${name}`} className="kb-rule">
      {draft.issues.length > 0
        ? <div role="status" className="campus-alert" data-tone="danger"><div><strong>Còn {draft.issues.length} chỗ phải sửa trước khi duyệt</strong><ul>{draft.issues.map((issue, i) => <li key={i}>{issueText(issue)}</li>)}</ul></div></div>
        : <p role="status" className="campus-alert" data-tone={ready ? "success" : "warning"}>{ready ? `Đã khớp nguyên văn quy chế, ${draft.vector_count} trường hợp thử đều đúng.` : `Đã khớp nguyên văn quy chế, nhưng ${draft.mismatches.length} trong ${draft.vector_count} trường hợp thử cho kết quả lệch.`}</p>}
      {unsaved && <p className="campus-note">Kết quả trên là của bản đã lưu, chưa tính phần bạn đang sửa bên dưới.</p>}
      {typeof draft.body.description === "string" && draft.body.description && <p><strong>Lời giải thích người dùng sẽ đọc:</strong> {draft.body.description}</p>}
      <Quotes sources={draft.sources} />
      {draft.reviews.length > 0 && <ul className="campus-lines" aria-label="Các lần duyệt">{draft.reviews.map((r, i) => <li key={i}><strong>{r.note}</strong><span>{whenText(r.at, t)}{r.current ? "" : ", về bản trước khi sửa"}</span><span className="campus-pill" data-tone={r.verdict === "approved" ? "success" : r.verdict === "rejected" ? "danger" : "warning"}>{VERDICT[r.verdict]}</span></li>)}</ul>}
      {!draft.can_review ? <p className="campus-note">{draft.can_publish ? "Bạn đã soạn hoặc sửa bản nháp này, nên cần người khác duyệt." : "Bản nháp đang chờ quản trị tri thức duyệt."}</p> : <CheckedForm label="Kết luận của người duyệt" title="Kết luận của người duyệt" submit="Lưu kết luận" busy={busy} onSubmit={() => void run(() => policyRulesApi.review(draft.id, verdict, note.trim()).then(() => setNote("")), "Đã lưu kết luận.")}>
        <div className="campus-options" data-wide role="group" aria-label="Kết luận">{(Object.keys(VERDICT) as Review["verdict"][]).map(v => (
          <label key={v}><input type="radio" name={`verdict-${draft.id}`} checked={verdict === v} onChange={() => setVerdict(v)} />{VERDICT[v]}</label>))}</div>
        <Field label="Bạn đã đối chiếu những gì" wide><textarea rows={2} required data-min={8} data-need="Bạn đã đối chiếu những gì (ít nhất 8 ký tự)" value={note} onChange={e => setNote(e.target.value)} /></Field>
      </CheckedForm>}
      <div className="campus-form-foot">
        {draft.can_publish && <button className={ready && draft.approved ? "fluent-btn-primary" : "fluent-btn-secondary"} type="button" disabled={busy || !draft.approved} onClick={() => void leaveBy(async () => { setError(null); setStatus(null); try { setPreview(await policyRulesApi.publishPreview(draft.id)); } catch (e) { setError(message(e)); } }, "switch")}>Công bố luật</button>}
        <button className="campus-text-button" type="button" disabled={busy} onClick={() => void run(() => policyRulesApi.validate(draft.id), unsaved ? "Đã kiểm tra lại bản đã lưu. Phần bạn đang sửa chưa lưu nên chưa được kiểm." : "Đã kiểm tra lại.")}>Kiểm tra lại</button>
        <button className="campus-text-button" data-tone="danger" type="button" disabled={busy} onClick={() => void discard()}>Bỏ bản nháp</button>
      </div>
      {preview && <ConfirmChange preview={preview} name={name} onCancel={() => setPreview(null)} onDone={() => { setPreview(null); setStatus("Đã công bố."); onChanged(); }} />}
      {status && <p role="status" className="campus-alert" data-tone="success">{status}</p>}
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      <details className="campus-more"><summary>Sửa nội dung luật</summary>
        <CheckedForm label="Sửa nội dung luật" submit="Lưu bản nháp" busy={busy} note="Nội dung được viết theo cấu trúc JSON. Sau khi lưu, hệ thống kiểm tra lại từ đầu và bản nháp cần được duyệt lại."
          onSubmit={() => {
            let body: Record<string, unknown>;
            try { body = JSON.parse(text); } catch { setStatus(null); setError("Nội dung không phải JSON hợp lệ."); return; }
            void run(async () => {
              const row = await saveOver(draft.id, body, before => policyRulesApi.updateDraft(draft.id, body, before?.row_version ?? base.current.version));
              base.current = { text, version: row.row_version }; // what is typed from here on starts from this one, also when it cannot be read again now
            }, "Đã lưu bản nháp.");
          }}>
          <Field label="Nội dung luật (JSON)" wide><textarea className="kb-code" value={text} rows={14} spellCheck={false} onChange={e => put(e.target.value)} /></Field>
        </CheckedForm></details>
    </section>
  );
}

function RulePanel({ ruleId, onChanged, onDraft }: { ruleId: string; onChanged: () => void; onDraft: (draftId: string) => void }) {
  const canReview = shellAllows(useShellActor(), REVIEW_ROLES) !== false;
  const [busy, setBusy] = useState(false);
  const [rule, setRule] = useState<RuleView | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => { try { setRule(await policyRulesApi.rule(ruleId)); setError(null); } catch (e) { setError(message(e)); } }, [ruleId]);
  useEffect(() => { void load(); }, [load]);
  if (!rule) return <AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang tải luật…" onRetry={() => void load()} />;
  const body = rule.current.body as RuleBody;
  const name = body.conclusion?.label ?? rule.rule_id;
  // The rule in force stays as it is until the new draft is approved and published.
  const revise = async () => {
    setError(null); setBusy(true);
    try { onDraft((await policyRulesApi.createDraft(rule.current.body)).id); } catch (e) { setError(message(e)); setBusy(false); }
  };
  return (
    <section aria-label={`Luật ${name}`} className="kb-rule">
      <Quotes sources={rule.sources} />
      <ul className="campus-lines" aria-label="Các phiên bản">{rule.versions.map(v => <li key={v.version}><strong>Phiên bản {v.version}</strong>{v.published_at && <span>Công bố {fullDate(v.published_at)}</span>}<span className="campus-pill" data-tone={STATUS[v.status].tone}>{STATUS[v.status].text}</span></li>)}</ul>
      <div className="campus-form-foot">
        <button className={rule.current.status === "STALE" ? "fluent-btn-primary" : "fluent-btn-secondary"} type="button" disabled={busy} onClick={() => void revise()}>Soạn bản sửa</button>
        {rule.current.status !== "RETIRED" && canReview && <button className="fluent-btn-secondary" type="button" disabled={busy} onClick={async () => { setError(null); try { setPreview(await policyRulesApi.retirePreview(rule.rule_id)); } catch (e) { setError(message(e)); } }}>Ngừng áp dụng</button>}
      </div>
      {preview && <ConfirmChange preview={preview} name={name} onCancel={() => setPreview(null)} onDone={() => { setPreview(null); void load(); onChanged(); }} />}
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      <p className="campus-note">Mã luật: {rule.rule_id}</p>
    </section>
  );
}

/** The server's AUTHOR_ROLES (application/policy_rules/service.py): who may list, read and draft rules. */
const AUTHOR_ROLES = ["KNOWLEDGE_ADMIN", "KNOWLEDGE_CONTRIBUTOR", "SYSTEM_ADMIN"];
const REVIEW_ROLES = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"];

/** Rules authored from the regulation: what applies now, drafts waiting for review, and publish/retire with a confirm step. */
export function PolicyRulesAdmin() {
  const t = useT();
  const [list, setList] = useState<RuleList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<{ kind: "draft" | "rule"; id: string } | null>(null);
  const load = useCallback(async () => { try { setList(await policyRulesApi.list()); setError(null); } catch (e) { setError(message(e)); } }, []);
  const gate = roleGate(useShellActor(), AUTHOR_ROLES);
  useEffect(() => { if (gate === "call") void load(); }, [gate, load]);
  if (gate === "deny") return <Forbidden who="quản trị tri thức" />;
  if (!list) return <div className="campus-panel"><AsyncState status={error ? "error" : "loading"} errorMessage={error ?? undefined} loadingMessage="Đang tải danh sách luật…" onRetry={() => void load()} /></div>;
  const toggle = (kind: "draft" | "rule", id: string) => open?.kind === kind && open.id === id ? setOpen(null) : void leaveBy(() => setOpen({ kind, id }));
  const nameOf = (d: RuleList["drafts"][number]) => d.label || (list.rules.find(r => r.rule_id === d.rule_id)?.label ?? d.rule_id);
  const openDraft = (id: string) => { setOpen({ kind: "draft", id }); void load(); };
  return (
    <>
      {list.stale > 0 && <p role="status" className="campus-alert" data-tone="warning">{list.stale} luật cần rà lại vì đoạn quy chế được trích đã thay đổi.</p>}
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {list.drafts.length > 0 && (
        <section aria-label="Bản nháp chờ duyệt" className="campus-panel">
          <div className="campus-panel-head"><h2>Bản nháp chờ duyệt</h2><span className="campus-pill" data-tone="warning">{list.drafts.length}</span></div>
          <ul className="campus-entries kb-drafts">{list.drafts.map(d => {
            const shown = open?.kind === "draft" && open.id === d.id;
            return (
              <li key={d.id} className="campus-entry">
                <div className="campus-entry-what"><strong>{nameOf(d)}</strong><span>{d.origin === "MODEL_CANDIDATE" ? "Trợ lý AI soạn từ quy chế" : "Cán bộ soạn"}, cập nhật {whenIn(d.updated_at, t)}</span></div>
                {d.approved && <span className="campus-pill" data-tone="success">Đã duyệt, chờ công bố</span>}
                <div className="campus-entry-actions"><button className={shown ? "fluent-btn-secondary" : "fluent-btn-primary"} type="button" aria-expanded={shown} onClick={() => toggle("draft", d.id)}>{shown ? "Đóng" : "Mở để duyệt"}</button></div>
                {shown && <div className="campus-entry-form"><DraftPanel draftId={d.id} name={nameOf(d)} onChanged={() => void load()} /></div>}
              </li>); })}</ul>
        </section>
      )}
      <section aria-label="Luật đang có" className="campus-panel">
        <h2>Các luật đang có</h2>
        {list.rules.length === 0 ? <div className="campus-empty-state"><Scale aria-hidden="true" /><h2>Chưa có luật nào được công bố</h2><p>Luật được soạn từ quy chế đã phát hành, qua người duyệt rồi mới dùng trong công cụ kiểm tra điều kiện.</p></div> : (
          <ul className="campus-entries">{list.rules.map(r => {
            const shown = open?.kind === "rule" && open.id === r.rule_id;
            return (
              <li key={r.rule_id} className="campus-entry" data-muted={r.status === "RETIRED" || undefined}>
                <div className="campus-entry-what"><strong>{r.label}</strong><span>Phiên bản {r.version}{r.published_at ? `, công bố ${fullDate(r.published_at)}` : ""}</span></div>
                <span className="campus-pill" data-tone={STATUS[r.status].tone}>{STATUS[r.status].text}</span>
                <div className="campus-entry-actions"><button className="fluent-btn-secondary" type="button" aria-expanded={shown} onClick={() => toggle("rule", r.rule_id)}>{shown ? "Đóng" : "Xem"}<span className="sr-only"> {r.label}</span></button></div>
                {shown && <div className="campus-entry-form"><RulePanel ruleId={r.rule_id} onChanged={() => void load()} onDraft={openDraft} /></div>}
              </li>); })}</ul>
        )}
      </section>
      {list.drafts.length === 0 && <p className="campus-note kb-quiet"><FileCheck2 size={18} aria-hidden="true" />Không có bản nháp nào chờ duyệt.</p>}
    </>
  );
}
