"use client";
import { RefreshCw } from "lucide-react";
import { Field } from "@/components/shared/fields";
import { IconButton } from "@/components/shared/IconButton";
import { fileSize } from "@/lib/file-size";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  LearningApiError, LearningGateway,
  type LearningOcrAnchor, type LearningOcrBlockType, type LearningOcrCandidateBlock, type LearningOcrDecision,
  type LearningOcrJob, type LearningOcrJobs, type LearningOcrRelease, type LearningOcrReviewRelease,
} from "../../lib/data/api/learning-gateway";
import styles from "./learning.module.css";

const api = new LearningGateway();
export type ConfirmOcrWrite = (path: string, payload: Record<string, unknown>, action: string, title: string, method: string) => Promise<unknown>;
const jobLabels: Record<LearningOcrJob["state"], string> = {
  QUEUED: "Đang xếp hàng", RUNNING: "Đang xử lý", PAUSED: "Đang tạm dừng",
  CANCELLED: "Đã hủy", FAILED: "Xử lý gặp lỗi", NEEDS_REVIEW: "Có trang cần duyệt",
};
const releaseLabels: Record<LearningOcrRelease["state"], string> = {
  DRAFT: "Bản nháp", PUBLISHED: "Đã công bố", WITHDRAWN: "Đã thu hồi", SUPERSEDED: "Đã có bản thay thế",
};
const blockLabels: Record<LearningOcrBlockType, string> = {
  PARAGRAPH: "Đoạn văn", HEADING: "Tiêu đề", LIST: "Danh sách", TABLE: "Bảng",
  FORMULA: "Mô tả công thức", FIGURE: "Mô tả hình", PLACEHOLDER: "Chỉ dẫn đến ảnh gốc",
};
const criticalReasons = new Set(["POSSIBLE_TABLE", "POSSIBLE_FORMULA", "LOW_CONFIDENCE"]);
const reasonLabels: Record<string, string> = {
  POSSIBLE_TABLE: "Có thể là bảng", POSSIBLE_FORMULA: "Có thể là công thức",
  LOW_CONFIDENCE: "Máy đọc chữ chưa chắc chắn", READING_ORDER: "Cần kiểm tra thứ tự đọc",
  READING_ORDER_REVIEW: "Cần kiểm tra thứ tự đọc", OCR_TEXT_REVIEW: "Cần đối chiếu chữ nhận dạng",
  MULTI_COLUMN_LAYOUT: "Có thể có nhiều cột",
};
const authHeaders = (actorId: string) => ({ "X-Campus-Reader-Actor": actorId });

function errorMessage(error: unknown) {
  if (error instanceof LearningApiError) {
    const descriptions: Record<string, string> = {
      OCR_CLASS_BUSY: "Lớp đang có một yêu cầu nhận dạng chữ. Hãy chờ yêu cầu đó xong.",
      OCR_PAGE_QUOTA: "Lớp đã dùng hết số trang nhận dạng chữ của hôm nay.",
      OCR_STORAGE_QUOTA: "Lớp đã hết dung lượng dành cho bản chữ.",
      OCR_SCOPE_EXISTS: "Phiên bản này đã có yêu cầu nhận dạng chữ cho các trang khác. Hãy chọn yêu cầu đó trong danh sách.",
      OCR_RETRY_LIMIT: "Các trang đã hết lượt thử lại.",
      OCR_PROCESSING_PAUSED: "Lớp đang tạm dừng nhận dạng chữ. Bạn vẫn duyệt được các trang đã xử lý.",
      OCR_PROFILE_CHANGED: "Cách nhận dạng chữ đã thay đổi. Hãy gửi yêu cầu mới.",
      OCR_CURRENT_RELEASE_CHANGED: "Bản chữ hiện hành đã đổi. Hãy tải lại trước khi công bố.",
      REVISION_CONFLICT: "Dữ liệu đã đổi. Hãy tải lại trước khi tiếp tục.",
    };
    return descriptions[error.code] ?? error.message;
  }
  return error instanceof Error ? error.message : "Chưa thực hiện được thao tác bản chữ.";
}

function noAccess(error: unknown) {
  return error instanceof LearningApiError && [401, 403, 404].includes(error.status);
}

