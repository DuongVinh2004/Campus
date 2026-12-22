"use client";

import React, { useEffect, useState } from "react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { ApiClient, ApiClientError } from "../../lib/api/client";
import { FeatureGate } from "../../lib/features";
import { NudgePreferences } from "../proactive/TodayTasks";

type Kind = "exam" | "exit_tickets" | "sources";
type Preferences = Record<Kind, boolean>;

const LABELS: Record<Kind, { title: string; help: string }> = {
  exam: { title: "Nhắc lịch thi", help: "Báo trước giờ thi 24 giờ và 2 giờ." },
  exit_tickets: { title: "Nhắc nộp phiếu ra lớp", help: "Báo trước khi phiếu đóng 24 giờ và 2 giờ, nếu bạn chưa nộp." },
  sources: { title: "Nhắc rà soát nguồn tri thức", help: "Báo trước khi nguồn hết hiệu lực hoặc đến hạn rà soát, kèm bản tóm tắt hằng tuần." },
};

const client = () => new ApiClient({ baseUrl: CAMPUS_API_BASE_URL });

const MANAGER_ROLES = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"];

/** Everyone gets the exam switch; students also get exit tickets, and people who manage knowledge get source reviews. */
export function reminderKindsFor(roles: readonly string[] | undefined): Kind[] {
  const kinds: Kind[] = ["exam"];
  if (roles?.includes("STUDENT")) kinds.push("exit_tickets");
  if (roles?.some((role) => MANAGER_ROLES.includes(role))) kinds.push("sources");
  return kinds;
}

/** The same switches, choosing which ones to show from the signed-in person's roles. */
export function ReminderPreferencesForMe() {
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
  return <>
    <ReminderPreferences kinds={reminderKindsFor(roles)} />
    {/* F6: which proactive reminders reach this person (only while the feature is on) */}
    <FeatureGate feature="proactive.nudges"><NudgePreferences defaultOpen /></FeatureGate>
  </>;
}

/** The panel as it will look, while it loads: the loaded switches no longer push the page down (audit 2026-12-17, CLS 0.13). */
function ReminderFrame({ rows }: { rows: number }) {
  return (
    <section aria-label="Nhắc việc" className="switches">
      <p role="status" className="sr-only">Đang tải cài đặt nhắc việc…</p>
      <ul aria-hidden="true">{Array.from({ length: rows }, (_, i) => <li key={i}><span className="campus-skeleton" /></li>)}</ul>
    </section>
  );
}

/** On/off switches for the reminders a person receives. `kinds` lists which ones to show (students: exam; knowledge managers: sources). */
export function ReminderPreferences({ kinds = ["exam"] }: { kinds?: Kind[] }) {
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<Kind | null>(null);

  useEffect(() => {
    let cancelled = false;
    client()
      .get<Preferences>("/v1/notifications/preferences")
      .then((value) => !cancelled && setPrefs(value))
      .catch(() => !cancelled && setError("Không tải được cài đặt nhắc việc."));
    return () => {
      cancelled = true;
    };
  }, []);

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
      setError(caught instanceof ApiClientError ? caught.message : "Không lưu được cài đặt. Hãy thử lại.");
    } finally {
      setSaving(null);
    }
  }

  if (!prefs) return error ? <p role="alert" className="campus-alert" data-tone="danger">{error}</p> : <ReminderFrame rows={kinds.length} />;
  return (
    <section aria-labelledby="reminder-prefs-heading" data-testid="reminder-preferences" className="switches">
      <h3 id="reminder-prefs-heading">Nhắc trước hạn</h3>
      {error ? <p role="alert" className="campus-field-error">{error}</p> : null}
      <ul>
        {kinds.map((kind) => (
          <li key={kind}>
            <label htmlFor={`pref-${kind}`}><strong id={`pref-${kind}-label`}>{LABELS[kind].title}</strong><small id={`pref-${kind}-help`}>{LABELS[kind].help}</small></label>
            <button type="button" id={`pref-${kind}`} role="switch" className="campus-switch" aria-checked={prefs[kind]} aria-labelledby={`pref-${kind}-label`} aria-describedby={`pref-${kind}-help`}
              disabled={saving === kind} onClick={() => void toggle(kind)} />
          </li>
        ))}
      </ul>
    </section>
  );
}
