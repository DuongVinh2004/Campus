"use client";
import { SettingsNavigation } from "@/components/shared/SettingsNavigation";
import { AppShell } from "@/components/AppShell";
import { MemoryCenter } from "@/features/memory/MemoryCenter";
import { useT } from "@/lib/i18n";
export default function MemoryPage() { const t = useT(); return <AppShell activeNav="memory"><div className="campus-settings-page"><header className="campus-page-heading"><div data-eyebrow={t("memory.eyebrow")}><h1>{t("memory.title")}</h1><p>{t("memory.lead")}</p></div></header><SettingsNavigation active="memory" /><MemoryCenter /></div></AppShell>; }
