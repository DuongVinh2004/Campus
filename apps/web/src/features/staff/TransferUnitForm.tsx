"use client";

import React, { useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import { problemMessage, staffApi, type TicketDetail } from "@/lib/campus-ops-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";

/** Send a case to another office. The reason stays internal; the student is told which office now holds it. */
export function TransferUnitForm({ detail, onDone }: { detail: TicketDetail; onDone: (updated: TicketDetail) => void }) {
  const units = Object.entries(detail.units ?? {}).filter(([key]) => key !== detail.unit);
  const [unit, setUnit] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();
  if (!units.length) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!unit || reason.trim().length < 5) return;
    if (!(await confirm({ title: "Chuyển hồ sơ sang đơn vị khác?", description: "Hồ sơ rời khỏi hàng chờ của bạn; sinh viên được báo tên đơn vị mới.",
      details: [{ label: "Hồ sơ", value: detail.code }, { label: "Đơn vị nhận", value: detail.units?.[unit] ?? unit }, { label: "Lý do (nội bộ)", value: reason.trim() }],
      confirmLabel: "Chuyển hồ sơ" }))) return;
    setBusy(true); setError(null);
    try {
      const updated = await staffApi.transfer(detail.id, unit, reason.trim());
      setUnit(""); setReason("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      onDone(updated);
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-2 border-t border-[var(--border-color)] pt-4" data-testid="staff-transfer-form">
      <h3 className="text-sm font-semibold text-[var(--text-primary)]">Chuyển sang đơn vị khác</h3>
      <p className="text-xs text-[var(--text-secondary)]">
        Đang ở: <strong className="text-[var(--text-primary)]">{detail.unit_label ?? "—"}</strong>. Hồ sơ sẽ trở về hàng chờ của đơn vị
        nhận, không còn người phụ trách; hạn xử lý không đổi. Sinh viên được báo tên đơn vị mới, lý do chỉ cán bộ thấy.
      </p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <label className="sr-only" htmlFor="staff-transfer-unit">Đơn vị nhận</label>
        <select id="staff-transfer-unit" value={unit} onChange={(e) => setUnit(e.target.value)} disabled={busy}
          className="min-h-[44px] rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-3 text-sm">
          <option value="">Chọn đơn vị nhận…</option>
          {units.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <label className="sr-only" htmlFor="staff-transfer-reason">Lý do chuyển</label>
        <input id="staff-transfer-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} disabled={busy}
          placeholder="Lý do (bắt buộc, ít nhất 5 ký tự)"
          className="min-h-[44px] flex-1 rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-3 text-sm" />
        <button type="submit" data-testid="staff-transfer-submit" disabled={busy || !unit || reason.trim().length < 5}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-4 text-sm font-medium disabled:opacity-50">
          <ArrowRightLeft className="h-4 w-4" aria-hidden="true" /> Chuyển
        </button>
      </div>
      {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
    </form>
  );
}
