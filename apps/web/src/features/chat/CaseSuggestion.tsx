"use client";

import React from "react";
import { FileText } from "lucide-react";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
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
    <aside aria-label={t("case.label")} data-testid="case-suggestion" className="chat-next">
      <FileText size={20} aria-hidden="true" />
      <div><strong>{t(kind === "GRADE_APPEAL" ? "case.appeal" : "case.certificate")}</strong><p>{t("case.hint")}</p></div>
      <button type="button" onClick={() => onPrepare(kind)} className="fluent-btn-primary">{t(kind === "GRADE_APPEAL" ? "case.appealCta" : "case.certificateCta")}</button>
    </aside>
  );
}
