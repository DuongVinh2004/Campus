import React from "react";
import Link from "next/link";
import { RoleGate } from "../../components/Forbidden";

export const ADMIN_TABS = [
  { key: "figures", label: "Số liệu" },
  { key: "log", label: "Nhật ký" },
  { key: "accounts", label: "Tài khoản" },
  { key: "system", label: "Máy chủ" },
] as const;
export type AdminTab = (typeof ADMIN_TABS)[number]["key"];
export const adminTabOf = (value: string | null): AdminTab => ADMIN_TABS.find((tab) => tab.key === value)?.key ?? "figures";

/** Administration is for these two roles (UAM admin.overview); the API refuses everyone else. */
export function AdminOnly({ children }: { children: React.ReactNode }) {
  return <RoleGate roles={["SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"]} who="quản trị viên">{children}</RoleGate>;
}

/** The parts of administration. The feature switches are a page of their own, so theirs is a link; from there, so are the rest. */
export function AdminTabs({ current, onTab }: { current: AdminTab | "features"; onTab?: (tab: AdminTab) => void }) {
  return (
    <nav className="campus-segments adm-tabs" aria-label="Các phần quản trị">
      {ADMIN_TABS.map(({ key, label }) => onTab
        ? <button key={key} type="button" aria-current={current === key ? "page" : undefined} onClick={() => onTab(key)}>{label}</button>
        : <Link key={key} href={key === "figures" ? "/admin" : `/admin?tab=${key}`}>{label}</Link>)}
      <Link href="/admin/features" aria-current={current === "features" ? "page" : undefined}>Tính năng</Link>
    </nav>
  );
}
