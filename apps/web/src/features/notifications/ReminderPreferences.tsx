"use client";

import React, { useEffect, useState } from "react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { ApiClient, ApiClientError } from "../../lib/api/client";
import { useFeature } from "../../lib/features";
import { useT, type MessageKey } from "../../lib/i18n";
import { NudgePreferences } from "../proactive/TodayTasks";

type Kind = "exam" | "exit_tickets" | "sources" | "learning";
type Preferences = Record<Kind, boolean>;

const LABELS: Record<Kind, { title: MessageKey; help: MessageKey }> = {
  exam: { title: "remind.exam", help: "remind.examHelp" },
  exit_tickets: { title: "remind.exit", help: "remind.exitHelp" },
  sources: { title: "remind.sources", help: "remind.sourcesHelp" },
  learning: { title: "remind.learning", help: "remind.learningHelp" },
};

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

const MANAGER_ROLES = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"];

/**
 * Exams and exit tickets are a student's own; people who manage knowledge get source reviews. While the proactive reminders are
 * on they take over the student's two (SUPERSEDED_BY in application/features/service.py), so those switches would do nothing.
 * News from a class (new material, an answer) goes to the people in classes while the learning pages are on.
 */
export function reminderKindsFor(roles: readonly string[] | undefined, nudgesOn = false, learningOn = false): Kind[] {
  const kinds: Kind[] = !nudgesOn && (!roles || roles.includes("STUDENT")) ? ["exam"] : [];
  if (!nudgesOn && roles?.includes("STUDENT")) kinds.push("exit_tickets");
  if (learningOn && roles?.some((role) => role === "STUDENT" || role === "LECTURER")) kinds.push("learning");
  if (roles?.some((role) => MANAGER_ROLES.includes(role))) kinds.push("sources");
  return kinds;
}

/** The same switches, choosing which ones to show from the signed-in person's roles. */
export function ReminderPreferencesForMe() {
  const t = useT();
  const nudgesOn = useFeature("proactive.nudges");
  const learningOn = useFeature("learning.core");
  const [roles, setRoles] = useState<string[] | undefined>(undefined);
  const [known, setKnown] = useState(false);
  useEffect(() => {
    let cancelled = false;
    client()
      .get<{ roles?: string[] }>("/v1/users/me")
      .then((me) => !cancelled && setRoles(me.roles))
      .catch(() => undefined) // not identified: the exam switch alone is the safe default
      .finally(() => !cancelled && setKnown(true));
    return () => {
      cancelled = true;
    };
  }, []);
  if (!known) return <ReminderFrame rows={1} />;
  const kinds = reminderKindsFor(roles, nudgesOn, learningOn);
  return <>
    {/* F6: which proactive reminders reach this person (only while the feature is on) */}
    {nudgesOn && <NudgePreferences defaultOpen roles={roles} />}
    {kinds.length > 0 ? <ReminderPreferences kinds={kinds} />
      : !nudgesOn && <section className="switches" aria-labelledby="reminder-none-heading"><h3 id="reminder-none-heading">{t("remind.title")}</h3><p>{t("remind.none")}</p></section>}
  </>;
}

/** The panel as it will look, while it loads: the loaded switches no longer push the page down (audit 2026-12-17, CLS 0.13). */
function ReminderFrame({ rows }: { rows: number }) {
  const t = useT();
  return (
    <section aria-label={t("remind.title")} className="switches">
      <p role="status" className="sr-only">{t("remind.loading")}</p>
      <ul aria-hidden="true">{Array.from({ length: rows }, (_, i) => <li key={i}><span className="campus-skeleton" /></li>)}</ul>
    </section>
  );
}

/** On/off switches for the reminders sent ahead of a deadline. `kinds` lists which ones to show. */
export function ReminderPreferences({ kinds = ["exam"] }: { kinds?: Kind[] }) {
  const t = useT();
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<Kind | null>(null);

  useEffect(() => {
    let cancelled = false;
    client()
      .get<Preferences>("/v1/notifications/preferences")
      .then((value) => !cancelled && setPrefs(value))
      .catch(() => !cancelled && setError(t("remind.loadFailed")));
    return () => {
      cancelled = true;
    };
  }, [t]);

  async function toggle(kind: Kind) {
    if (!prefs || saving) return;
    const wanted = !prefs[kind];
    setSaving(kind);
    setError(null);
    setPrefs({ ...prefs, [kind]: wanted }); // show the change at once; undone below if the server refuses it
    try {
      setPrefs(await client().put<Preferences>("/v1/notifications/preferences", { [kind]: wanted }));
    } catch (caught) {
      setPrefs(prefs);
      setError(caught instanceof ApiClientError ? caught.message : t("remind.saveFailed"));
    } finally {
      setSaving(null);
    }
  }

  if (!prefs) return error ? <p role="alert" className="campus-alert" data-tone="danger">{error}</p> : <ReminderFrame rows={kinds.length} />;
  return (
    <section aria-labelledby="reminder-prefs-heading" data-testid="reminder-preferences" className="switches">
      <h3 id="reminder-prefs-heading">{t(kinds.includes("sources") ? "remind.review" : kinds.every((kind) => kind === "learning") ? "nav.learning" : "remind.title")}</h3>
      {error ? <p role="alert" className="campus-field-error">{error}</p> : null}
      <ul>
        {kinds.map((kind) => (
          <li key={kind}>
            <label htmlFor={`pref-${kind}`}><strong id={`pref-${kind}-label`}>{t(LABELS[kind].title)}</strong><small id={`pref-${kind}-help`}>{t(LABELS[kind].help)}</small></label>
            <button type="button" id={`pref-${kind}`} role="switch" className="campus-switch" aria-checked={prefs[kind]} aria-labelledby={`pref-${kind}-label`} aria-describedby={`pref-${kind}-help`}
              disabled={saving === kind} onClick={() => void toggle(kind)} />
          </li>
        ))}
      </ul>
    </section>
  );
}
