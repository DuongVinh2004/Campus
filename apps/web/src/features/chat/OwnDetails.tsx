"use client";

import { useEffect, useState } from "react";
import { UserRound } from "lucide-react";
import { accountApi } from "../../lib/account-api";
import { useShellRole } from "../../lib/shell-actor";
import { useT } from "../../lib/i18n";
import "@/lib/i18n/chat";
import { asksWho } from "./chat-text";

const NAMES_COHORT = /\bK\s?\d{2,3}\b|(?:khóa|khoá|khoa)\s+\d{2,3}\b/i;

/** The assistant asks which cohort and programme a question is about, and the school already knows: offer to ask again with the student's own.
 *  Nothing of the profile is written anywhere before the student presses, and what is sent is the question as they see it. */
export function OwnDetails({ asked, answer, waiting, onAsk }: { asked: string; answer: string; waiting: boolean; onAsk: (question: string) => void }) {
  const t = useT();
  const student = useShellRole() === "STUDENT";
  const wants = asksWho(answer);
  const wanted = student && (wants.cohort || wants.program);
  const [own, setOwn] = useState<{ cohort: string; program: string } | null>(null);
  useEffect(() => {
    if (!wanted) return;
    let alive = true;
    accountApi.profile().then(me => {
      const value = (key: string) => me.place.find(item => item.key === key)?.value ?? "";
      if (alive) setOwn({ cohort: value("cohort"), program: value("program_code") });
    }).catch(() => undefined);  // without the profile the question stays open, as before
    return () => { alive = false; };
  }, [wanted]);
  if (!wanted || !own) return null;
  const who = [wants.cohort && !NAMES_COHORT.test(asked) && own.cohort, wants.program && own.program && `ngành ${own.program}`].filter(Boolean).join(", ");
  if (!who || asked.includes(who)) return null;
  return <div className="chat-asks" role="group" aria-label={t("chatOwn.ask", { who })}>
    <button type="button" disabled={waiting} onClick={() => onAsk(`${asked.trim()} (${who})`)}><UserRound size={18} aria-hidden="true" />{t("chatOwn.ask", { who })}</button>
    <small>{t("chatOwn.why")}</small>
  </div>;
}
