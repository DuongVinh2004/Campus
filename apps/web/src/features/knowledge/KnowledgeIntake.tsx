"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useCallback, useRef, useState } from "react";
import { FileText } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { CheckedForm, Field, FilePick } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import { usePolling } from "@/lib/use-polling";
import { whenIn } from "@/lib/vn-date";
import { IntakeEvidence, type EvidenceView, type OcrView } from "./IntakeEvidence";
import { usePreviewImages } from "./use-preview-images";

type DuplicateCandidate = { version_id: string; source_id: string; title: string; canonical_uri: string };
export type Intake = {
  id: string; filename: string; state: string; stage: string; progress: number; revision: number;
  job_id: string; original_sha256: string; observed_at: string; version_id: string | null;
  can_refresh_url?: boolean;
  hints: { title_hint?: string; source_uri?: string };
  issues: Array<{ id: string; code: string; fields: string[]; evidence: {
    title_candidate?: string; candidate_is_verified?: boolean; extraction_issues?: Array<{ page: number; code: string }>;
    preview_pages?: number[];
    generation?: number; policy_generation?: number; duplicate_candidates?: DuplicateCandidate[];
    evidence_unit_count?: number;
    ocr_pages?: number[]; ocr_pending_pages?: number[];
  } }>;
};
type Way = "file" | "url" | "full";
/** The form open under one intake. */
type Opened = { intake: string } & ({ kind: "metadata" | "separate" } | { kind: "link"; candidate: DuplicateCandidate; generation: number; policy: number });

const base = "/v1/knowledge/platform/intakes";
const SHOWN = 8;
const WAYS: { key: Way; label: string }[] = [
  { key: "file", label: "Tải tệp, bổ sung thông tin sau" }, { key: "url", label: "Lấy từ trang web của trường" }, { key: "full", label: "Tải tệp kèm đủ thông tin" },
];
const STATES: Record<string, { text: string; tone: string }> = {
  QUEUED: { text: "Đang chờ xử lý", tone: "info" }, RUNNING: { text: "Đang xử lý", tone: "info" }, RETRY_WAIT: { text: "Đang chờ thử lại", tone: "warning" },
  NEEDS_INFORMATION: { text: "Cần bổ sung thông tin", tone: "warning" }, SUCCEEDED: { text: "Đã chuyển sang đối chiếu", tone: "success" },
  FAILED: { text: "Xử lý gặp lỗi", tone: "danger" }, CANCELLED: { text: "Đã hủy", tone: "neutral" },
};
const RANK = ["NEEDS_INFORMATION", "FAILED", "RUNNING", "RETRY_WAIT", "QUEUED"];

function stateOf(item: Intake): { text: string; tone: string } {
  if (item.stage === "LINKED_EXISTING") return { text: "Dùng lại tài liệu đã có", tone: "success" };
  if (item.state === "NEEDS_INFORMATION" && item.stage === "DUPLICATE_REVIEW") return { text: "Trùng với tài liệu đã có", tone: "warning" };
  const state = STATES[item.state] ?? { text: item.state, tone: "neutral" };
  return ["RUNNING", "RETRY_WAIT"].includes(item.state) ? { ...state, text: `${state.text} ${item.progress}%` } : state;
}

async function request(path: string, init: RequestInit = {}) {
  const response = await fetch(path, { ...init, credentials: "include", cache: "no-store",
    headers: init.headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : typeof body.detail === "string" ? body.detail : `Không thể tiếp nhận tài liệu (${response.status}).`);
  }
  return response;
}
const send = (path: string, key: string, body: unknown) => request(path, { method: "POST",
  headers: { "Content-Type": "application/json", "Idempotency-Key": key }, body: JSON.stringify(body) });

