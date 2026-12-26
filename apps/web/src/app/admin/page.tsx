"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { useEffect, useState } from "react";
import { AdminOverviewPanel } from "../../features/admin/AdminOverviewPanel";
import { OperationsPanel } from "../../features/admin/OperationsPanel";
import { AuditLogPanel } from "../../features/admin/AuditLogPanel";
import { AccountsPanel } from "../../features/admin/AccountsPanel";
import { RecordsPanel } from "../../features/admin/RecordsPanel";
import { PrivacyDeskPanel } from "../../features/admin/PrivacyDeskPanel";
import { RoleGate } from "../../components/Forbidden";
import { AdminOnly, AdminTabs, adminTabOf, type AdminTab } from "../../features/admin/AdminTabs";
import { leaveBy } from "../../components/shared/unsaved";
import { OPS_ENABLED } from "../../lib/campus-ops-api";

// Every number on this page comes from the operations API. When that API is not part of the build there is nothing
// true to show, so the page says so instead of drawing sample figures (an earlier version showed invented KPIs).
export default function AdminDashboardPage() {
  const [tab, setTab] = useState<AdminTab>("figures");
  const [actor, setActor] = useState<{ id: string; name: string } | null>(null);
  useEffect(() => { setTab(adminTabOf(new URLSearchParams(window.location.search).get("tab"))); }, []);
  const go = (next: AdminTab) => {
    setTab(next);
    window.history.replaceState(null, "", next === "figures" ? "/admin" : `/admin?tab=${next}`);
  };

  return (
    <div className="campus-page">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />Tổng quan vận hành</h1>
          {!OPS_ENABLED && <p role="status">Bản dựng này chưa bật dịch vụ vận hành (hồ sơ, phòng, lịch), nên chưa có số liệu để hiển thị.</p>}
        </div>
      </header>
      {OPS_ENABLED && (
        <AdminOnly>
          <AdminTabs current={tab} onTab={(next) => { const show = () => { setActor(null); go(next); }; if (next === tab) show(); else void leaveBy(show); }} />
          {tab === "figures" && <AdminOverviewPanel onShowLog={() => go("log")} />}
          {tab === "log" && <AuditLogPanel key={actor?.id} person={actor} />}
          {tab === "accounts" && <AccountsPanel onShowLog={(id, name) => void leaveBy(() => { setActor({ id, name }); go("log"); })} />}
          {tab === "records" && <RoleGate roles={["SYSTEM_ADMIN"]} who="quản trị hệ thống"><RecordsPanel /></RoleGate>}
          {tab === "privacy" && <RoleGate roles={["SYSTEM_ADMIN"]} who="quản trị hệ thống"><PrivacyDeskPanel /></RoleGate>}
          {tab === "system" && <OperationsPanel />}
        </AdminOnly>
      )}
    </div>
  );
}
