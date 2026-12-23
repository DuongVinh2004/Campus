"use client";

import React from "react";
import { AdminOverviewPanel } from "../../features/admin/AdminOverviewPanel";
import { OperationsPanel } from "../../features/admin/OperationsPanel";
import { AuditLogPanel } from "../../features/admin/AuditLogPanel";
import { AccountsPanel } from "../../features/admin/AccountsPanel";
import { RecordsPanel } from "../../features/admin/RecordsPanel";
import { OPS_ENABLED } from "../../lib/campus-ops-api";

// Every number on this page comes from the operations API. When that API is not part of the build there is nothing
// true to show, so the page says so instead of drawing sample figures (an earlier version showed invented KPIs).
export default function AdminDashboardPage() {
  if (!OPS_ENABLED) {
    return (
      <div className="campus-page">
        <section role="status" className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6">
          <h1 className="text-lg font-bold text-[var(--text-primary)]">Tổng quan quản trị</h1>
          <p className="mt-2 text-sm text-[var(--text-secondary)]">
            Bản dựng này chưa bật dịch vụ vận hành (hồ sơ, phòng, lịch), nên chưa có số liệu để hiển thị.
          </p>
        </section>
      </div>
    );
  }
  return (
    <div className="campus-page space-y-6">
      <AdminOverviewPanel />
      <AuditLogPanel />
      <AccountsPanel />
      <RecordsPanel />
      <OperationsPanel />
    </div>
  );
}
