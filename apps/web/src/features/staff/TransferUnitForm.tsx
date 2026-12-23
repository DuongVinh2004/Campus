"use client";

import React, { useState } from "react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { problemMessage, staffApi, type TicketDetail } from "@/lib/campus-ops-api";

/** Send a case to another office. The reason stays internal; the student is told which office now holds it. */
export function TransferUnitForm({ detail, onDone }: { detail: TicketDetail; onDone: (updated: TicketDetail) => void }) {
  const units = Object.entries(detail.units ?? {}).filter(([key]) => key !== detail.unit);
  const [unit, setUnit] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field?: "unit" | "reason"; text: string } | null>(null);
  const confirm = useConfirm();
  if (!units.length) return null;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!unit) { setError({ field: "unit", text: "Chọn đơn vị nhận hồ sơ." }); return; }
    if (reason.trim().length < 5) { setError({ field: "reason", text: "Ghi lý do chuyển (ít nhất 5 ký tự) để đơn vị nhận hiểu ngay." }); return; }
    setError(null);
    if (!(await confirm({
      title: "Chuyển hồ sơ sang đơn vị khác?", description: "Hồ sơ sang hàng đợi của đơn vị nhận và chờ người ở đó tiếp nhận. Sinh viên được báo tên đơn vị mới.",
      details: [{ label: "Hồ sơ", value: detail.code }, { label: "Đơn vị nhận", value: detail.units?.[unit] ?? unit }, { label: "Lý do (nội bộ)", value: reason.trim() }],
      confirmLabel: "Chuyển hồ sơ",
    }))) return;
    try {
      setBusy(true);
      const updated = await staffApi.transfer(detail.id, unit, reason.trim());
      window.dispatchEvent(new Event("campus:notifications-changed"));
      onDone(updated);
    } catch (err) {
      setError({ text: problemMessage(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="campus-more desk-more">
      <summary>Chuyển sang đơn vị khác</summary>
      <form onSubmit={(event) => void submit(event)} noValidate className="campus-form" data-testid="staff-transfer-form">
        <p className="desk-note">Hồ sơ về hàng đợi của đơn vị nhận và chưa có người xử lý; hạn không đổi. Sinh viên được báo tên đơn vị mới, còn lý do chỉ cán bộ thấy.</p>
        <div className="campus-field">
          <label htmlFor="staff-transfer-unit">Đơn vị nhận</label>
          <select id="staff-transfer-unit" value={unit} onChange={(event) => { setUnit(event.target.value); setError(null); }} disabled={busy} aria-invalid={error?.field === "unit" || undefined}>
            <option value="">Chọn đơn vị</option>
            {units.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          {error?.field === "unit" && <p role="alert" className="campus-field-error">{error.text}</p>}
        </div>
        <div className="campus-field">
          <label htmlFor="staff-transfer-reason">Lý do chuyển</label>
          <input id="staff-transfer-reason" value={reason} onChange={(event) => { setReason(event.target.value); setError(null); }} maxLength={300} disabled={busy} aria-invalid={error?.field === "reason" || undefined} />
          {error?.field === "reason" && <p role="alert" className="campus-field-error">{error.text}</p>}
        </div>
        {error && !error.field && <p role="alert" className="campus-field-error">{error.text}</p>}
        <button type="submit" data-testid="staff-transfer-submit" className="fluent-btn-secondary" disabled={busy}>{busy ? "Đang chuyển…" : "Chuyển hồ sơ"}</button>
      </form>
    </details>
  );
}