/** Three ways to bring a document in (one at a time), then every document received with the one thing it needs next. */
export function KnowledgeIntake({ onResolved, fullForm }: { onResolved: (version: string) => void; fullForm?: React.ReactNode }) {
  const t = useT();
  const [items, setItems] = useState<Intake[]>([]);
  // null until the first answer; false when the server that answered has no such list.
  const [available, setAvailable] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [way, setWay] = useState<Way>("file");
  const [draftFile, setDraftFile] = useState<File | null>(null);
  const [draftUri, setDraftUri] = useState("");
  const [fetchUrl, setFetchUrl] = useState("");
  const [opened, setOpened] = useState<Opened | null>(null);
  const [limit, setLimit] = useState(SHOWN);
  const { images: previewImages, cacheImage } = usePreviewImages();
  const [evidence, setEvidence] = useState<{ intake: string; result: EvidenceView } | null>(null);
  const [ocr, setOcr] = useState<Record<string, OcrView>>({});
  const requestKey = useRef<string | null>(null);
  const urlKey = useRef<string | null>(null);
  const formKey = useRef<string | null>(null);
  const recheckKeys = useRef<Record<string, string>>({});
  const refreshKeys = useRef<Record<string, string>>({});
  const load = useCallback(async () => {
    const response = await request(base);
    const body = await response.json();
    // A prior local server can still serve the rest of the administration UI.
    if (Array.isArray(body.items)) setItems(body.items);
    setAvailable(Array.isArray(body.items));
  }, []);
  usePolling(async () => { try { await load(); setLoadError(""); } catch (e) { setLoadError((e as Error).message); } }, 4000, [load]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const open = (next: Opened | null) => { setOpened(next); formKey.current = null; };
  const forget = () => { formKey.current = null; };

  const accept = () => void run(async () => {
    if (!draftFile?.size) throw new Error("Chọn tệp PDF hoặc TXT có nội dung.");
    const payload = new FormData(); payload.append("file", draftFile);
    payload.append("metadata", JSON.stringify({ source_uri: draftUri || null }));
    requestKey.current ||= crypto.randomUUID();
    await (await request(base, { method: "POST", body: payload, headers: { "Idempotency-Key": requestKey.current } })).json();
    setNotice("Đã nhận tài liệu. Bạn có thể đóng trang và quay lại theo dõi; tài liệu chưa được phát hành.");
    setDraftFile(null); setDraftUri(""); requestKey.current = null; await load();
  });

  const acceptUrl = () => void run(async () => {
    urlKey.current ||= crypto.randomUUID();
    await (await send("/v1/knowledge/platform/url-intakes", urlKey.current, { url: fetchUrl })).json();
    setNotice("Đã nhận địa chỉ, hệ thống đang tải tài liệu về. Nếu không tải được, tài liệu đang dùng vẫn giữ nguyên.");
    setFetchUrl(""); urlKey.current = null; await load();
  });

  const resolve = (item: Intake, data: FormData) => void run(async () => {
    formKey.current ||= crypto.randomUUID();
    const result = await (await send(`${base}/${item.id}/metadata`, formKey.current, { expected_revision: item.revision, metadata: {
      title: data.get("title"), owner_unit: data.get("owner_unit"), canonical_uri: data.get("canonical_uri"),
      campus: "HUCE", faculties: ["FIT"], programs: String(data.get("programs")).split(",").map(p => p.trim()).filter(Boolean),
      audiences: ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"], effective_from: null, effective_until: null,
    } })).json();
    open(null);
    setNotice("Đã bổ sung thông tin. Bước tiếp theo là đối chiếu nội dung và ngày hiệu lực, rồi duyệt.");
    onResolved(result.version_id); await load();
  });

  const linkExisting = (item: Intake, choice: Extract<Opened, { kind: "link" }>, data: FormData) => void run(async () => {
    formKey.current ||= crypto.randomUUID();
    const result = await (await send(`${base}/${item.id}/link-existing`, formKey.current, { expected_revision: item.revision, expected_generation: choice.generation,
      expected_policy_generation: choice.policy, version_id: choice.candidate.version_id,
      source_uri: choice.candidate.canonical_uri, basis: data.get("basis"), confirmed_same_source: data.get("same_source") === "on" })).json();
    open(null);
    setNotice("Đã ghi nhận và dùng lại tài liệu đã có. Phiên bản, ngày hiệu lực và bản phát hành giữ nguyên.");
    onResolved(result.version_id); await load();
  });

  const keepSeparate = (item: Intake, data: FormData) => void run(async () => {
    formKey.current ||= crypto.randomUUID();
    await send(`${base}/${item.id}/keep-separate`, formKey.current, { expected_revision: item.revision, reason: data.get("reason") });
    open(null); setNotice("Đã giữ thành nguồn riêng, hệ thống xử lý tiếp."); await load();
  });

  const refreshUrl = (item: Intake) => void run(async () => {
    refreshKeys.current[item.id] ||= crypto.randomUUID();
    await send(`${base}/${item.id}/url-refresh`, refreshKeys.current[item.id], { expected_original_sha256: item.original_sha256 });
    delete refreshKeys.current[item.id];
    setNotice("Đã xếp lịch xem lại trang gốc một lần. Hồ sơ cũ giữ nguyên; nếu trang có thay đổi, bạn sẽ thấy một hồ sơ mới để đối chiếu."); await load();
  });
  const recheck = (item: Intake) => void run(async () => {
    recheckKeys.current[item.id] ||= crypto.randomUUID();
    await send(`${base}/${item.id}/recheck`, recheckKeys.current[item.id], { expected_revision: item.revision, expected_original_sha256: item.original_sha256 });
    delete recheckKeys.current[item.id]; setNotice("Đã yêu cầu kiểm lại từ phần đã làm; số lần thử còn lại không đổi."); await load();
  });
  const retry = (item: Intake) => void run(async () => { await request(`/v1/knowledge/platform/jobs/${item.job_id}/retry`, { method: "POST" }); await load(); });

  const viewEvidence = (intake: string, offset = 0) => void run(async () => {
    setEvidence({ intake, result: await (await request(`${base}/${intake}/evidence?offset=${offset}&limit=20`)).json() });
  });
  const viewOcr = (intake: string, page: number, offset = 0) => void run(async () => {
    const result: OcrView = await (await request(`${base}/${intake}/pages/${page}/ocr?offset=${offset}&limit=20`)).json();
    setOcr(views => ({ ...views, [`${intake}:${page}`]: result }));
  });
  const viewImage = (intake: string, page: number) => void run(async () => {
    cacheImage(`${intake}:${page}`, await (await request(`${base}/${intake}/pages/${page}/preview`)).blob());
  });

  const rank = (item: Intake) => { const at = RANK.indexOf(item.state); return at < 0 ? RANK.length : at; };
  const rows = [...items].sort((a, b) => rank(a) - rank(b) || b.observed_at.localeCompare(a.observed_at));
  const message = error || loadError;

  return (
    <div className="kb-intake">
      <section className="campus-panel" aria-label="Tiếp nhận tài liệu">
        <h2>Tiếp nhận tài liệu</h2>
        <fieldset className="campus-field"><legend>Bạn có gì trong tay?</legend>
          <div className="campus-options">{WAYS.filter(item => item.key !== "full" || fullForm).map(item => (
            <label key={item.key}><input type="radio" name="intake-way" checked={way === item.key} onChange={() => setWay(item.key)} />{item.label}</label>
          ))}</div></fieldset>
        {available === false && way !== "full" && <p className="campus-alert" data-tone="warning">Phần xử lý nền chưa sẵn sàng nên chưa nhận tài liệu theo cách này được.</p>}
        <div hidden={way !== "file"}>
          <CheckedForm label="Tải tệp, bổ sung thông tin sau" submit="Gửi tài liệu" busy={busy || !available} onEdit={() => { requestKey.current = null; }} onSubmit={accept}
            note="Hệ thống xử lý nền và giữ tiến độ khi bạn rời trang. Ngày tải lên không được dùng làm ngày hiệu lực.">
            <FilePick label="Tệp PDF hoặc TXT để tiếp nhận" name="draft_file" accept=".pdf,.txt" hint="Tệp chữ dùng bảng mã UTF-8." required file={draftFile} onFile={setDraftFile} />
            <Field label="Địa chỉ trang gốc (không bắt buộc)" wide><input type="url" name="draft_uri" pattern="https://.*" placeholder="https://…" data-need="Địa chỉ trang gốc (bắt đầu bằng https://)" value={draftUri} onChange={event => setDraftUri(event.target.value)} /></Field>
          </CheckedForm>
        </div>
        <div hidden={way !== "url"}>
          <CheckedForm label="Lấy từ trang web của trường" submit="Tải về" busy={busy || !available} onEdit={() => { urlKey.current = null; }} onSubmit={acceptUrl}
            note="Nhận tệp PDF hoặc TXT đăng công khai trên trang của trường. Trang cần đăng nhập, trang ngoài trường hoặc trang chỉ chứa liên kết tải sẽ cần bạn đối chiếu thêm.">
            <Field label="Địa chỉ tài liệu trên trang của trường" wide><input type="url" name="fetch_url" pattern="https://.*" required placeholder="https://…huce.edu.vn/…" data-need="Địa chỉ tài liệu (bắt đầu bằng https://)" value={fetchUrl} onChange={event => setFetchUrl(event.target.value)} /></Field>
          </CheckedForm>
        </div>
        {fullForm && <div hidden={way !== "full"}>{fullForm}</div>}
        {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
        {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
      </section>
      <section className="campus-panel" aria-label="Tài liệu đã nhận">
        <h2>Đã nhận{items.length > 0 && <> <small className="campus-count">{items.length}</small></>}</h2>
        {available === null && !loadError ? <AsyncState status="loading" loadingMessage="Đang tải danh sách…" />
          : loadError && !items.length ? <p role="alert" className="campus-alert" data-tone="danger">{message}</p>
          : items.length === 0 ? <div className="campus-empty-state"><FileText aria-hidden="true" /><h2>Chưa nhận tài liệu nào</h2><p>Tài liệu bạn gửi sẽ hiện ở đây kèm việc cần làm tiếp.</p></div> : (
            <ul className="campus-entries">{rows.slice(0, limit).map(item => {
              const state = stateOf(item);
              const duplicate = item.state === "NEEDS_INFORMATION" && item.stage === "DUPLICATE_REVIEW";
              const duplicates = duplicate ? item.issues.filter(issue => issue.code === "DUPLICATE_BYTES_CANDIDATE").at(-1)?.evidence : undefined;
              const form = opened?.intake === item.id ? opened : null;
              return (
                <li key={item.id} className="campus-entry">
                  <div className="campus-entry-what"><strong>{item.filename}</strong><small>Nhận {whenIn(item.observed_at, t)}</small></div>
                  <span className="campus-pill" data-tone={state.tone}>{state.text}</span>
                  <div className="campus-entry-actions">
                    {item.version_id && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => onResolved(item.version_id!)}>Mở để đối chiếu<span className="sr-only"> {item.filename}</span></button>}
                    {item.state === "NEEDS_INFORMATION" && !duplicate && !form && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => open({ intake: item.id, kind: "metadata" })}>Bổ sung thông tin<span className="sr-only"> {item.filename}</span></button>}
                    {["FAILED", "CANCELLED"].includes(item.state) && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => retry(item)}>Thử lại<span className="sr-only"> {item.filename}</span></button>}
                  </div>
                  {duplicate && !form && <div className="campus-entry-form kb-duplicate">
                    <p className="campus-note">Tệp này giống hệt một tài liệu đã có. Hãy xem có cùng nơi ban hành và phạm vi áp dụng không rồi chọn một trong hai cách.</p>
                    {duplicates?.duplicate_candidates?.map(candidate => <div key={candidate.version_id}>
                      <p><strong>{candidate.title}</strong><small>{candidate.canonical_uri}</small></p>
                      <div className="campus-form-foot">
                        <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => open({ intake: item.id, kind: "link", candidate, generation: duplicates.generation!, policy: duplicates.policy_generation! })}>Dùng lại tài liệu này</button>
                        <button type="button" className="campus-text-button" disabled={busy} onClick={() => onResolved(candidate.version_id)}>Mở để so sánh</button>
                      </div></div>)}
                    <button type="button" className="campus-text-button" disabled={busy} onClick={() => open({ intake: item.id, kind: "separate" })}>Giữ thành nguồn riêng</button>
                  </div>}
                  {form && <div className="campus-entry-form">
                    {form.kind === "metadata" && <CheckedForm label={`Bổ sung thông tin ${item.filename}`} submit="Lưu và chuyển sang đối chiếu" busy={busy} onEdit={forget} onClose={() => open(null)} onSubmit={data => resolve(item, data)}
                      note="Chỉ nhập thông tin có căn cứ. Tên gợi ý được đọc từ văn bản, bạn cần kiểm lại; ngày hiệu lực sẽ đối chiếu ở bước duyệt.">
                      <Field label="Tên tài liệu"><input name="title" required data-min={3} maxLength={300}
                        defaultValue={item.hints.title_hint || item.issues.find(issue => issue.code === "SOURCE_METADATA_REQUIRED")?.evidence.title_candidate || ""} /></Field>
                      <Field label="Đơn vị ban hành"><input name="owner_unit" required data-min={2} maxLength={160} /></Field>
                      <Field label="Địa chỉ trang gốc"><input name="canonical_uri" required defaultValue={item.hints.source_uri || ""} /></Field>
                      <Field label="Chương trình áp dụng" hint="Mã chương trình, cách nhau bằng dấu phẩy."><input name="programs" required placeholder="K71CS, K70CS" /></Field>
                    </CheckedForm>}
                    {form.kind === "link" && <CheckedForm label="Dùng lại tài liệu đã có" title={`Dùng lại: ${form.candidate.title}`} submit="Ghi nhận và dùng lại" busy={busy} onEdit={forget} onClose={() => open(null)} onSubmit={data => linkExisting(item, form, data)}>
                      <Field label="Căn cứ cho thấy cùng nguồn và phạm vi (ít nhất 10 ký tự)" wide><textarea name="basis" rows={3} required data-min={10} maxLength={2000} /></Field>
                      <label className="campus-check" data-wide><input type="checkbox" name="same_source" required data-need="xác nhận đã đối chiếu" /><span>Tôi đã đối chiếu: cùng nơi ban hành và cùng phạm vi áp dụng.</span></label>
                    </CheckedForm>}
                    {form.kind === "separate" && <CheckedForm label="Giữ thành nguồn riêng" title="Giữ thành nguồn riêng" submit="Giữ riêng và xử lý tiếp" busy={busy} onEdit={forget} onClose={() => open(null)} onSubmit={data => keepSeparate(item, data)}>
                      <Field label="Vì sao cần giữ riêng (ít nhất 10 ký tự)" wide><textarea name="reason" rows={3} required data-min={10} maxLength={2000} /></Field>
                    </CheckedForm>}
                  </div>}
                  <IntakeEvidence item={item} busy={busy} evidence={evidence?.intake === item.id ? evidence.result : null} ocr={ocr} images={previewImages}
                    onEvidence={offset => viewEvidence(item.id, offset)} onCloseEvidence={() => setEvidence(null)} onOcr={(page, offset) => viewOcr(item.id, page, offset)} onImage={page => viewImage(item.id, page)}
                    onRefreshUrl={() => refreshUrl(item)} onRecheck={() => recheck(item)} />
                </li>
              );
            })}</ul>
          )}
        {rows.length > limit && <button type="button" className="fluent-btn-secondary" onClick={() => setLimit(n => n + SHOWN)}>Xem thêm {Math.min(SHOWN, rows.length - limit)} tài liệu</button>}
      </section>
    </div>
  );
}
