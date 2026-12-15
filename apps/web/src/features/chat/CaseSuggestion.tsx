"use client";

import React from "react";
import { ArrowRight, FileText } from "lucide-react";
import { useT } from "@/lib/i18n";
import { useFeature } from "../../lib/features";
import { caseIntent, type CaseKind } from "./case-intent";

/**
 * Under an answer whose question asks the university to do something (a grade appeal, a student certificate): one step to a
 * case form already filled from the question. Nothing is sent from here; the form shows a preview and asks for confirmation.
 * Hidden where the guided procedure card ("Làm thủ tục") is on, so a student never sees two ways to start the same request.
 */
export function CaseSuggestion({ question, onPrepare }: { question: string; onPrepare: (kind: CaseKind) => void }) {
  const t = useT();
  const procedures = useFeature("agent.procedures");
  const kind = caseIntent(question);
  if (!kind || procedures) return null;
  return (
    <aside aria-label={t("case.label")} data-testid="case-suggestion"
      className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50/70 p-3 text-sm dark:border-blue-900/60 dark:bg-blue-950/30">
      <div className="flex min-w-0 items-start gap-2.5">
        <FileText className="mt-0.5 h-4 w-4 shrink-0 text-blue-700 dark:text-blue-300" aria-hidden="true" />
        <div className="min-w-0">
          <p className="m-0 font-medium text-slate-900 dark:text-slate-100">{t(kind === "GRADE_APPEAL" ? "case.appeal" : "case.certificate")}</p>
          <p className="m-0 text-xs text-slate-600 dark:text-slate-300">{t("case.hint")}</p>
        </div>
      </div>
      <button type="button" onClick={() => onPrepare(kind)} className="fluent-btn-primary inline-flex min-h-[40px] items-center gap-1.5 text-xs">
        {t(kind === "GRADE_APPEAL" ? "case.appealCta" : "case.certificateCta")}<ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </aside>
  );
}