export function parseOcrPages(input: string, pageCount: number, maxPages: number) {
  const result = new Set<number>();
  if (!input.trim()) throw new Error("Nhập trang hoặc khoảng trang, ví dụ 1–3, 5.");
  for (const entry of input.split(",")) {
    const match = /^(\d{1,4})(?:\s*[-–]\s*(\d{1,4}))?$/.exec(entry.trim());
    if (!match) throw new Error("Nhập trang hoặc khoảng trang, ví dụ 1–3, 5.");
    const from = Number(match[1]);
    const to = match[2] ? Number(match[2]) : from;
    if (from < 1 || from > to || to > pageCount) throw new Error(`Chọn các trang từ 1 đến ${pageCount}.`);
    for (let page = from; page <= to; page++) {
      result.add(page);
      if (result.size > maxPages) throw new Error(`Chọn tối đa ${maxPages} trang mỗi yêu cầu.`);
    }
  }
  return [...result].sort((a, b) => a - b);
}

type EditableBlock = {
  id: string; type: LearningOcrBlockType; text: string; level: number; items: string; ordered: boolean;
  headers: string; rows: string; risk: boolean;
};

function critical(block: LearningOcrCandidateBlock, type: LearningOcrBlockType) {
  return type === "TABLE" || type === "FORMULA" || block.review_reasons.some(reason => criticalReasons.has(reason));
}

function initialBlocks(page: LearningOcrReviewRelease): EditableBlock[] {
  const candidates = page.candidate?.blocks ?? [];
  const byId = new Map(candidates.map(block => [block.id, block]));
  const ordered = page.review?.blocks.map(block => byId.get(block.id)).filter((block): block is LearningOcrCandidateBlock => !!block)
    ?? [...candidates].sort((a, b) => a.order - b.order);
  return ordered.map(block => {
    const saved = page.review?.blocks.find(item => item.id === block.id);
    return {
      id: block.id, type: saved?.type ?? (critical(block, "PARAGRAPH") ? "PLACEHOLDER" : "PARAGRAPH"),
      text: saved?.type === "PLACEHOLDER" ? block.text : saved?.text ?? block.text,
      level: saved?.level ?? 3, items: saved?.items?.join("\n") ?? "", ordered: saved?.ordered ?? false,
      headers: saved?.headers?.join(" | ") ?? "", rows: saved?.rows?.map(row => row.join(" | ")).join("\n") ?? "",
      risk: false,
    };
  });
}

function decision(block: EditableBlock, candidate: LearningOcrCandidateBlock): LearningOcrDecision {
  const base = { id: block.id, type: block.type };
  if (block.type === "PLACEHOLDER") return base;
  const requiresVerification = critical(candidate, block.type);
  if (requiresVerification && !block.risk) throw new Error("Hãy xác nhận đã đối chiếu các khối có số liệu hoặc ký hiệu cần kiểm tra.");
  const verified = requiresVerification ? { risk_verified: true } : {};
  const splitLines = (value: string) => value.split("\n").map(line => line.trim()).filter(Boolean);
  if (block.type === "TABLE") {
    const cells = (value: string) => value.split("|").map(cell => cell.trim());
    const headers = cells(block.headers);
    const rows = splitLines(block.rows).map(cells);
    if (headers.length > 12 || !rows.length || rows.length > 40
      || headers.some(cell => !cell || cell.length > 200)
      || rows.some(row => row.length !== headers.length || row.some(cell => !cell || cell.length > 200))) {
      throw new Error("Nhập tối đa 12 cột và 40 hàng, dùng dấu | để phân cách. Mỗi ô cần có nội dung.");
    }
    return { ...base, headers, rows, ...verified };
  }
  if (block.type === "LIST") {
    const items = splitLines(block.items);
    if (!items.length || items.length > 40 || items.some(item => item.length > 500)) throw new Error("Nhập từ 1 đến 40 mục, mỗi dòng một mục.");
    return { ...base, items, ordered: block.ordered, ...verified };
  }
  const text = block.text.trim();
  if (!text || text.length > (block.type === "HEADING" ? 400 : 4000)) throw new Error("Điền nội dung cho từng khối đã duyệt.");
  return { ...base, text, ...(block.type === "HEADING" ? { level: block.level } : {}), ...verified };
}

