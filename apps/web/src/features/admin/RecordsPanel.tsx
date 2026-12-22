"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, ArchiveRestore, CheckCircle2, RotateCcw, Search, Trash2 } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { adminApi, problemMessage, type AdminRecord, type AdminRecordKind } from "@/lib/campus-ops-api";
import { clock, fullDate } from "@/lib/vn-date";

const nameOf = (r: AdminRecord) => [r.code, r.title].filter(Boolean).join(" · ");
type View = "deleted" | "live";

/** Soft delete and restore of business records (UAM admin.records: the system administrator only). */
export function RecordsPanel() {
  const ask = useConfirm();
  const allowed = roleGate(useShellActor(), ["SYSTEM_ADMIN"]) === "call"; // a knowledge administrator opens /admin too
  const [view, setView] = useState<View>("deleted");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [kinds, setKinds] = useState<AdminRecordKind[]>([]);
  const [items, setItems] = useState<AdminRecord[] | null>(null);
  const [more, setMore] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [message, setMessage] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState<AdminRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current;
    try {
      const page = await adminApi.records(view, kind, query);
      if (request !== latest.current) return;
      setKinds(page.kinds); setItems(page.items); setMore(page.more); setMessage("");
    } catch (error) {
      if (request !== latest.current) return;
      const status = (error as { status?: number })?.status;
      if (status === 403 || status === 404) { setHidden(true); return; }
      setItems([]); setMessage(problemMessage(error, "Không tải được danh sách."));
    }
  }, [view, kind, query]);

  useEffect(() => { const timer = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(timer); }, [q]);
  useEffect(() => { if (allowed) void load(); }, [allowed, load]);
  if (!allowed || hidden) return null;

  const show = (next: View) => {
    setView(next); setItems(null); setNotice(""); setQ(""); setQuery("");
    // A list of records in use needs its kind; the first one that is deleted here is offered.
    if (next === "live" && !kinds.find((k) => k.kind === kind)?.deletable) setKind(kinds.find((k) => k.deletable)?.kind ?? "");
    if (next === "deleted") setKind("");
  };

  const restore = async (record: AdminRecord) => {
    if (!(await ask({ title: `Khôi phục ${record.kind_label.toLowerCase()}?`, confirmLabel: "Khôi phục", cancelLabel: "Quay lại",
      description: "Bản ghi hiện lại ở mọi nơi với nội dung cũ.",
      details: [{ label: record.kind_label, value: nameOf(record) }, { label: "Chi tiết", value: record.note }] }))) return;
    setBusy(true); setNotice(""); setMessage("");
    try {
      const done = await adminApi.restoreRecord(record.kind, record.id);
      const warned = done.warnings.map((w) => w.message).join(" ");
      setNotice(`Đã khôi phục ${nameOf(record)}.${warned ? ` Lưu ý: ${warned}` : ""}`);
      await load();
    } catch (error) {
      setMessage(problemMessage(error, "Không khôi phục được."));
    } finally {
      setBusy(false);
    }
  };

  const choices = view === "live" ? kinds.filter((k) => k.deletable) : kinds;
  return (
    <section aria-label="Xóa và khôi phục" className="adm" data-testid="records-panel">
      <p className="campus-data-note">Bản ghi đã xóa được ẩn khỏi mọi trang và khôi phục được. Học phần, buổi học và lịch thi thì xóa ở trang Đào tạo, khôi phục tại đây.</p>
      <div className="campus-quick" role="group" aria-label="Loại danh sách">
        <button type="button" aria-pressed={view === "deleted"} onClick={() => show("deleted")}>Đã xóa</button>
        <button type="button" aria-pressed={view === "live"} onClick={() => show("live")}>Đang dùng</button>
      </div>
      <div className="adm-filters">
        <div className="campus-field">
          <label htmlFor="record-q">{view === "deleted" ? "Tìm trong bản ghi đã xóa" : "Tìm bản ghi cần xóa"}</label>
          <span className="desk-search"><Search size={18} aria-hidden="true" /><input id="record-q" type="search" value={q} onChange={(event) => setQ(event.target.value)} maxLength={80} placeholder="Mã, tên hoặc người gửi" /></span>
        </div>
        <div className="campus-field">
          <label htmlFor="record-kind">Loại bản ghi</label>
          <select id="record-kind" value={kind} onChange={(event) => setKind(event.target.value)}>
            {view === "deleted" && <option value="">Tất cả</option>}
            {choices.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
          </select>
        </div>
      </div>
      {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
      {message && !pending && (
        <div role="alert" className="campus-alert" data-tone="danger"><AlertTriangle size={18} aria-hidden="true" />
          <p>{message} <button type="button" className="campus-text-button" onClick={() => void load()}>Tải lại danh sách</button></p></div>
      )}
      <div className="campus-panel">
        {!items ? (
          <div role="status"><span className="sr-only">Đang tải bản ghi…</span>{[0, 1, 2, 3].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</div>
        ) : items.length === 0 ? (
          !message && <div className="campus-empty-state"><ArchiveRestore aria-hidden="true" />
            <p>{query ? "Không tìm thấy bản ghi phù hợp." : view === "deleted" ? "Không có bản ghi nào đã xóa." : "Chưa có bản ghi nào thuộc loại này."}</p></div>
        ) : (
          <ul className="campus-entries">
            {items.map((r) => (
              <li key={`${r.kind}:${r.id}`} className="campus-entry">
                <div className="campus-entry-what">
                  <strong>{nameOf(r)}</strong>
                  <span>{kind ? r.note : `${r.kind_label} · ${r.note}`}</span>
                  {r.deleted_at && <small>Xóa lúc {clock(r.deleted_at)}, {fullDate(r.deleted_at)}{r.deleted_by ? ` bởi ${r.deleted_by}` : ""}{r.reason ? ` · Lý do: ${r.reason}` : ""}</small>}
                </div>
                <div className="campus-entry-actions">
                  {r.deleted_at
                    ? <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void restore(r)}><RotateCcw size={17} aria-hidden="true" />Khôi phục<span className="sr-only"> {nameOf(r)}</span></button>
                    : <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => { setPending(r); setMessage(""); setNotice(""); }}><Trash2 size={17} aria-hidden="true" />Xóa<span className="sr-only"> {nameOf(r)}</span></button>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {items && more && <p className="campus-data-note">Đang hiện 100 bản ghi mới nhất. Tìm theo mã hoặc tên để thấy bản ghi khác.</p>}
      </div>
      {pending && <DeleteDialog key={pending.id} record={pending} onClose={() => setPending(null)}
        onDone={async () => { setNotice(`Đã xóa ${nameOf(pending)}. Có thể khôi phục ở mục Đã xóa.`); setPending(null); await load(); }} />}
    </section>
  );
}

function DeleteDialog({ record, onClose, onDone }: { record: AdminRecord; onClose: () => void; onDone: () => Promise<void> }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (reason.trim().length < 5) { setError("Ghi lý do xóa (ít nhất 5 ký tự)."); return; }
    try {
      setBusy(true);
      setError("");
      await adminApi.deleteRecord(record.kind, record.id, reason.trim());
      await onDone();
    } catch (err) {
      setError(problemMessage(err, "Chưa xóa được. Hãy thử lại."));
      setBusy(false);
    }
  };
  return (
    <AccessibleDialog open onClose={onClose} preventClose={busy} closeOnBackdrop={false} labelledBy="record-delete-title" describedBy="record-delete-desc" className="campus-sheet">
      <form onSubmit={(event) => void submit(event)} noValidate>
        <div className="campus-sheet-head"><h2 id="record-delete-title">Xóa {record.kind_label.toLowerCase()} này?</h2></div>
        <p id="record-delete-desc" className="campus-sheet-lead">
          <strong>{nameOf(record)}</strong> sẽ được ẩn khỏi mọi trang. Dữ liệu được giữ lại và khôi phục được ở mục Đã xóa.
          {record.kind === "ticket" ? " Người gửi nhận được thông báo kèm lý do." : record.kind === "booking" ? " Người đặt nhận được thông báo kèm lý do." : ""}
        </p>
        <div className="campus-field">
          <label htmlFor="record-reason">Lý do xóa</label>
          <textarea id="record-reason" data-autofocus value={reason} onChange={(event) => { setReason(event.target.value); setError(""); }} maxLength={300} rows={3} aria-invalid={Boolean(error) || undefined} />
          <small>Lý do được ghi vào nhật ký.</small>
        </div>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <div className="campus-sheet-foot">
          <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onClose}>Quay lại</button>
          <button type="submit" className="btn-danger" disabled={busy}>{busy ? "Đang xóa…" : `Xóa ${record.kind_label.toLowerCase()}`}</button>
        </div>
      </form>
    </AccessibleDialog>
  );
}
