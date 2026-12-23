"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { ArrowLeft, Download } from "lucide-react";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field } from "@/components/shared/fields";
import { effectiveText, hasFailed, isWorking, jobText, versionStatus, type Job, type Source, type Version } from "./platform-model";

export type Rendition = { pages: Array<{ page: number | null; text: string }>; issues: Array<{ page: number | null; code: string }> };
export type VersionDraft = { note: string; applicableFrom: string; applicableUntil: string; basis: string };
const NOTE_MIN = 5;
const ATTEMPTS = 3;

export interface VersionActions {
  download: () => void; cancelJob: (job: Job) => void; retryJob: (job: Job) => void;
  review: (verdict: "APPROVED" | "REJECTED") => void; build: () => void; revoke: () => void; applicability: () => void;
}

/** One document: where it stands, what the system read from it, and the one step that comes next. */
export function VersionDetail({ version, source, job, mine, busy, draft, onDraft, rendition, missing, actions, change, more, onClose }: {
  version: Version; source?: Source; job?: Job; mine: boolean; busy: boolean; draft: VersionDraft; onDraft: (patch: Partial<VersionDraft>) => void;
  rendition: Rendition | null; missing: boolean; actions: VersionActions; change?: React.ReactNode; more?: React.ReactNode; onClose: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); heading.current?.scrollIntoView?.({ block: "nearest" }); }, [version.version_id]);
  const status = versionStatus(version, job);
  const link = source?.canonical_uri.startsWith("http") ? source.canonical_uri : null;

  return (
    <>
      <button type="button" className="campus-text-button kb-back" onClick={onClose}><ArrowLeft size={18} aria-hidden="true" />Về danh sách</button>
      <div className="campus-panel-head"><h2 ref={heading} tabIndex={-1}>{source?.title || version.filename}</h2><span className="campus-pill" data-tone={status.tone}>{status.text}</span></div>
      {source?.disposition && <p className="campus-alert" data-tone="warning">{source.disposition.note}</p>}
      {version.review_note && <p className="campus-quote"><strong>Người duyệt ghi:</strong> {version.review_note}</p>}
      <JobLine job={job} busy={busy} actions={actions} />
      <dl className="campus-facts">
        <div><dt>Hiệu lực</dt><dd>{effectiveText(version)}{version.applicability_basis && <small>Căn cứ: {version.applicability_basis}</small>}</dd></div>
        {source?.owner_unit && <div><dt>Đơn vị ban hành</dt><dd>{source.owner_unit}</dd></div>}
        {link && <div><dt>Trang gốc</dt><dd><a href={link} target="_blank" rel="noreferrer">{link.replace(/^https?:\/\//, "")}</a></dd></div>}
        <div><dt>Tệp gốc</dt><dd>{version.filename}
          <button type="button" className="campus-text-button" disabled={busy} onClick={actions.download}><Download size={17} aria-hidden="true" />Tải tệp gốc</button></dd></div>
      </dl>
      {missing && <p role="status" className="campus-alert" data-tone="info" data-testid="rendition-missing">Chưa có phần chữ để đối chiếu: tài liệu này chưa xử lý xong hoặc xử lý bị lỗi.</p>}
      {rendition && <Reading rendition={rendition} />}
      {change ?? <Decision version={version} mine={mine} busy={busy} draft={draft} onDraft={onDraft} actions={actions} />}
      {(more || (version.index_version && !version.revoked_at)) && (
        <section className="kb-more" aria-label="Sửa và bổ sung">
          <h3>Sửa và bổ sung</h3>
          {version.index_version && !version.revoked_at && <Applicability draft={draft} busy={busy} onDraft={onDraft} onSend={actions.applicability} />}
          {more}
        </section>
      )}
    </>
  );
}

/** The codes of a version, for looking it up in the logs. */
export function VersionCodes({ version }: { version: Version }) {
  return (
    <details className="campus-more">
      <summary>Mã để tra cứu</summary>
      <dl className="campus-facts"><div><dt>Mã phiên bản</dt><dd>{version.version_id}</dd></div><div><dt>Lần sửa</dt><dd>{version.revision}</dd></div>
        <div><dt>Mã kiểm tệp gốc</dt><dd>{version.original_sha256}</dd></div></dl>
    </details>
  );
}

function JobLine({ job, busy, actions }: { job?: Job; busy: boolean; actions: VersionActions }) {
  if (job && isWorking(job)) return (
    <div className="kb-job"><p role="status"><strong>Đang xử lý {job.progress}%</strong>{jobText(job) ? `, ${jobText(job).toLowerCase()}` : ""}.</p>
      <progress aria-label="Tiến độ xử lý" value={job.progress} max={100} />
      <button type="button" className="campus-text-button" data-tone="danger" disabled={busy || job.cancel_requested} onClick={() => actions.cancelJob(job)}>{job.cancel_requested ? "Đang hủy…" : "Hủy xử lý"}</button></div>
  );
  if (job && hasFailed(job)) return (
    <div className="campus-alert" data-tone="danger"><div>
      <p><strong>{job.state === "CANCELLED" ? "Đã hủy xử lý." : "Xử lý tài liệu gặp lỗi."}</strong> {jobText(job)}</p>
      {job.attempts >= ATTEMPTS ? <p>Đã thử đủ {ATTEMPTS} lần. Phần đã làm được giữ lại để tìm nguyên nhân.</p>
        : <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => actions.retryJob(job)}>Thử lại từ phần đã làm</button>}
    </div></div>
  );
  return null;
}

function Reading({ rendition }: { rendition: Rendition }) {
  const pages = rendition.pages.length, issues = rendition.issues.length;
  return (
    <section className="kb-reading" aria-label="Phần chữ hệ thống đọc được">
      <div className="campus-panel-head"><h3>Phần chữ hệ thống đọc được</h3><span className="campus-note">{pages} {rendition.pages[0]?.page ? "trang" : "phần"}{issues ? <>, <span className="campus-warn">{issues} chỗ cần xử lý</span></> : ", không có chỗ lỗi"}</span></div>
      <div tabIndex={0} role="group" aria-label="Nội dung từng trang">{rendition.pages.map((p, i) => (
        <section key={i}><h4>{p.page ? `Trang ${p.page}` : `Phần ${i + 1}`}</h4><p>{p.text}</p></section>
      ))}</div>
    </section>
  );
}

function Decision({ version, mine, busy, draft, onDraft, actions }: {
  version: Version; mine: boolean; busy: boolean; draft: VersionDraft; onDraft: (patch: Partial<VersionDraft>) => void; actions: VersionActions;
}) {
  const id = useId();
  const [problem, setProblem] = useState(false);
  if (version.revoked_at) return null;
  const decide = (verdict: "APPROVED" | "REJECTED") => {
    const short = draft.note.trim().length < NOTE_MIN;
    setProblem(short);
    if (short) document.getElementById(id)?.focus(); else actions.review(verdict);
  };
  const undecided = version.publication_state === "DRAFT";
  const reviewable = undecided && !!version.index_version && !mine;
  const approved = version.review_state === "APPROVED";
  const revocable = version.publication_state === "PUBLISHED" && !mine;
  if (!undecided && !approved && !revocable) return null;
  return (
    <section className="kb-decide" aria-label="Duyệt và phát hành">
      <h3>{version.is_in_desired_release ? "Trợ lý đang dùng tài liệu này" : approved ? "Đã duyệt" : "Đối chiếu và duyệt"}</h3>
      {approved && !version.is_in_desired_release && <p className="campus-note">Tài liệu chưa đến với trợ lý. Đưa vào một bản phát hành mới rồi phát hành bản đó.</p>}
      {undecided && !approved && mine && <p className="campus-note">Bạn là người gửi tài liệu này nên cần một người khác duyệt.</p>}
      {undecided && !approved && !mine && !version.index_version && <p className="campus-note">Tài liệu chưa xử lý xong nên chưa duyệt được.</p>}
      {reviewable && (
        <div className="campus-field">
          <label htmlFor={id}>Ghi chú sau khi đối chiếu với tệp gốc</label>
          <textarea id={id} rows={3} value={draft.note} maxLength={2000} aria-invalid={problem || undefined} aria-describedby={problem ? `${id}-error` : undefined}
            onChange={event => { onDraft({ note: event.target.value }); setProblem(false); }} />
          {problem && <p id={`${id}-error`} role="alert" className="campus-field-error">Ghi chú cần ít nhất {NOTE_MIN} ký tự.</p>}
        </div>
      )}
      <div className="campus-form-foot">
        {approved && !version.is_in_desired_release && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={actions.build}>Đưa vào bản phát hành mới</button>}
        {reviewable && <button type="button" className={approved ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={busy} onClick={() => decide("APPROVED")}>Duyệt nội dung</button>}
        {reviewable && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => decide("REJECTED")}>Từ chối</button>}
        {revocable && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={actions.revoke}>Thu hồi tài liệu</button>}
      </div>
    </section>
  );
}

function Applicability({ draft, busy, onDraft, onSend }: { draft: VersionDraft; busy: boolean; onDraft: (patch: Partial<VersionDraft>) => void; onSend: () => void }) {
  return (
    <details className="campus-more">
      <summary>Bổ sung ngày hiệu lực</summary>
      <CheckedForm label="Bổ sung ngày hiệu lực" submit="Tạo phiên bản để duyệt" busy={busy} onSubmit={onSend}
        note="Nhập ngày và căn cứ ghi trong văn bản. Hệ thống tạo một phiên bản mới với cùng nội dung; cần người khác duyệt trước khi phát hành.">
        <Field label="Bắt đầu hiệu lực"><DateInput type="datetime-local" required value={draft.applicableFrom} onChange={event => onDraft({ applicableFrom: event.target.value })} /></Field>
        <Field label="Kết thúc hiệu lực (không bắt buộc)"><DateInput type="datetime-local" value={draft.applicableUntil} onChange={event => onDraft({ applicableUntil: event.target.value })} /></Field>
        <Field label="Căn cứ trong văn bản" wide><textarea rows={3} required data-min={10} data-need="Căn cứ trong văn bản (ít nhất 10 ký tự)" maxLength={2000} value={draft.basis} onChange={event => onDraft({ basis: event.target.value })} /></Field>
      </CheckedForm>
    </details>
  );
}
