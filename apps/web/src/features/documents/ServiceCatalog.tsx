"use client";

import { useState } from "react";
import Link from "next/link";
import { BadgeCheck, BookOpen, Headphones, Search, ArrowRight, History, HelpCircle } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import type { ServiceKind } from "../../lib/data/api/service-gateway";

// Text lives in lib/i18n: the English interface showed these cards in Vietnamese.
const services = [
  { key: "certificate", title: "svc.certTitle", category: "svc.catCert", description: "svc.certDesc", icon: BadgeCheck },
  { key: "GRADE_APPEAL", title: "svc.appealTitle", category: "svc.catExam", description: "svc.appealDesc", icon: BookOpen },
  { key: "GENERAL_SUPPORT", title: "svc.supportTitle", category: "svc.catSupport", description: "svc.supportDesc", icon: Headphones },
] as const satisfies readonly { key: string; title: MessageKey; category: MessageKey; description: MessageKey; icon: unknown }[];
const ALL = "all";

/** `authenticated` means a student who can prepare requests; `signedIn` an account of another role, which only browses (no
 * sign-in prompts for someone already signed in). */
export function ServiceCatalog({ onChoose, onHistory, authenticated, signedIn = false, onCertificate, preparationOnly = false }: { onChoose: (kind: ServiceKind) => void; onHistory: () => void; authenticated: boolean; signedIn?: boolean; onCertificate?: () => void; preparationOnly?: boolean }) {
  const t = useT();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<string>(ALL);
  const categories = [ALL, ...new Set(services.map(item => item.category))];
  const visible = services.filter(item => (category === ALL || item.category === category) && `${t(item.title)} ${t(item.category)}`.toLocaleLowerCase("vi").includes(query.toLocaleLowerCase("vi")));
  const describe = (item: typeof services[number]) => preparationOnly && item.key === "GRADE_APPEAL" ? t("svc.appealPrep")
    : preparationOnly && item.key === "GENERAL_SUPPORT" ? t("svc.supportPrep") : t(item.description);
  return <div className="campus-service-catalog space-y-6">
    <section className="campus-catalog-intro"><span className="campus-catalog-icon"><BadgeCheck size={24} /></span><div><h2>{t("svc.heading")}</h2><p>{preparationOnly ? t("svc.introPrep") : t("svc.intro")}</p></div></section>
    <div className="campus-catalog-tools"><label className="campus-catalog-search"><Search size={18} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder={t("svc.filter")} aria-label={t("svc.search")} /></label><div>{authenticated ? <button type="button" className="fluent-btn-secondary" onClick={onHistory}><History size={16} />{t("svc.history")}</button> : signedIn ? null : <Link href="/login?redirect=%2Ftickets" className="fluent-btn-secondary"><History size={16} />{t("svc.history")}</Link>}<Link href="/chat" className="fluent-btn-secondary"><HelpCircle size={16} />{t("svc.guide")}</Link></div></div>
    <div className="campus-filter-chips" role="group" aria-label={t("svc.groups")}>{categories.map(value => <button key={value} type="button" aria-pressed={category === value} onClick={() => setCategory(value)}>{value === ALL ? t("svc.all") : t(value as MessageKey)}<span>{value === ALL ? services.length : services.filter(item => item.category === value).length}</span></button>)}</div>
    <div className="campus-catalog-grid">{visible.map(item => <article key={item.key} className="campus-catalog-card"><div className="campus-catalog-card-top"><span><item.icon size={23} /></span><small>{t(item.category)}</small></div><h3>{t(item.title)}</h3><p>{describe(item)}</p><footer><span>{t("svc.checkSource")}</span>{!authenticated && signedIn ? <span className="text-sm font-medium text-[var(--text-secondary)]">{t("svc.studentOnly")}</span> : !authenticated ? <Link href="/login" className="fluent-btn-primary">{t("svc.login")}<ArrowRight size={16} /></Link> : item.key === "certificate" && !onCertificate ? <Link href="/tickets?new=1" className="fluent-btn-primary">{t("svc.create")}<ArrowRight size={16} /></Link> : <button type="button" className="fluent-btn-primary" onClick={() => item.key === "certificate" ? onCertificate?.() : onChoose(item.key as ServiceKind)}>{preparationOnly ? t("svc.prepare") : t("svc.create")}<ArrowRight size={16} /></button>}</footer></article>)}</div>
    {!visible.length && <div className="campus-panel text-center" role="status">{t("svc.none")}</div>}
    <aside className="campus-catalog-help"><HelpCircle size={24} /><div><strong>{t("svc.notFound")}</strong><p>{t("svc.notFoundHelp")}</p></div><Link href="/chat" className="fluent-btn-secondary">{t("svc.ask")}<ArrowRight size={16} /></Link></aside>
  </div>;
}
