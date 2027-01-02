"use client";
import { PageMark } from "@/components/brand/page-mark";
import { PathIcon } from "@/components/brand/path-icon";
import Link from "@/components/shared/PageLink";
import { ChevronRight, CircleHelp } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useFeatureCheck, usePageOpen } from "@/lib/features";
import { useLanguage } from "@/lib/i18n";
import { useShellActor, useShellRole } from "@/lib/shell-actor";
import { useFlagsSettled } from "@/features/home/loaded";
import { ACCOUNT, ASSISTANT, BY_ROLE, read, type Step } from "./help-content";

/** With this many steps of one's own the first column is full, and the assistant goes to the second; with fewer, it stands under them. */
const FULL = 6;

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
  const actor = useShellActor();
  const settled = useFlagsSettled();
  // Until it is known who reads this and which of their steps are switched on, the place is held: a step that came late would push the others down.
  const asking = (role === null && !!actor && !actor.loaded) || (!!role && !!BY_ROLE[role] && !settled);
  const on = useFeatureCheck();
  const mine = role && BY_ROLE[role] ? read(BY_ROLE[role], language, on) : undefined;
  const assistant = <Steps title={t("help.assistant")} steps={read(ASSISTANT, language)} />, full = (mine?.length ?? 0) >= FULL;
  return (
    <>
      <div>{asking ? <section className="campus-panel help-held" aria-hidden="true">{[0, 1, 2, 3, 4, 5].map(n => <span key={n} className="case-skeleton" />)}</section>
        : <>{mine && <Steps title={t("help.yours")} steps={mine} />}{!full && assistant}</>}</div>
      <div><Steps title={t("help.account")} steps={read(ACCOUNT, language)} />{full && assistant}</div>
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
