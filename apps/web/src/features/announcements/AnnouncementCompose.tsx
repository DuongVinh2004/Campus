"use client";

import React, { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Users } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DateInput } from "@/components/shared/DateInput";
import { useT, type MessageKey } from "@/lib/i18n";
import { addDays, vnToday, whenIn, whenText } from "@/lib/vn-date";
import { announcementsApi, type Audience, type AudienceCount } from "../../lib/announcements-api";
import { PriorityPill } from "./AnnouncementInbox";
import { ANNOUNCEMENTS_CHANGED } from "./AnnouncementManager";

type Priority = "NORMAL" | "IMPORTANT" | "URGENT";
const ROLES: [string, MessageKey][] = [["STUDENT", "annw.students"], ["LECTURER", "annw.lecturers"], ["SUPPORT_OFFICER", "annw.officers"]];
const CATEGORIES: [string, MessageKey][] = [["ACADEMIC", "annw.academic"], ["EXAM", "annw.exam"], ["FINANCE", "annw.finance"], ["STUDENT_AFFAIRS", "annw.affairs"],
  ["FACILITIES", "annw.facilities"], ["EVENT", "annw.event"], ["SYSTEM", "annw.system"]];
const PRIORITIES: [Priority, MessageKey][] = [["NORMAL", "annw.normal"], ["IMPORTANT", "annc.important"], ["URGENT", "annc.urgent"]];
const LASTS: [number, MessageKey][] = [[3, "annw.days3"], [7, "annw.week"], [30, "annw.month"]];

const split = (text: string) => text.split(",").map(s => s.trim()).filter(Boolean);
const message = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);

