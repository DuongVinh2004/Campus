"use client";

import { KeepCodes } from "@/components/shared/Code";
import React, { useEffect, useMemo, useState } from "react";
import { CheckCircle2, PencilLine, Users } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DateInput } from "@/components/shared/DateInput";
import { useT, type MessageKey } from "@/lib/i18n";
import { ApiClientError } from "@/lib/api/client";
import { useFeature } from "@/lib/features";
import { confirmOnce, useSaveOver } from "@/lib/one-key";
import { addDays, vnToday, whenIn, whenText } from "@/lib/vn-date";
import { announcementsApi, type Audience, type AudienceCount, type AuthoredItem, type TaughtSection } from "../../lib/announcements-api";
import { PriorityPill } from "./AnnouncementInbox";
import { ANNOUNCEMENTS_CHANGED, audienceText } from "./AnnouncementManager";

type Priority = "NORMAL" | "IMPORTANT" | "URGENT";
const ROLES: [string, MessageKey][] = [["STUDENT", "annw.students"], ["LECTURER", "annw.lecturers"], ["SUPPORT_OFFICER", "annw.officers"]];
const CATEGORIES: [string, MessageKey][] = [["ACADEMIC", "annw.academic"], ["EXAM", "annw.exam"], ["FINANCE", "annw.finance"], ["STUDENT_AFFAIRS", "annw.affairs"],
  ["FACILITIES", "annw.facilities"], ["EVENT", "annw.event"], ["SYSTEM", "annw.system"]];
const PRIORITIES: [Priority, MessageKey][] = [["NORMAL", "annw.normal"], ["IMPORTANT", "annc.important"], ["URGENT", "annc.urgent"]];
const LASTS: [number, MessageKey][] = [[3, "annw.days3"], [7, "annw.week"], [30, "annw.month"]];

// The server names a warning by a code; one it adds later is not shown as a bare code.
export const WARNING_TEXT: Record<string, MessageKey> = { LARGE_AUDIENCE: "annw.warnLarge", INJECTION_FLAGGED_NO_KNOWLEDGE_SYNC: "annw.warnInstruction" };

const split = (text: string) => text.split(",").map(s => s.trim()).filter(Boolean);
const message = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);

const wall = (iso: string | null | undefined) => (iso ? new Date(new Date(iso).getTime() + 7 * 3600e3).toISOString() : "");
const vnIso = (day: string, time: string) => (day && time ? `${day}T${time}:00+07:00` : "");

/** Groups this form has no field for (a class section, named people, two groups at once): kept as they are when such a draft is taken up. */
const beyondForm = (audience?: Audience) => !!audience && (audience.groups.length !== 1 || !!audience.include_guests
  || audience.groups.some(g => g.offering_ids?.length || g.subjects?.length || g.cohorts?.length || g.roles?.some(role => !ROLES.some(([known]) => known === role))));

/** Writing an announcement: the form on the left, and beside it what the recipients will see, how many they are and the send button.
 *  `draft` takes up one that was saved or sent back; mount it again (key) for another. `onNew` leaves it for an empty form.
 *  `sections` is for a lecturer: they choose among the class sections they teach and nothing else. */
