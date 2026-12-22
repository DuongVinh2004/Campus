"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RotateCcw, Search, Trash2 } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { adminApi, problemMessage, type AdminRecord, type AdminRecordKind } from "@/lib/campus-ops-api";

const when = (iso: string) => new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
const nameOf = (r: AdminRecord) => [r.code, r.title].filter(Boolean).join(" · ");

/** Soft delete and restore of business records (UAM admin.records: the system administrator only). */
export function RecordsPanel() {
  const ask = useConfirm();
  const allowed = roleGate(useShellActor(), ["SYSTEM_ADMIN"]) === "call"; // a knowledge administrator opens /admin too
  const [view, setView] = useState<"deleted" | "live">("deleted");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [kinds, setKinds] = useState<AdminRecordKind[]>([]);
  const [items, setItems] = useState<AdminRecord[]>([]);
  const [more, setMore] = useState(false);
  const [state, setState] = useState<"loading" | "ready" | "error" | "hidden">("loading");
  const [message, setMessage] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState<AdminRecord | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const page = await adminApi.records(view, kind, query);
      setKinds(page.kinds); setItems(page.items); setMore(page.more); setState("ready"); setMessage("");
    } catch (error) {
      const status = (error as { status?: number })?.status;
      if (status === 403 || status === 404) { setState("hidden"); return; }
      setState("error"); setMessage(problemMessage(error, "Không tải được danh sách bản ghi."));
    }
  }, [view, kind, query]);

  useEffect(() => { if (allowed) void load(); }, [allowed, load]);
  if (!allowed || state === "hidden") return null;

  const show = (next: "deleted" | "live") => {
    setView(next); setNotice(""); setQ(""); setQuery("");
    // A list of records in use needs its kind; the first one that is deleted here is offered.
    if (next === "live" && !kinds.find((k) => k.kind === kind)?.deletable) setKind(kinds.find((k) => k.deletable)?.kind ?? "");
    if (next === "deleted") setKind("");
  };

  const restore = async (record: AdminRecord) => {
    if (!(await ask({ title: `Khôi phục ${record.kind_label.toLowerCase()}?`, confirmLabel: "Khôi phục",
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

  const remove = async () => {
    if (!pending) return;
    setBusy(true); setMessage("");
    try {
      await adminApi.deleteRecord(pending.kind, pending.id, reason.trim());
      setNotice(`Đã xóa ${nameOf(pending)}. Có thể khôi phục ở mục Đã xóa.`);
      setPending(null); setReason("");
      await load();
    } catch (error) {
      setMessage(problemMessage(error, "Không xóa được."));
    } finally {
      setBusy(false);
    }
  };

  const tab = (value: "deleted" | "live", label: string) => (
    <button type="button" aria-pressed={view === value} onClick={() => show(value)}
      className={`min-h-11 rounded-lg px-4 text-sm font-medium ${view === value
        ? "bg-[var(--color-primary)] text-[var(--color-on-primary)]" : "border border-[var(--border-color)] text-[var(--text-primary)]"}`}>{label}</button>
  );
  const choices = view === "live" ? kinds.filter((k) => k.deletable) : kinds;

  return (
    <section aria-labelledby="records-heading" className="campus-panel space-y-4" data-testid="records-panel">
      <div>
        <h2 id="records-heading" className="text-lg font-semibold text-[var(--text-primary)]">Xóa và khôi phục bản ghi</h2>
        <p className="text-xs text-[var(--text-secondary)]">
          Bản ghi đã xóa được ẩn khỏi mọi trang và khôi phục được. Học phần, buổi học, lịch thi xóa ở trang Đào tạo và khôi phục tại đây.
        </p>
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Loại danh sách">{tab("deleted", "Đã xóa")}{tab("live", "Đang dùng")}</div>
      <form className="flex flex-wrap items-end gap-3" aria-label="Tìm bản ghi" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Loại bản ghi
          <select value={kind} onChange={(e) => setKind(e.target.value)} className="campus-input mt-1 block">
            {view === "deleted" && <option value="">Tất cả</option>}
            {choices.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
          </select>
        </label>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Mã, tên hoặc người gửi
          <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={80} className="campus-input mt-1 block w-64" />
        </label>
        <button type="submit" className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 text-sm font-medium text-[var(--color-on-primary)]">
          <Search className="h-4 w-4" aria-hidden="true" /> Tìm
        </button>
      </form>
      {notice && <p role="status" className="text-sm text-[var(--color-status-success)]">{notice}</p>}
      {message && !pending && <p role="alert" className="text-sm text-[var(--color-danger)]">{message}</p>}
      {state === "loading" && <p role="status" className="text-sm text-[var(--text-secondary)]">Đang tải…</p>}
      {state === "ready" && items.length === 0 && (
        <p className="text-sm text-[var(--text-secondary)]">{view === "deleted" ? "Không có bản ghi nào đã xóa." : "Không tìm thấy bản ghi phù hợp."}</p>
      )}
      {state === "ready" && items.length > 0 && (
        <ul className="divide-y divide-[var(--border-color)]">
          {items.map((r) => (
            <li key={`${r.kind}:${r.id}`} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-medium text-[var(--text-primary)]"><span className="text-[var(--text-secondary)]">{r.kind_label}: </span>{nameOf(r)}</p>
                <p className="text-xs text-[var(--text-secondary)]">{r.note}</p>
                {r.deleted_at && (
                  <p className="text-xs text-[var(--text-secondary)]">
                    Xóa lúc {when(r.deleted_at)}{r.deleted_by ? ` bởi ${r.deleted_by}` : ""}{r.reason ? ` · Lý do: ${r.reason}` : ""}
                  </p>
                )}
              </div>
              {r.deleted_at ? (
                <button type="button" disabled={busy} onClick={() => void restore(r)}
                  className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-[var(--border-color)] px-3 text-sm">
                  <RotateCcw className="h-4 w-4" aria-hidden="true" /> Khôi phục<span className="sr-only"> {nameOf(r)}</span>
                </button>
              ) : (
                <button type="button" disabled={busy} onClick={() => { setPending(r); setReason(""); setMessage(""); setNotice(""); }}
                  className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-[var(--border-color)] px-3 text-sm text-[var(--color-danger)]">
                  <Trash2 className="h-4 w-4" aria-hidden="true" /> Xóa<span className="sr-only"> {nameOf(r)}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {state === "ready" && more && <p className="text-xs text-[var(--text-secondary)]">Chỉ hiện 100 bản ghi mới nhất; hãy tìm theo mã hoặc tên để thu hẹp.</p>}
      {pending && (
        <AccessibleDialog open onClose={() => setPending(null)} labelledBy="record-delete-title" describedBy="record-delete-desc"
          className="relative w-full max-w-md rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 text-[var(--text-primary)] shadow-lg">
          <h3 id="record-delete-title" className="text-lg font-semibold">Xóa {pending.kind_label.toLowerCase()}?</h3>
          <p id="record-delete-desc" className="mt-2 text-sm text-[var(--text-secondary)]">
            {nameOf(pending)} sẽ được ẩn khỏi mọi trang. Dữ liệu được giữ lại và khôi phục được ở mục Đã xóa.
            {(pending.kind === "ticket" || pending.kind === "booking") && " Người gửi nhận được thông báo kèm lý do."}
          </p>
          <label className="mt-4 block text-sm font-medium">Lý do (bắt buộc, được ghi vào nhật ký)
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} rows={3} className="campus-input mt-1 w-full" />
          </label>
          {message && <p role="alert" className="mt-2 text-sm text-[var(--color-danger)]">{message}</p>}
          <div className="mt-6 flex justify-end gap-3">
            <button type="button" className="fluent-btn-secondary" onClick={() => setPending(null)}>Hủy</button>
            <button type="button" disabled={busy || reason.trim().length < 5} onClick={() => void remove()}
              className="btn-danger rounded-lg px-4 py-2 text-sm font-medium">Xóa bản ghi</button>
          </div>
        </AccessibleDialog>
      )}
    </section>
  );
}