/** Writing an announcement: the form on the left, and beside it what the recipients will see, how many they are and the send button. */
export function AnnouncementCompose() {
  const t = useT();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [category, setCategory] = useState("ACADEMIC");
  const [priority, setPriority] = useState<Priority>("NORMAL");
  const [roles, setRoles] = useState<string[]>([]);
  const [faculties, setFaculties] = useState("");
  const [classes, setClasses] = useState("");
  const [everyone, setEveryone] = useState(false);
  const [until, setUntil] = useState("");
  const [untilTime, setUntilTime] = useState("17:00");
  const [count, setCount] = useState<AudienceCount | null>(null);
  const [busy, setBusy] = useState(false);
  const confirm = useConfirm();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const expires = until && untilTime ? `${until}T${untilTime}:00+07:00` : "";
  const audience: Audience = useMemo(() => ({
    groups: [everyone ? {} : { roles, faculty_codes: split(faculties), class_codes: split(classes) }],
  }), [everyone, roles, faculties, classes]);
  const chosen = everyone || roles.length > 0 || Boolean(faculties.trim()) || Boolean(classes.trim());

  useEffect(() => {
    const handle = window.setTimeout(() => {
      announcementsApi.audienceCount(audience).then(setCount).catch(() => setCount(null));
    }, 400);
    return () => window.clearTimeout(handle);
  }, [audience]);

  const toggleRole = (role: string) => setRoles(current => current.includes(role) ? current.filter(r => r !== role) : [...current, role]);

  const missing = [!title.trim() && t("annw.mTitle"), !body.trim() && t("annw.mBody"), !chosen && t("annw.mAudience"), !expires && t("annw.mExpires")].filter(Boolean) as string[];

  // One floating card: the server's preview (recipient count, approval, warnings) is the confirmation the author answers.
  const send = async () => {
    setError(null); setNotice(null); setBusy(true);
    try {
      const created = await announcementsApi.createDraft({ title, body, category, priority, audience, expires_at: new Date(expires).toISOString() });
      const preview = await announcementsApi.publishPreview(created.id);
      const ok = await confirm({
        title: t("annw.ask"),
        description: <>
          {t("annw.askNote", { n: preview.summary.total })}{preview.summary.needs_approval ? ` ${t("annw.askSecond")}` : ""}
          {preview.warnings.map(w => <span key={w} className="mt-1 block text-[var(--color-warning)]">{t("annw.warning", { text: w })}</span>)}
        </>,
        details: [
          { label: t("annw.title"), value: title },
          { label: t("annw.priority"), value: t(PRIORITIES.find(([value]) => value === priority)![1]) },
          { label: t("annw.expires"), value: whenText(expires, t) },
        ],
        confirmLabel: t("annw.send"), cancelLabel: t("annw.edit"),
      });
      if (!ok) { setNotice(t("annw.keptDraft")); return; }
      const result = await announcementsApi.publishConfirm(preview.preview_id, preview.confirmation_token);
      setNotice(t(result.status === "PENDING_APPROVAL" ? "annw.pending" : result.status === "SCHEDULED" ? "annw.scheduled" : "annw.sent"));
      setTitle(""); setBody("");
      window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED));
    } catch (e) { setError(message(e, t("annc.loadError"))); } finally { setBusy(false); }
  };

  return (
    <section className="compose" aria-label={t("annw.heading")}>
      <div className="campus-panel campus-form">
        <div className="campus-field">
          <label htmlFor="ann-title-input">{t("annw.title")}</label>
          <input id="ann-title-input" value={title} onChange={e => setTitle(e.target.value)} maxLength={200} required placeholder={t("annw.titleHint")} />
        </div>
        <div className="campus-field">
          <label htmlFor="ann-body-input">{t("annw.body")}</label>
          <textarea id="ann-body-input" value={body} onChange={e => setBody(e.target.value)} rows={8} maxLength={10000} required placeholder={t("annw.bodyHint")} />
        </div>
        <fieldset className="campus-field">
          <legend>{t("annw.audience")}</legend>
          <div className="campus-options">
            <label><input type="checkbox" checked={everyone} onChange={e => setEveryone(e.target.checked)} />{t("annw.everyone")}</label>
            {!everyone && ROLES.map(([value, label]) => <label key={value}><input type="checkbox" checked={roles.includes(value)} onChange={() => toggleRole(value)} />{t(label)}</label>)}
          </div>
        </fieldset>
        {!everyone && (
          <div className="campus-form-row">
            <div className="campus-field">
              <label htmlFor="ann-faculties">{t("annw.faculties")} <small>{t("proc.optional")}</small></label>
              <input id="ann-faculties" value={faculties} onChange={e => setFaculties(e.target.value)} placeholder="CNTT, XD" />
            </div>
            <div className="campus-field">
              <label htmlFor="ann-classes">{t("annw.classes")} <small>{t("proc.optional")}</small></label>
              <input id="ann-classes" value={classes} onChange={e => setClasses(e.target.value)} placeholder="66IT1, 66IT2" />
            </div>
          </div>
        )}
        <div className="campus-form-row">
          <div className="campus-field">
            <label htmlFor="ann-category">{t("annw.category")}</label>
            <select id="ann-category" value={category} onChange={e => setCategory(e.target.value)}>{CATEGORIES.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}</select>
          </div>
          <div className="campus-field">
            <label htmlFor="ann-priority">{t("annw.priority")}</label>
            <select id="ann-priority" value={priority} onChange={e => setPriority(e.target.value as Priority)}>{PRIORITIES.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}</select>
          </div>
        </div>
        <div className="campus-field">
          <div className="campus-form-row" data-date>
            <div className="campus-field">
              <label htmlFor="ann-until">{t("annw.until")}</label>
              <DateInput id="ann-until" value={until} min={vnToday()} onChange={e => setUntil(e.target.value)} required aria-describedby="ann-until-hint" />
            </div>
            <div className="campus-field">
              <label htmlFor="ann-until-time">{t("annw.untilTime")}</label>
              <DateInput id="ann-until-time" type="time" value={untilTime} onChange={e => setUntilTime(e.target.value)} required />
            </div>
          </div>
          <div className="campus-quick" role="group" aria-label={t("annw.lasts")}>
            {LASTS.map(([days, label]) => <button key={days} type="button" aria-pressed={until === addDays(vnToday(), days)} onClick={() => setUntil(addDays(vnToday(), days))}>{t(label)}</button>)}
          </div>
          <small id="ann-until-hint">{t("annw.untilHint")}</small>
        </div>
      </div>

      <aside className="compose-side">
        <section className="campus-panel compose-preview" aria-label={t("annw.preview")}>
          <h2>{t("annw.preview")}</h2>
          <div>
            <PriorityPill priority={priority} />
            <strong data-empty={!title.trim() || undefined}>{title.trim() || t("annw.previewTitle")}</strong>
            <p data-empty={!body.trim() || undefined}>{body.trim() || t("annw.previewBody")}</p>
            {expires && <small>{t("annc.expires", { when: whenIn(expires, t) })}</small>}
          </div>
        </section>
        <div className="campus-panel compose-send">
          <p role="status" aria-live="polite"><Users size={20} aria-hidden="true" />
            <span>{!chosen ? t("annw.noAudience") : !count ? t("annw.counting") : count.total === 0 ? t("annw.zero") : <>{t("annw.count", { n: count.total })}{count.warnings.includes("LARGE_AUDIENCE") ? ` ${t("annw.large")}` : ""}</>}</span>
          </p>
          {error && <p role="alert" className="campus-field-error">{error}</p>}
          {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
          <button type="button" className="fluent-btn-primary" disabled={busy || missing.length > 0} onClick={() => void send()}>{busy ? t("annw.preparing") : t("annw.review")}</button>
          {missing.length > 0 && <small>{t("proc.missing", { fields: missing.join(", ") })}</small>}
        </div>
      </aside>
    </section>
  );
}
