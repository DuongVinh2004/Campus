"use client";

import Link from "@/components/shared/PageLink";
import { ArrowRight, BadgeCheck, FolderOpen, GraduationCap, LifeBuoy, ListChecks, MessageCircleQuestion } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import { useFeature } from "@/lib/features";
import { useT, type MessageKey } from "@/lib/i18n";
import type { ServiceKind } from "../../lib/data/api/service-gateway";

// Text lives in lib/i18n: the English interface showed these cards in Vietnamese.
const services = [
  { key: "certificate", title: "svc.certTitle", description: "svc.certDesc", needs: "svc.certNeeds", icon: BadgeCheck, area: "services" },
  { key: "GRADE_APPEAL", title: "svc.appealTitle", description: "svc.appealDesc", needs: "svc.appealNeeds", icon: GraduationCap, area: "grades" },
  { key: "GENERAL_SUPPORT", title: "svc.supportTitle", description: "svc.supportDesc", needs: "svc.supportNeeds", icon: LifeBuoy, area: "schedule" },
] as const satisfies readonly { key: string; title: MessageKey; description: MessageKey; needs: MessageKey; icon: unknown; area: string }[];

/** `authenticated` means a student who can prepare requests; `signedIn` an account of another role, which only browses (no
 * sign-in prompts for someone already signed in). */
export function ServiceCatalog({ onChoose, authenticated, signedIn = false, loading = false, onCertificate }: { onChoose: (kind: ServiceKind) => void; authenticated: boolean; signedIn?: boolean; loading?: boolean; onCertificate?: () => void }) {
  const t = useT();
  const guided = useFeature("agent.procedures");
  const action = (item: typeof services[number]) => {
    // One name per service: a screen reader listed three identical buttons.
    const look = (key: MessageKey) => ({ className: "fluent-btn-secondary", "aria-label": `${t(key)}: ${t(item.title)}`, children: <>{t(key)}<ArrowRight size={18} aria-hidden="true" /></> });
    if (!authenticated && (signedIn || loading)) return null;
    if (!authenticated) return <Link href="/login?redirect=%2Fservices" {...look("svc.login")} />;
    // Three services of equal weight: none of them is the one thing to do here, so none is the solid button.
    if (item.key === "certificate" && !onCertificate) return <Link href="/tickets?new=1" {...look("svc.create")} />;
    return <button type="button" {...look("svc.create")} onClick={() => (item.key === "certificate" ? onCertificate?.() : onChoose(item.key as ServiceKind))} />;
  };
  return (
    <div className="services">
      <ul className="services-list">
        {services.map((item) => (
          <li key={item.key} className="campus-panel">
            <AreaIcon icon={item.icon} area={item.area} size={24} />
            <div>
              <h2>{t(item.title)}</h2>
              <p>{t(item.description)}</p>
              <p className="services-needs"><strong>{t("svc.needs")}</strong> {t(item.needs)}</p>
            </div>
            {action(item)}
          </li>
        ))}
      </ul>
      <div className="services-more">
        {authenticated && guided && (
          <Link href="/services/procedures">
            <ListChecks size={20} aria-hidden="true" /><span><strong>{t("svc.guided")}</strong><small>{t("svc.guidedHelp")}</small></span><ArrowRight size={18} aria-hidden="true" />
          </Link>
        )}
        {(authenticated || !(signedIn || loading)) && (
          <Link href={authenticated ? "/tickets" : "/login?redirect=%2Ftickets"}>
            <FolderOpen size={20} aria-hidden="true" /><span><strong>{t("svc.history")}</strong><small>{t("svc.historyHelp")}</small></span><ArrowRight size={18} aria-hidden="true" />
          </Link>
        )}
        <Link href="/chat">
          <MessageCircleQuestion size={20} aria-hidden="true" /><span><strong>{t("svc.notFound")}</strong><small>{t("svc.notFoundHelp")}</small></span><ArrowRight size={18} aria-hidden="true" />
        </Link>
      </div>
    </div>
  );
}
