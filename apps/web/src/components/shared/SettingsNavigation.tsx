"use client";

import Link from "@/components/shared/PageLink";
import { ShieldCheck, Brain, Bell } from "lucide-react";
import { useT } from "@/lib/i18n";

// Text in lib/i18n: the English interface showed these tabs in Vietnamese (audit 2026-12-17).
export function SettingsNavigation({ active }: { active: "privacy" | "memory" | "notifications" }) {
  const t = useT();
  return <nav className="campus-settings-tabs" aria-label={t("settings.tabs")}>{[
    { key: "privacy", href: "/privacy", label: t("settings.privacy"), icon: ShieldCheck },
    { key: "memory", href: "/memory", label: t("settings.memory"), icon: Brain },
    { key: "notifications", href: "/notifications", label: t("settings.notifications"), icon: Bell },
  ].map(item => <Link key={item.key} href={item.href} aria-current={active === item.key ? "page" : undefined}><item.icon size={17} />{item.label}</Link>)}</nav>;
}
