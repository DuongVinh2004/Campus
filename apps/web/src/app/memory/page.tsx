"use client";
import { PageMark } from "@/components/brand/page-mark";
import { AppShell } from "@/components/AppShell";
import { MemoryCenter } from "@/features/memory/MemoryCenter";
import { useT } from "@/lib/i18n";

export default function MemoryPage() {
  const t = useT();
  return (
    <AppShell activeNav="memory">
      <div className="campus-page campus-narrow">
        <header className="campus-page-heading"><div><h1><PageMark />{t("memory.title")}</h1><p>{t("memory.lead")}</p></div></header>
        <MemoryCenter />
      </div>
    </AppShell>
  );
}
