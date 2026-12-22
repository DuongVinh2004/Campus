import React, { useEffect, useRef } from "react";
import Link from "next/link";
import { RoleGate } from "../../components/Forbidden";
import { shellAllows, useShellActor } from "../../lib/shell-actor";

export const ADMIN_TABS = [
  { key: "figures", label: "Số liệu" },
  { key: "log", label: "Nhật ký" },
  { key: "accounts", label: "Tài khoản" },
  { key: "records", label: "Xóa, khôi phục" },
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
  // Deleting and restoring records is for the system administrator (UAM admin.records).
  const mayRestore = shellAllows(useShellActor(), ["SYSTEM_ADMIN"]) !== false;
  const bar = useRef<HTMLElement>(null);
  // On a phone the row scrolls sideways: the part that is open is brought into view.
  useEffect(() => {
    const open = bar.current?.querySelector<HTMLElement>("[aria-current=page]");
    if (open && bar.current) bar.current.scrollLeft = open.offsetLeft - bar.current.clientWidth / 2 + open.offsetWidth / 2;
  }, [current, mayRestore]);
  return (
    <nav ref={bar} className="campus-segments adm-tabs" aria-label="Các phần quản trị">
      {ADMIN_TABS.filter(({ key }) => key !== "records" || mayRestore).map(({ key, label }) => onTab
        ? <button key={key} type="button" aria-current={current === key ? "page" : undefined} onClick={() => onTab(key)}>{label}</button>
        : <Link key={key} href={key === "figures" ? "/admin" : `/admin?tab=${key}`}>{label}</Link>)}
      <Link href="/admin/features" aria-current={current === "features" ? "page" : undefined}>Tính năng</Link>
    </nav>
  );
}
