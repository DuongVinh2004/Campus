"use client";

import { LoadProblem } from "@/features/home/loaded";
import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { CircleCheck, Clock3, EyeOff } from "lucide-react";
import { useT, type MessageKey } from "../../lib/i18n";
import { nudgesApi, type NudgeItem } from "../../lib/nudges-api";
import { useFeature } from "../../lib/features";
import { problemMessage } from "../../lib/campus-ops-api";
import { useShellActor } from "../../lib/shell-actor";
import { whenIn } from "../../lib/vn-date";

// The four levels the engine sends (application/proactive/engine.py, URGENCIES).
const URGENCY_KEY: Record<string, MessageKey> = { CRITICAL: "tasks.CRITICAL", HIGH: "tasks.HIGH", NORMAL: "tasks.NORMAL", LOW: "tasks.LOW" };
// The kinds a person can switch, in this order; kinds without a signal source yet (POLICY_CHANGE, TRACKED_ITEM) are not offered.
const KIND_KEY: Record<string, MessageKey> = {
  EXAM: "tasks.kind.EXAM", TICKET_NEED_INFO: "tasks.kind.TICKET_NEED_INFO", ANNOUNCEMENT_ACK: "tasks.kind.ANNOUNCEMENT_ACK", ANNOUNCEMENT_URGENT_UNREAD: "tasks.kind.ANNOUNCEMENT_URGENT_UNREAD",
  EXIT_TICKET_CLOSING: "tasks.kind.EXIT_TICKET_CLOSING", PRACTICE_DUE: "tasks.kind.PRACTICE_DUE", PROCEDURE_DRAFT: "tasks.kind.PROCEDURE_DRAFT",
};
/** What reaches everyone. Exams, cases, exit tickets, practice and procedures are signals of a student's own work. */
const SHARED_KINDS = ["ANNOUNCEMENT_ACK", "ANNOUNCEMENT_URGENT_UNREAD"];
/** The reason already says when for the other kinds with a deadline. */
const SHOWS_DUE = ["ANNOUNCEMENT_ACK", "PROCEDURE_DRAFT"];

/** Which reminders can reach this person. Roles not known yet: all of them. */
export function nudgeKindsFor(roles: readonly string[] | undefined): string[] {
  return !roles?.length || roles.includes("STUDENT") ? Object.keys(KIND_KEY) : SHARED_KINDS;
}

/** The switches still being saved, also those of a panel that was closed meanwhile: one opened again waits for them. */
const saving = new Set<Promise<void>>();

/** Which kinds of reminders reach this person, and the morning summary when that feature is on. Saved per switch. */
export function NudgePreferences({ defaultOpen = false, roles }: { defaultOpen?: boolean; roles?: readonly string[] }) {
  const t = useT();
  const digestOn = useFeature("proactive.digest");
  const [prefs, setPrefs] = useState<Record<string, boolean> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const server = useRef<Record<string, boolean>>({}), turns = useRef<Record<string, number>>({}), line = useRef<Record<string, Promise<void>>>({});
  useEffect(() => {
    Promise.all(saving).then(() => nudgesApi.preferences()).then(r => { server.current = r.preferences; setPrefs(r.preferences); }).catch(e => setError(problemMessage(e, t("remind.loadFailed"))));
  }, [t]);
  // An answer speaks for its own switch only: another may have been turned meanwhile. The same one turned twice is saved in that order.
  const change = (kind: string, enabled: boolean) => {
    const turn = turns.current[kind] = (turns.current[kind] ?? 0) + 1;
    setPrefs(now => now && { ...now, [kind]: enabled }); setSaved(false); setError(null);
    const sent = line.current[kind] = (line.current[kind] ?? Promise.resolve()).then(async () => {
      try {
        const r = await nudgesApi.setPreferences({ [kind]: enabled });
        server.current = { ...server.current, [kind]: r.preferences[kind] ?? enabled };
      } catch (e) { setError(problemMessage(e, t("remind.saveFailed"))); }
      if (turns.current[kind] === turn) setPrefs(now => now && { ...now, [kind]: server.current[kind] });
      saving.delete(sent);
      setSaved(!saving.size); // "saved" speaks for all of them
    });
    saving.add(sent);
  };
  const kinds = [...nudgeKindsFor(roles), ...(digestOn ? ["DIGEST"] : [])];
  const body = <>
    {error && <p role="alert" className="campus-field-error">{error}</p>}
    {!prefs ? (!error && <p role="status">{t("remind.loading")}</p>) : (
      <ul>
        {kinds.map(kind => (
          <li key={kind}>
            <label htmlFor={`nudge-${kind}`}><strong>{t(kind === "DIGEST" ? "remind.digest" : KIND_KEY[kind])}</strong>{kind === "DIGEST" && <small id="nudge-digest-help">{t("remind.digestHelp")}</small>}</label>
            <input id={`nudge-${kind}`} type="checkbox" role="switch" className="campus-switch" checked={Boolean(prefs[kind])} aria-describedby={kind === "DIGEST" ? "nudge-digest-help" : undefined} onChange={e => change(kind, e.target.checked)} />
          </li>
        ))}
      </ul>
    )}
    {saved && !error && <p role="status" className="case-ok">{t("remind.saved")}</p>}
  </>;
  // In the settings sheet the switches stand open under their own heading; on the home page they stay folded.
  if (defaultOpen) return <section className="switches" aria-labelledby="nudge-heading"><h3 id="nudge-heading">{t("remind.title")}</h3><p>{t("remind.lead")}</p>{body}</section>;
  return <details className="today-preferences switches"><summary>{t("remind.options")}</summary>{body}</details>;
}

