"use client";
import { PageMark } from "@/components/brand/page-mark";
import { PathIcon } from "@/components/brand/path-icon";
import Link from "@/components/shared/PageLink";
import { ChevronRight, CircleHelp } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useFeatureCheck, usePageOpen } from "@/lib/features";
import { useLanguage } from "@/lib/i18n";
import { useShellRole } from "@/lib/shell-actor";
import { ACCOUNT, ASSISTANT, BY_ROLE, read, type Step } from "./help-content";

function Steps({ title, steps }: { title: string; steps: Step[] }) {
  const open = usePageOpen();
  return (
    <section className="campus-panel">
      <h2>{title}</h2>
      <ul className="campus-choices">
        {steps.filter(step => !step.href || open(step.href)).map(step => {
          const words = <span><strong>{step.title}</strong><small>{step.text}</small></span>;
          return <li key={step.title}>{step.href ? <Link href={step.href}><PathIcon href={step.href} fallback={step.icon ?? CircleHelp} area="help" />{words}<ChevronRight size={20} aria-hidden="true" /></Link> : <div><PathIcon href={step.href} fallback={step.icon ?? CircleHelp} area="help" />{words}</div>}</li>;
        })}
      </ul>
    </section>
  );
}

function Help() {
  const { language, t } = useLanguage();
  const role = useShellRole();
  const on = useFeatureCheck();
  const mine = role ? BY_ROLE[role] : undefined;
  return (
    <>
      {mine && <Steps title={t("help.yours")} steps={read(mine, language, on)} />}
      <Steps title={t("help.assistant")} steps={read(ASSISTANT, language)} />
      <Steps title={t("help.account")} steps={read(ACCOUNT, language)} />
    </>
  );
}

/** Short answers for the person who is signed in, and for someone who cannot sign in. Open to everyone. */
export function HelpPage() {
  const { t } = useLanguage();
  return (
    <AppShell activeNav="help">
      <div className="campus-page campus-narrow">
        <header className="campus-page-heading"><div><h1><PageMark />{t("nav.help")}</h1><p>{t("help.lead")}</p></div></header>
        <div className="privacy help-columns"><Help /></div>
      </div>
    </AppShell>
  );
}