export function AnnouncementCompose({ draft, onNew, sections }: { draft?: AuthoredItem; onNew?: () => void; sections?: TaughtSection[] }) {
  const t = useT();
  const from = draft?.audience.groups[0];
  // The draft on the server: a second look at the same text updates it instead of leaving another copy behind.
  const [saved, setSaved] = useState(draft ? { id: draft.id, version: draft.row_version, code: draft.code } : null);
  const [title, setTitle] = useState(draft?.title ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  const [category, setCategory] = useState(draft?.category ?? "ACADEMIC");
  const [priority, setPriority] = useState<Priority>(draft?.priority ?? "NORMAL");
  const [roles, setRoles] = useState<string[]>(from?.roles ?? []);
  const [faculties, setFaculties] = useState(from?.faculty_codes?.join(", ") ?? "");
  const [classes, setClasses] = useState(from?.class_codes?.join(", ") ?? "");
  const [everyone, setEveryone] = useState(!!from && !Object.values(from).some(list => list?.length));
  // A section of a draft that is over by now is no longer in the list, so it is not sent to either.
  const [picked, setPicked] = useState<string[]>((from?.offering_ids ?? []).filter(id => sections?.some(s => s.id === id)));
  const [until, setUntil] = useState(wall(draft?.expires_at).slice(0, 10));
  const [untilTime, setUntilTime] = useState(wall(draft?.expires_at).slice(11, 16) || "17:00");
  const [day, setDay] = useState(wall(draft?.publish_at).slice(0, 10));
  const [time, setTime] = useState(wall(draft?.publish_at).slice(11, 16) || "08:00");
  const [ack, setAck] = useState(draft?.requires_ack ?? false);
  const [base, setBase] = useState(draft);
  const [kept, setKept] = useState(!sections && beyondForm(draft?.audience) ? draft!.audience : null);
  const [count, setCount] = useState<AudienceCount | null>(null);
  const [countFailed, setCountFailed] = useState(false), [countTry, setCountTry] = useState(0);
  const [busy, setBusy] = useState(false);
  const confirm = useConfirm();
  const saveOver = useSaveOver<{ id: string; row_version: number }>();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Somebody on duty may send an urgent notice at once; the second person reads it afterwards.
  const second = useFeature("announcements.second_approval") && !sections;
  const [onDuty, setOnDuty] = useState(false);
  const [first, setFirst] = useState(false), [why, setWhy] = useState("");
  useEffect(() => {
    if (!second || priority !== "URGENT") return;
    let live = true;
    announcementsApi.duty().then(view => { if (live) setOnDuty(!!view.until); }).catch(() => { if (live) setOnDuty(false); });  // then it waits for approval, as for everyone
    return () => { live = false; };
  }, [second, priority]);

  const expires = vnIso(until, untilTime), starts = vnIso(day, time);
  const late = !!starts && !!expires && Date.parse(starts) >= Date.parse(expires);
  const mayFirst = onDuty && second && priority === "URGENT" && !starts, sendFirst = mayFirst && first;
  const audience: Audience = useMemo(() => kept ?? ({
    groups: [sections ? { offering_ids: picked } : everyone ? {} : { roles, faculty_codes: split(faculties), class_codes: split(classes) }],
  }), [kept, sections, picked, everyone, roles, faculties, classes]);
  const chosen = sections ? picked.length > 0 : !!kept || everyone || roles.length > 0 || Boolean(faculties.trim()) || Boolean(classes.trim());

  useEffect(() => {
    if (!chosen) return;  // nobody chosen yet: nothing to count
    let live = true;
    const count = () => announcementsApi.audienceCount(audience).then(next => { if (live) { setCount(next); setCountFailed(false); } })
      .catch(() => { if (live) { setCount(null); setCountFailed(true); } });
    const handle = window.setTimeout(count, 400);
    window.addEventListener("online", count);
    return () => { live = false; window.clearTimeout(handle); window.removeEventListener("online", count); };
  }, [audience, chosen, countTry]);

  const togglePicked = (id: string) => setPicked(current => current.includes(id) ? current.filter(s => s !== id) : [...current, id]);
  const toggleRole = (role: string) => setRoles(current => current.includes(role) ? current.filter(r => r !== role) : [...current, role]);

  const missing = [!title.trim() && t("annw.mTitle"), !body.trim() && t("annw.mBody"), !chosen && t("annw.mAudience"), !expires && t("annw.mExpires"), day && !time && t("annw.mSchedule"), sendFirst && why.trim().length < 10 && t("annw.mFirst")].filter(Boolean) as string[];

  const store = async () => {
    const input = { title, body, category, priority, audience, links: base?.links ?? [], source_ref: base?.source_ref ?? {}, expires_at: new Date(expires).toISOString(),
      publish_at: starts ? new Date(starts).toISOString() : null, requires_ack: ack, ack_deadline: ack ? new Date(expires).toISOString() : null };
    const row = await saveOver(saved?.id ?? "new", input, async before => {
      const over = before ?? (saved && { id: saved.id, row_version: saved.version });
      if (!over) return announcementsApi.createDraft(input);
      try { return await announcementsApi.updateDraft(over.id, input, over.row_version); }
      catch (e) { if (e instanceof ApiClientError && e.status === 404) return announcementsApi.createDraft(input); throw e; } // deleted from the list meanwhile
    });
    const next = { id: row.id, version: row.row_version, code: "code" in row ? String(row.code) : saved?.code ?? "" };
    setSaved(next);
    return next;
  };
  // The list beside it is read again too: what was sent may have been saved all the same.
  const failed = (e: unknown) => { setError(message(e, t("annc.loadError"))); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); };
  const save = async () => {
    setError(null); setNotice(null); setBusy(true);
    try { await store(); setNotice(t("annw.savedDraft")); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); }
    catch (e) { failed(e); } finally { setBusy(false); }
  };

  // One floating card: the server's preview (recipient count, approval, warnings) is the confirmation the author answers.
  const send = async () => {
    setError(null); setNotice(null); setBusy(true);
    try {
      const created = await store();
      const preview = await (sendFirst ? announcementsApi.publishPreview(created.id, why.trim()) : announcementsApi.publishPreview(created.id));
      const ok = await confirm({
        title: t(starts ? "annw.askLater" : "annw.ask"),
        description: <>
          <p>{t("annw.askNote", { n: preview.summary.total })}{preview.summary.needs_approval ? ` ${t("annw.askSecond")}` : preview.summary.sent_first ? ` ${t("annw.askFirst")}` : ""}</p>
          {preview.warnings.filter(w => WARNING_TEXT[w]).map(w => <p key={w} className="campus-alert" data-tone="warning">{t(WARNING_TEXT[w])}</p>)}
        </>,
        details: [
          { label: t("annw.title"), value: title },
          { label: t("annw.priority"), value: t(PRIORITIES.find(([value]) => value === priority)![1]) },
          ...(starts ? [{ label: t("annw.askWhen"), value: whenText(starts, t) }] : []),
          { label: t("annw.expires"), value: whenText(expires, t) },
          ...(ack ? [{ label: t("annw.askAck"), value: t("annw.askAckYes") }] : []),
          ...(preview.summary.sent_first ? [{ label: t("annw.firstWhy"), value: why.trim() }] : []),
        ],
        confirmLabel: t(preview.summary.needs_approval ? "annw.sendApproval" : starts ? "annw.sendLater" : "annw.send"), cancelLabel: t("annw.edit"),
      });
      if (!ok) { setNotice(t("annw.keptDraft")); window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED)); return; }
      const result = await confirmOnce(key => announcementsApi.publishConfirm(preview.preview_id, preview.confirmation_token, key), setError);
      if (!result) return;
      setError(null);
      setNotice(t(result.status === "PENDING_APPROVAL" ? "annw.pending" : result.status === "SCHEDULED" ? "annw.scheduled" : "annw.sent"));
      setTitle(""); setBody(""); setSaved(null); setDay(""); setAck(false); setBase(undefined); setKept(null); setFirst(false); setWhy("");
      window.dispatchEvent(new Event(ANNOUNCEMENTS_CHANGED));
    } catch (e) { failed(e); } finally { setBusy(false); }
  };

  return (
    <section className="compose" data-one-save aria-label={t("annw.heading")}>
      <div className="campus-panel campus-form">
        {base && saved && (
          <div className="compose-draft">
            <p><PencilLine size={18} aria-hidden="true" /><span>{t("annw.editing", { code: saved.code })}</span>
              {onNew && <button type="button" className="campus-text-button" onClick={onNew}>{t("annw.startNew")}</button>}</p>
            {base.review_note && <p className="campus-alert" data-tone="warning">{t("annw.reviewNote", { note: base.review_note })}</p>}
          </div>
        )}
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
          {sections ? <div className="campus-options">
            {sections.map(s => <label key={s.id}><input type="checkbox" checked={picked.includes(s.id)} onChange={() => togglePicked(s.id)} /><span><KeepCodes text={s.label} /><small>{t("annw.sectionNote", { term: s.term, n: s.students })}</small></span></label>)}
          </div> : kept ? <p className="compose-kept">{audienceText(kept, draft?.section_labels)} <button type="button" className="campus-text-button" onClick={() => setKept(null)}>{t("annw.pickAgain")}</button></p> : <div className="campus-options">
            <label><input type="checkbox" checked={everyone} onChange={e => setEveryone(e.target.checked)} />{t("annw.everyone")}</label>
            {!everyone && ROLES.map(([value, label]) => <label key={value}><input type="checkbox" checked={roles.includes(value)} onChange={() => toggleRole(value)} />{t(label)}</label>)}
          </div>}
        </fieldset>
        {!everyone && !kept && !sections && (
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
        {mayFirst && (
          <div className="campus-field">
            <label className="campus-check"><input type="checkbox" checked={first} onChange={e => setFirst(e.target.checked)} /><span>{t("annw.first")}<small>{t("annw.firstHint")}</small></span></label>
            {first && <><label htmlFor="ann-first-why">{t("annw.firstWhy")}</label><input id="ann-first-why" value={why} maxLength={300} required onChange={e => setWhy(e.target.value)} /></>}
          </div>
        )}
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
        <details className="campus-more" open={Boolean(day) || ack || undefined}>
          <summary>{t("annw.more")}</summary>
          <div className="campus-form">
            <div className="campus-field">
              <div className="campus-form-row" data-date>
                <div className="campus-field">
                  <label htmlFor="ann-day">{t("annw.publishAt")}</label>
                  <DateInput id="ann-day" value={day} min={vnToday()} max={until || undefined} onChange={e => setDay(e.target.value)} aria-describedby="ann-day-hint" />
                </div>
                <div className="campus-field">
                  <label htmlFor="ann-time">{t("annw.untilTime")}</label>
                  <DateInput id="ann-time" type="time" value={time} disabled={!day} onChange={e => setTime(e.target.value)} />
                </div>
              </div>
              <small id="ann-day-hint">{t("annw.publishHint")}</small>
              {late && <p role="alert" className="campus-field-error">{t("annw.late")}</p>}
            </div>
            <label className="campus-check"><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} /><span>{t("annw.needAck")}<small>{t("annw.needAckHint")}</small></span></label>
          </div>
        </details>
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
            <span>{!chosen ? t("annw.noAudience") : !count ? countFailed ? <>{t("annw.countFailed")} <button type="button" className="campus-text-button" onClick={() => { setCountFailed(false); setCountTry(n => n + 1); }}>{t("annw.countAgain")}</button></> : t("annw.counting") : count.total === 0 ? t("annw.zero") : <>{t("annw.count", { n: count.total })}{count.warnings.includes("LARGE_AUDIENCE") ? ` ${t("annw.large")}` : ""}</>}</span>
          </p>
          {chosen && !!count?.unknown_codes?.length && <p role="alert" className="campus-alert" data-tone="warning">{t("annw.unknown", { codes: count.unknown_codes.join(", ") })}</p>}
          {error && <p role="alert" className="campus-field-error">{error}</p>}
          {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
          <button type="button" className="fluent-btn-primary" disabled={busy || missing.length > 0 || late} onClick={() => void send()}>{busy ? t("annw.preparing") : t(starts ? "annw.sendLater" : "annw.review")}</button>
          <button type="button" className="fluent-btn-secondary" disabled={busy || missing.length > 0 || late} onClick={() => void save()}>{t("annw.saveDraft")}</button>
          {missing.length > 0 && <small>{t("proc.missing", { fields: missing.join(", ") })}</small>}
        </div>
      </aside>
    </section>
  );
}