/** "Việc cần làm hôm nay": computed live from the person's own signals; hide and snooze act on one item at a time.
 *  Hiding says "hidden", not "done": only the source knows that a notice was confirmed or a case answered.
 *  `quiet` (roles with few signals): nothing at all while loading, on failure or when there is nothing to do. */
export function TodayTasks({ quiet = false }: { quiet?: boolean }) {
  const t = useT();
  const roles = useShellActor()?.roles;
  const [items, setItems] = useState<NudgeItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<string | null>(null); // the list itself could not be loaded
  const [removed, setRemoved] = useState<{ key: string; title: string; text: MessageKey } | null>(null);  // the last item pressed away, for "undo"

  const load = useCallback(() => {
    nudgesApi.today().then(r => { setItems(r.items); setError(null); setUnread(null); }).catch(e => setUnread(problemMessage(e, t("tasks.loadFailed"))));
  }, [t]);
  useEffect(load, [load]);

  const act = async (action: () => Promise<unknown>, after: typeof removed) => {
    try { await action(); setRemoved(after); load(); } catch (e) { setError(problemMessage(e, t("tasks.actFailed"))); }
  };

  if (quiet && !removed && !items?.length) return null;
  return (
    <section aria-labelledby="today-tasks-title" className="campus-panel today-panel">
      <header><h2 id="today-tasks-title">{t("tasks.title")}</h2></header>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {unread ? <LoadProblem text={unread} onRetry={load} /> : !items && <p role="status" className="today-empty">{t("tasks.loading")}</p>}
      {removed && (
        <p className="today-undo" role="status">
          <span>{t(removed.text, { title: removed.title })}</span>
          <button type="button" className="campus-text-button" onClick={() => void act(() => nudgesApi.restore(removed.key), null)}>{t("tasks.undo")}</button>
        </p>
      )}
      {items && items.length === 0 && !error && !unread && <p className="today-empty"><CircleCheck size={20} aria-hidden="true" />{t("tasks.empty")}</p>}
      {items && items.length > 0 && (
        <ul className="today-tasks">
          {items.map(item => (
            <li key={item.key} data-urgency={item.urgency}>
              <div className="today-task-text">
                <p className="today-task-kind"><strong>{t(URGENCY_KEY[item.urgency] ?? "tasks.LOW")}</strong><span>{t(KIND_KEY[item.kind] ?? "tasks.kind.other")}</span></p>
                {item.link ? <Link plain href={item.link} className="today-task-title">{item.title}</Link> : <span className="today-task-title">{item.title}</span>}
                <small>{item.reason}</small>
                {item.due_at && SHOWS_DUE.includes(item.kind) && <small className="today-task-due">{t("tasks.due", { when: whenIn(item.due_at, t) })}</small>}
                <div className="today-task-actions">
                  <button type="button" onClick={() => void act(() => nudgesApi.done(item.key), { key: item.key, title: item.title, text: "tasks.hideNote" })}><EyeOff size={16} aria-hidden="true" />{t("tasks.hide")}<span className="sr-only">: {item.title}</span></button>
                  <button type="button" onClick={() => void act(() => nudgesApi.snooze(item.key, 24), { key: item.key, title: item.title, text: "tasks.snoozeNote" })}><Clock3 size={16} aria-hidden="true" />{t("tasks.snooze")}<span className="sr-only">: {item.title}</span></button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!quiet && <NudgePreferences roles={roles} />}
    </section>
  );
}