function PageReview({ value, pageNo, nextPage, busy, onSource, onSave }: {
  value: LearningOcrReviewRelease; pageNo: number; nextPage?: number; busy: boolean;
  onSource: (page: number, anchor?: LearningOcrAnchor, focus?: boolean) => void;
  onSave: (payload: Record<string, unknown>, advanceTo?: number) => void;
}) {
  const [blocks, setBlocks] = useState(() => initialBlocks(value));
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const sourceBlocks = value.candidate?.blocks ?? [];
  const candidates = new Map(sourceBlocks.map(block => [block.id, block]));
  const multiColumn = sourceBlocks.some(block => block.review_reasons.includes("MULTI_COLUMN_LAYOUT"));
  function update(id: string, changes: Partial<EditableBlock>) {
    setBlocks(previous => previous.map(block => block.id === id ? { ...block, risk: false, ...changes } : block));
    setConfirmed(false);
  }
  function move(index: number, step: number) {
    setBlocks(previous => {
      const next = [...previous];
      [next[index], next[index + step]] = [next[index + step], next[index]];
      return next;
    });
    setConfirmed(false);
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!value.candidate || busy) return;
    try {
      if (!confirmed) throw new Error("Hãy đánh dấu ô xác nhận đã đối chiếu trang với ảnh gốc rồi lưu.");
      const reviewed = blocks.map(block => decision(block, candidates.get(block.id)!));
      const advance = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "next";
      setError("");
      onSave({ operation: "REVIEW_PAGE", revision: value.revision, page_no: pageNo,
        candidate_sha256: value.candidate.sha256, review_confirmed: true, blocks: reviewed }, advance ? nextPage : undefined);
    } catch (error) { setError(errorMessage(error)); }
  }
  return <form className="campus-form" data-ask onSubmit={submit}>
    <p className="campus-note">{value.review ? "Đang sửa bản duyệt đã lưu." : "Đây là bản nháp chỉ giảng viên thấy. Hãy đối chiếu với ảnh gốc trước khi lưu."}
      {multiColumn && " Trang có thể có nhiều cột. Đối chiếu chữ theo từng cột và chỉnh thứ tự các khối theo ảnh gốc."}
      {blocks.length > 0 && " Nếu chưa đối chiếu được đầy đủ một khối, chọn loại “Chỉ dẫn đến ảnh gốc” cho khối đó."}</p>
    {!blocks.length && <p>Máy không thấy chữ nào trên trang này.</p>}
    {blocks.map((block, index) => {
      const candidate = candidates.get(block.id)!;
      const risk = block.type !== "PLACEHOLDER" && critical(candidate, block.type);
      return <fieldset className={`${styles.stack} ${styles.ocrBlock}`} key={block.id} disabled={busy}>
        <legend>Khối {index + 1}</legend>
        <p className={styles.ocrDraftText}>{candidate.text}</p>
        <p className="campus-note">{candidate.provenance === "NATIVE" ? "Chữ có sẵn trong tệp PDF" : "Chữ máy nhận dạng từ ảnh"}{candidate.confidence !== null && `, độ chắc chắn ${Math.round(candidate.confidence)}%`}</p>
        {candidate.review_reasons.length > 0 && <ul className={styles.ocrReasons}>{candidate.review_reasons.map(reason => <li key={reason} className="campus-pill" data-tone="warning">{reasonLabels[reason] ?? reason}</li>)}</ul>}
        <div className={styles.row}>
          <button type="button" className="fluent-btn-secondary" onClick={() => onSource(pageNo, candidate.anchor)}>Xem khối {index + 1} trên ảnh</button>
          {index > 0 && <button type="button" className="campus-text-button" aria-label={`Đưa khối ${index + 1} lên`} onClick={() => move(index, -1)}>Đưa lên</button>}
          {index < blocks.length - 1 && <button type="button" className="campus-text-button" aria-label={`Đưa khối ${index + 1} xuống`} onClick={() => move(index, 1)}>Đưa xuống</button>}
        </div>
        <Field label="Loại khối"><select value={block.type} onChange={event => update(block.id, { type: event.target.value as LearningOcrBlockType })}>
          {Object.entries(blockLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></Field>
        {block.type === "HEADING" && <Field label="Cấp tiêu đề"><select value={block.level} onChange={event => update(block.id, { level: Number(event.target.value) })}>
          {[2, 3, 4].map(level => <option key={level} value={level}>{level}</option>)}
        </select></Field>}
        {block.type === "TABLE" ? <>
          <Field label="Tiêu đề cột" hint="Ngăn các cột bằng dấu |"><input value={block.headers} onChange={event => update(block.id, { headers: event.target.value })} /></Field>
          <Field label="Giá trị bảng" hint="Mỗi hàng một dòng, ngăn các ô bằng dấu |"><textarea rows={3} value={block.rows}
            onChange={event => update(block.id, { rows: event.target.value })} /></Field>
        </> : block.type === "LIST" ? <>
          <Field label="Các mục" hint="Mỗi mục một dòng"><textarea rows={3} value={block.items} onChange={event => update(block.id, { items: event.target.value })} /></Field>
          <label className="campus-check"><input type="checkbox" checked={block.ordered} onChange={event => update(block.id, { ordered: event.target.checked })} /><span>Danh sách đánh số</span></label>
        </> : block.type !== "PLACEHOLDER" && <Field label="Chữ hoặc mô tả đã kiểm tra"><textarea rows={4} value={block.text}
          maxLength={block.type === "HEADING" ? 400 : 4000} onChange={event => update(block.id, { text: event.target.value })} /></Field>}
        {risk && <label className="campus-check"><input type="checkbox" checked={block.risk} onChange={event => update(block.id, { risk: event.target.checked })} />
          <span>Tôi đã đối chiếu số liệu, đơn vị, dấu, chỉ số và ký hiệu của khối này.</span></label>}
      </fieldset>;
    })}
    <label className="campus-check"><input type="checkbox" checked={confirmed} onChange={event => { setConfirmed(event.target.checked); setError(""); }} />
      <span>Tôi đã đối chiếu nội dung và thứ tự đọc của trang với ảnh gốc.</span></label>
    {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
    <div className="campus-form-foot">
      <button type="submit" value={nextPage !== undefined ? "next" : undefined} className="fluent-btn-primary" disabled={busy}>{nextPage !== undefined ? `Lưu và đến trang ${nextPage}` : `Lưu duyệt trang ${pageNo}`}</button>
      {nextPage !== undefined && <button type="submit" className="fluent-btn-secondary" disabled={busy}>Lưu duyệt trang {pageNo}</button>}
    </div>
  </form>;
}

export function AccessibleTextReview({ actorId, versionId, pageCount, sourcePage, enabled, published, onSource, onReleaseChange, confirmWrite }: {
  actorId: string; versionId: string; pageCount: number; sourcePage: number; enabled: boolean; published: boolean;
  onSource: (page: number, anchor?: LearningOcrAnchor, focus?: boolean) => void; onReleaseChange: () => void; confirmWrite: ConfirmOcrWrite;
}) {
  const [worklist, setWorklist] = useState<LearningOcrJobs>();
  const [range, setRange] = useState(String(sourcePage));
  const [selection, setSelection] = useState<{ id: string; page: number }>();
  const [loadedPage, setPageData] = useState<{ page: number; release: LearningOcrReviewRelease }>();
  const [publishSelection, setPublishSelection] = useState<{ id: string; pages: number[] }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [refreshPage, setRefreshPage] = useState(0);
  const scope = useRef<AbortController | null>(null);
  const pending = useRef<{ payload: string; key: string } | undefined>(undefined);
  const locked = useRef(false);
  const pageHeading = useRef<HTMLHeadingElement>(null);
  const focusPage = useRef<number>(undefined);
  const loadedScope = useRef("");
  const listPath = `/versions/${versionId}/ocr-jobs`;
  const release = worklist?.releases.find(item => item.id === selection?.id);
  const checkedPages = publishSelection?.id === release?.id ? publishSelection?.pages ?? [] : [];
  const reviewedToPublish = checkedPages.filter(page => release?.reviewed_pages.includes(page));

  useEffect(() => {
    const controller = new AbortController();
    scope.current = controller;
    locked.current = false; setBusy(false);
    return () => controller.abort();
  }, [actorId, versionId]);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let generation = 0;
    const load = () => {
      const current = ++generation;
      void api.request<LearningOcrJobs>(listPath, { signal: controller.signal, headers: authHeaders(actorId) }).then(value => {
        if (!controller.signal.aborted && current === generation) setWorklist(value);
      }).catch(error => {
        if (controller.signal.aborted || current !== generation) return;
        if (noAccess(error)) { setWorklist(undefined); setPageData(undefined); }
        setError(errorMessage(error));
      });
    };
    load();
    const poll = window.setInterval(load, 4000);
    return () => { controller.abort(); window.clearInterval(poll); };
  }, [actorId, enabled, listPath, refresh]);

  const releaseId = selection?.id;
  const pageNo = selection?.page;
  const pageData = loadedPage && loadedPage.page === pageNo && loadedPage.release.id === releaseId ? loadedPage.release : undefined;
  const hasCandidate = !!pageData?.candidate;
  const candidateReady = hasCandidate && pageData.review?.page_no === pageNo;
  const job = worklist?.jobs.find(item => item.release_id === releaseId);
  const remaining = release?.requested_pages.filter(page => page !== pageNo && !release.reviewed_pages.includes(page) && !job?.errors[page]) ?? [];
  const nextPage = remaining.find(page => page > (pageNo ?? 0)) ?? remaining[0];
  useEffect(() => {
    if (focusPage.current === undefined || focusPage.current !== pageNo) return;
    focusPage.current = undefined;
    if (enabled) pageHeading.current?.focus();
  }, [enabled, pageNo]);
  useEffect(() => {
    const nextScope = JSON.stringify([actorId, versionId, enabled, releaseId, pageNo, refreshPage]);
    if (loadedScope.current !== nextScope) {
      loadedScope.current = nextScope; setPageData(undefined);
    }
    if (!enabled || !releaseId || !pageNo) return;
    const controller = new AbortController();
    let poll: number | undefined;
    const load = () => void api.request<LearningOcrReviewRelease>(`/ocr-releases/${releaseId}?page_no=${pageNo}`,
      { signal: controller.signal, headers: authHeaders(actorId) }).then(value => {
      if (controller.signal.aborted || value.id !== releaseId || value.version_id !== versionId) return;
      setPageData({ page: pageNo, release: value });
      if (!value.candidate) poll = window.setTimeout(load, 4000);
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (noAccess(error)) setPageData(undefined);
      setError(errorMessage(error));
    });
    load();
    return () => { controller.abort(); if (poll !== undefined) window.clearTimeout(poll); };
  }, [actorId, enabled, pageNo, refreshPage, releaseId, versionId]);

  function choose(next: LearningOcrReviewRelease, requestedPage?: number) {
    const page = requestedPage ?? (next.requested_pages.includes(sourcePage) ? sourcePage : next.requested_pages[0]);
    if (!page) return;
    setSelection({ id: next.id, page }); setPageData(undefined);
    setError(""); onSource(page, undefined, false);
  }

  async function work(operation: (signal: AbortSignal) => Promise<void>) {
    const signal = scope.current?.signal;
    if (!signal || signal.aborted || locked.current) return;
    locked.current = true; setBusy(true); setError(""); setNotice("");
    try { await operation(signal); }
    catch (error) {
      if (!signal.aborted) {
        if (noAccess(error)) { setPageData(undefined); setWorklist(undefined); }
        setError(errorMessage(error));
      }
    } finally {
      if (scope.current?.signal === signal) {
        locked.current = false; setBusy(false);
      }
    }
  }

  function write<T>(path: string, body: Record<string, unknown>, method: "POST" | "PATCH", signal: AbortSignal) {
    const fingerprint = JSON.stringify([path, body]);
    if (pending.current?.payload !== fingerprint) pending.current = { payload: fingerprint, key: crypto.randomUUID() };
    return api.write<T>(path, body, method, pending.current.key, authHeaders(actorId), signal).then(value => {
      if (signal.aborted) throw new DOMException("Cancelled", "AbortError");
      pending.current = undefined;
      return value;
    });
  }

  function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void work(async signal => {
      const pages = parseOcrPages(range, pageCount, worklist?.max_pages_per_job ?? 100);
      const job = await write<LearningOcrJob>(listPath, { pages }, "POST", signal);
      if (!signal.aborted) {
        setSelection({ id: job.release_id, page: pages.includes(sourcePage) ? sourcePage : pages[0] });
        setRange(String(sourcePage)); // sent: nothing is left here to be asked about
        setNotice("Đã gửi yêu cầu. Các trang xử lý xong sẽ hiện ở đây để bạn duyệt."); setRefresh(value => value + 1);
      }
    });
  }

  function changeJob(job: LearningOcrJob, operation: "CANCEL" | "RESUME") {
    void work(async signal => {
      const next = await write<LearningOcrJob>(`/ocr-jobs/${job.id}`, { operation, revision: job.revision }, "PATCH", signal);
      if (!signal.aborted) {
        setWorklist(current => current && { ...current, jobs: current.jobs.map(item => item.id === next.id ? next : item) });
        setRefresh(value => value + 1);
      }
    });
  }

  function reviewPage(payload: Record<string, unknown>, advanceTo?: number) {
    if (!release) return;
    void work(async signal => {
      await write(`/ocr-releases/${release.id}`, payload, "PATCH", signal);
      if (!signal.aborted) {
        if (advanceTo !== undefined) {
          focusPage.current = advanceTo;
          choose(release, advanceTo);
        }
        setNotice("Đã lưu duyệt trang."); setRefresh(value => value + 1); setRefreshPage(value => value + 1);
      }
    });
  }

  function changeRelease(item: LearningOcrReviewRelease, operation: "PUBLISH" | "WITHDRAW" | "CLONE") {
    const path = `/ocr-releases/${item.id}`;
    const payload = { operation, revision: item.revision, ...(operation === "PUBLISH"
      ? { pages: reviewedToPublish, expected_current_release_id: item.current_release_id } : {}) };
    void work(async signal => {
      if (operation === "CLONE") {
        const next = await write<LearningOcrRelease>(path, payload, "PATCH", signal);
        if (!signal.aborted) {
          setSelection({ id: next.id, page: pageNo ?? item.requested_pages[0] }); setPageData(undefined);
        }
      } else {
        await confirmWrite(path, payload, "ocr-release-update", operation === "PUBLISH" ? "Công bố bản chữ hỗ trợ" : "Thu hồi bản chữ hỗ trợ", "PATCH");
        if (!signal.aborted) { onReleaseChange(); setNotice(operation === "PUBLISH" ? "Đã công bố bản chữ hỗ trợ." : "Đã thu hồi bản chữ hỗ trợ."); }
      }
      if (!signal.aborted) { setRefresh(value => value + 1); setRefreshPage(value => value + 1); }
    });
  }

  const releaseNo = (item: LearningOcrReviewRelease) => [...(worklist?.releases ?? [])].sort((a, b) => (a.id < b.id ? -1 : 1)).findIndex(row => row.id === item.id) + 1;
  return <section className={`${styles.panel} ${styles.stack}`} aria-label="Quản lý bản chữ hỗ trợ" lang="vi">
    <div className="campus-panel-head"><h3>Quản lý bản chữ hỗ trợ</h3>
      <IconButton label="Tải lại quản lý bản chữ" disabled={busy} onClick={() => { setError(""); setRefresh(value => value + 1); setRefreshPage(value => value + 1); }} icon={<RefreshCw size={18} />} /></div>
    <p className="campus-note">Bản chữ giúp sinh viên đọc, tìm kiếm và nghe nội dung các trang chỉ có ảnh. Máy nhận dạng chữ trước, bạn đối chiếu từng trang rồi công bố.</p>
    {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
    {notice && <p role="status" className="campus-alert" data-tone="success">{notice}</p>}
    {!worklist && !error && <p role="status">Đang tải các bản chữ…</p>}
    {worklist && <>
      {worklist.releases.length > 0 && <Field label="Bản chữ cần xem"><select value={releaseId ?? ""} disabled={busy} onChange={event => {
        const next = worklist.releases.find(item => item.id === event.target.value);
        if (next) choose(next);
        else { setSelection(undefined); setPageData(undefined); }
      }}>
        <option value="">Chọn bản chữ</option>
        {worklist.releases.map(item => <option value={item.id} key={item.id}>
          Bản {releaseNo(item)}, {releaseLabels[item.state].toLowerCase()}, sửa lần {item.revision}{item.id === item.current_release_id ? ", sinh viên đang đọc" : ""}
        </option>)}
      </select></Field>}
      {worklist.jobs.length > 0 && <ul className="campus-entries">{worklist.jobs.map(job => <li key={job.id} className="campus-entry">
        <div className="campus-entry-what"><strong>{jobLabels[job.state]}</strong><small>Đã xử lý {job.completed_pages}/{job.requested_pages} trang</small>
          {Object.entries(job.errors).map(([page, issue]) => <small key={page}>Trang {page}: {issue.permanent ? "không nhận dạng được, hãy dùng ảnh gốc" : "gặp lỗi, có thể thử lại"} ({issue.code})</small>)}</div>
        <div className="campus-entry-actions">
          {(["PAUSED", "FAILED", "CANCELLED"].includes(job.state)
            || job.state === "NEEDS_REVIEW" && Object.values(job.errors).some(issue => !issue.permanent)) &&
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => changeJob(job, "RESUME")}>Thử lại các trang lỗi</button>}
          {["QUEUED", "RUNNING", "PAUSED", "FAILED"].includes(job.state) && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy}
            onClick={() => changeJob(job, "CANCEL")}>Hủy nhận dạng</button>}
        </div>
      </li>)}</ul>}
    </>}
    {release && pageNo !== undefined && <section className={styles.stack} aria-label={`Duyệt trang ${pageNo}`}>
      <div className="campus-panel-head"><h4 tabIndex={-1} ref={pageHeading}>Duyệt trang {pageNo}</h4><span className="campus-pill" data-tone="info">{release.reviewed_pages.length}/{release.requested_pages.length} trang đã duyệt</span></div>
      <Field label="Trang cần đối chiếu"><select value={pageNo} disabled={busy} onChange={event => choose(release, Number(event.target.value))}>
        {release.requested_pages.map(page => <option key={page} value={page}>Trang {page}{release.reviewed_pages.includes(page)
          ? ", đã duyệt" : job?.errors[page] ? ", gặp lỗi" : ", chưa duyệt"}</option>)}
      </select></Field>
      <button type="button" className="campus-text-button" onClick={() => onSource(pageNo)}>Mở ảnh gốc trang {pageNo}</button>
      {release.state === "DRAFT" && hasCandidate && pageData && <PageReview key={`${release.id}:${pageNo}:${pageData.revision}:${pageData.candidate?.sha256}`}
        value={pageData} pageNo={pageNo} nextPage={nextPage} busy={busy} onSource={onSource} onSave={reviewPage} />}
      {release.state === "DRAFT" && !hasCandidate && <p role="status">{job?.errors[pageNo]
        ? `Máy không nhận dạng được trang ${pageNo}. Xem yêu cầu ở trên.` : "Trang này chưa nhận dạng xong."}</p>}
      {release.state !== "DRAFT" && candidateReady && <p className="campus-note">Trang này đã có nội dung duyệt. Muốn sửa, hãy tạo bản nháp mới.</p>}
      {release.state === "DRAFT" && release.reviewed_pages.length > 0 && (published ? <fieldset className={styles.stack} disabled={busy}>
        <legend>Trang công bố cho sinh viên</legend>
        <p className="campus-note">Bạn có thể công bố một phần các trang đã duyệt.</p>
        <div className="campus-options">{release.reviewed_pages.map(page => <label key={page}><input type="checkbox" checked={checkedPages.includes(page)}
          onChange={event => setPublishSelection({ id: release.id, pages: event.target.checked ? [...checkedPages, page] : checkedPages.filter(value => value !== page) })} />
          {" "}Trang {page}</label>)}</div>
        <div className="campus-form-foot">
          {reviewedToPublish.length > 0 && <button type="button" className="fluent-btn-primary" onClick={() => changeRelease(release, "PUBLISH")}>Công bố bản chữ</button>}
          {reviewedToPublish.length < release.reviewed_pages.length && <button type="button" className="fluent-btn-secondary" onClick={() => setPublishSelection({ id: release.id, pages: release.reviewed_pages })}>Chọn tất cả trang đã duyệt</button>}
        </div>
      </fieldset> : <p className="campus-note">Công bố tài liệu gốc trước, sau đó mới công bố được bản chữ.</p>)}
      {release.state !== "DRAFT" && <div className="campus-form-foot"><button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => changeRelease(release, "CLONE")}>Tạo bản nháp mới để sửa</button>
        {release.state === "PUBLISHED" && release.current_release_id === release.id && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy}
          onClick={() => changeRelease(release, "WITHDRAW")}>Thu hồi bản chữ</button>}</div>}
    </section>}
    {worklist && <form className="campus-form" onSubmit={start}>
      <div className="campus-fields"><Field label={worklist.releases.length ? "Nhận dạng chữ thêm trang" : "Trang cần nhận dạng chữ"} hint={`Từ 1 đến ${pageCount}, ví dụ 1-3, 5. Hôm nay còn ${worklist.daily_pages_remaining} trang, mỗi lần tối đa ${worklist.max_pages_per_job} trang; còn ${fileSize(worklist.storage_available_bytes)} để lưu bản chữ.`}>
        <input value={range} maxLength={600} required onChange={event => setRange(event.target.value)} /></Field></div>
      <div className="campus-form-foot"><button className={worklist.releases.length ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={busy}>Nhận dạng chữ</button></div>
    </form>}
  </section>;
}
