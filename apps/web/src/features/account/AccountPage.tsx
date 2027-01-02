"use client";

import { PersonMark } from "@/components/brand/PersonMark";
import { PageMark } from "@/components/brand/page-mark";
// /account: who the school says one is (read only, with the student code), the contact details one keeps up to date, the password
// and the places one is signed in. With a temporary password only the change of the password is open.
import React, { useId, useRef, useState } from "react";
import Link from "next/link";
import { Check, Copy, Info, MonitorSmartphone } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { FeatureOff } from "@/features/training/TrainingPage";
import { accountApi, type AccountProfile, type AccountSession, type ContactField, type EmergencyField } from "@/lib/account-api";
import { useFeature } from "@/lib/features";
import { useLanguage, useT, type MessageKey } from "@/lib/i18n";
import { ROLE_LABEL } from "@/lib/role-labels";
import { useShellActor } from "@/lib/shell-actor";
import { TrainingApiError, trainingErrorMessage } from "@/lib/training-api";
import { fullDate, whenIn } from "@/lib/vn-date";
import { Facts, Loading, LoadError, useLoad } from "@/features/records/shared";
import { useFocusKept } from "@/components/shared/focus";
import { PasswordForm } from "./PasswordForm";
import { SecondStep } from "./SecondStep";
import { say } from "@/lib/api/page-language";
import { useSaveOver } from "@/lib/one-key";

/** The server names a device in Vietnamese: "Chrome trên Windows". */
const deviceText = (device: string) => say(device, device.replace("Trình duyệt khác", "Another browser").replace(" trên ", " on "));

export function AccountPageBody() {
  const t = useT();
  return (
    <AppShell activeNav="account">
      <div className="campus-page campus-training">
        <header className="campus-page-heading"><div><h1><PageMark />{t("nav.account")}</h1><p>{t("me.lead")}</p></div></header>
        <Body />
      </div>
    </AppShell>
  );
}

function Body() {
  const on = useFeature("account.profile");
  const actor = useShellActor();
  // The change of a temporary password works even while the page itself is switched off: without it nobody could go on.
  if (actor?.mustChangePassword) return <Forced />;
  if (actor?.mustSetUpSecondStep) return <div className="tr-office rec"><SecondStep forced onDone={() => window.location.assign("/")} /></div>;
  return on ? <Profile /> : <FeatureOff />;
}

function Forced() {
  const t = useT();
  const on = useFeature("account.profile");
  const mine = useLoad(on ? "account" : null, accountApi.profile);
  return (
    <div className="tr-office rec">
      <section className="campus-panel rec-panel" aria-label={t("pwd.title")}>
        <h2>{t("pwd.forcedTitle")}</h2>
        <p className="campus-note">{t("pwd.forced")}</p>
        <PasswordForm forced rules={mine.data?.password.rules ?? [t("pwd.rules")]} username={mine.data?.username ?? ""} onDone={() => window.location.assign("/")} />
      </section>
    </div>
  );
}

function Profile() {
  const t = useT();
  const mine = useLoad("account", accountApi.profile);
  const [saved, setSaved] = useState<AccountProfile | null>(null);
  const [ended, setEnded] = useState(0); // a new password or second step signs the other devices out: their list is read again
  if (mine.error || mine.forbidden) return <LoadError message={mine.error} denied={t("me.noAccess")} onRetry={mine.reload} />;
  const me = saved ?? mine.data;
  if (!me) return <Loading label={t("me.loading")} />;
  const reload = () => { setSaved(null); setEnded(n => n + 1); mine.reload(); };
  const newer = async () => { const now = await accountApi.profile(); setSaved(now); return now; };
  const contact = <Details me={me} title="me.contact" note="me.contactNote" fields={CONTACT} onSaved={setSaved} onStale={newer} />;
  return (
    <div className="tr-office rec acc">
      {me.sample && <p className="campus-data-note"><Info size={16} aria-hidden="true" />{t("me.sample")}</p>}
      {/* Three parts in the order of a phone; a wide screen puts the devices under the shorter of the first two (records.css). */}
      <div className="acc-columns" data-staff={!me.emergency || undefined}>
        <div>
          <Identity me={me} />
          {me.emergency && <>{contact}<Details me={me} title="me.emergency" note="me.emergencyNote" fields={EMERGENCY} onSaved={setSaved} onStale={newer} /></>}
        </div>
        <div>
          {!me.emergency && contact}
          <Password me={me} onDone={reload} />
          {me.username && <SecondStep onTurnedOn={() => setEnded(n => n + 1)} />}
        </div>
        <Sessions key={ended} />
      </div>
      <p className="campus-note">{t("me.privacy")} <Link href="/privacy">{t("nav.privacy")}</Link></p>
    </div>
  );
}

const PLACE: Record<string, MessageKey> = { class_code: "me.class", program_code: "me.program", cohort: "me.cohort", department_code: "me.department", faculty_code: "me.faculty" };
const ROLE_KEY: Record<string, MessageKey> = { STUDENT: "me.roleStudent", LECTURER: "me.roleLecturer", DEPARTMENT_HEAD: "me.roleHead", TRAINING_OFFICER: "me.roleOffice", SUPPORT_OFFICER: "me.roleOfficer", ACADEMIC_BOARD: "me.roleBoard" };

function Identity({ me }: { me: AccountProfile }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const student = me.roles.includes("STUDENT");
  const roles = me.roles.map(role => ROLE_KEY[role] ? t(ROLE_KEY[role]) : ROLE_LABEL[role] ?? role).join(", ");
  const copy = async () => { try { await navigator.clipboard.writeText(me.code); setCopied(true); } catch { setCopied(false); } };
  return (
    <section className="campus-panel rec-panel" aria-label={t("me.identity")}>
      <div className="acc-who"><PersonMark name={me.display_name} large /><div><h2>{me.display_name}</h2><p><span className="sr-only">{t("me.role")}: </span>{roles}</p></div></div>
      {me.code && (
        <p className="acc-code"><span>{t(student ? "me.studentCode" : "me.staffCode")}</span><strong>{me.code}</strong>
          <button type="button" className="campus-text-button" onClick={() => void copy()}>{copied ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}{t(copied ? "me.copied" : "me.copy")}</button>
          <span role="status" className="sr-only">{copied ? t("me.copied") : ""}</span></p>
      )}
      <Facts items={[
        ...me.place.map(item => ({ label: PLACE[item.key] ? t(PLACE[item.key]) : item.label, value: item.value })),
        { label: t("me.birth"), value: me.birth_date ? fullDate(me.birth_date) : t("me.notRecorded") },
        ...(me.username ? [{ label: t("me.username"), value: me.username }] : []),
      ]} />
      <p className="campus-note">{t("me.schoolData")} <Link href="/privacy#requests">{t("me.correct")}</Link></p>
    </section>
  );
}

type FieldName = ContactField | EmergencyField;
// How the API names a field in its refusals (application/accounts/profile.py, Vietnamese in every language).
const SERVER_NAME: Record<FieldName, string> = {
  personal_email: "Email cá nhân", phone: "Số điện thoại", address: "Địa chỉ",
  emergency_name: "Tên người liên hệ khẩn cấp", emergency_phone: "Điện thoại người liên hệ khẩn cấp", emergency_relation: "Quan hệ",
};
interface FieldSpec { name: FieldName; label: MessageKey; type: "text" | "email" | "tel"; complete?: string; max: number; choice?: true }
const CONTACT: FieldSpec[] = [
  { name: "personal_email", label: "me.email", type: "email", complete: "email", max: 254 }, { name: "phone", label: "me.phone", type: "tel", complete: "tel", max: 30 },
  { name: "address", label: "me.address", type: "text", complete: "street-address", max: 200 },
];
const EMERGENCY: FieldSpec[] = [
  { name: "emergency_name", label: "me.emName", type: "text", max: 100 }, { name: "emergency_phone", label: "me.emPhone", type: "tel", max: 30 },
  { name: "emergency_relation", label: "me.emRelation", type: "text", max: 30, choice: true },
];
const RELATION: Record<string, MessageKey> = { "Bố": "me.father", "Mẹ": "me.mother", "Anh chị em": "me.sibling", "Vợ hoặc chồng": "me.spouse", "Người giám hộ": "me.guardian", "Khác": "me.other" };

/** One group of details: read until "Sửa" is pressed, then a form that sends only what changed. */
function Details({ me, title, note, fields, onSaved, onStale }: { me: AccountProfile; title: MessageKey; note: MessageKey; fields: FieldSpec[]; onSaved: (me: AccountProfile) => void; onStale: () => Promise<AccountProfile> }) {
  const t = useT();
  const now = { ...me.contact, ...me.emergency } as Record<FieldName, string>;
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stale, setStale] = useState(false);
  // What the open form started from: only what the person changed since then is sent, whatever was saved meanwhile.
  const [from, setFrom] = useState(now);
  const [wrong, setWrong] = useState<FieldName | null>(null);
  const errorId = useId();
  const edit = useRef<HTMLButtonElement>(null), submit = useRef<HTMLButtonElement>(null);
  useFocusKept(busy, submit);
  useFocusKept(editing, edit);
  const saveOver = useSaveOver<AccountProfile>();
  /** What was saved elsewhere comes into the boxes that were not touched; the words typed here stay. */
  const takeNewer = async (form: HTMLFormElement) => {
    setBusy(true);
    try {
      const fresh = await onStale(), then = { ...fresh.contact, ...fresh.emergency } as Record<FieldName, string>;
      for (const field of fields) { const box = form.elements.namedItem(field.name) as HTMLInputElement | HTMLSelectElement | null; if (box && box.value.trim() === from[field.name]) box.value = then[field.name]; }
      setFrom(then); setStale(false); setError("");
    } catch (caught) { setError(trainingErrorMessage(caught, t("me.saveFailed"))); } finally { setBusy(false); }
  };
  const close = () => { setEditing(false); setError(""); setWrong(null); setStale(false); setBusy(false); };
  const shown = (field: FieldSpec) => { const value = now[field.name]; return !value ? t("me.empty") : field.choice && RELATION[value] ? t(RELATION[value]) : value; };
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget, data = new FormData(form);
    const typed = Object.fromEntries(fields.map(f => [f.name, String(data.get(f.name) ?? "").trim()])) as Record<FieldName, string>;
    const since = (was: Record<FieldName, string>) => Object.fromEntries(Object.entries(typed).filter(([name, value]) => value !== was[name as FieldName]));
    if (!Object.keys(since(from)).length && !saveOver.waits("me")) { close(); return; }
    setBusy(true); setError(""); setWrong(null);
    try { 
      onSaved(await saveOver("me", typed, async before => {
        const changes = since(before ? { ...before.contact, ...before.emergency } as Record<FieldName, string> : from); // the words of before may be what the lost save has changed
        return before && !Object.keys(changes).length ? before : accountApi.update((before ?? me).revision, changes);
      }));
      close();
    } catch (caught) {
      setStale(caught instanceof TrainingApiError && caught.code === "STALE_PROFILE");
      const message = trainingErrorMessage(caught, t("me.saveFailed"));
      const named = message.startsWith("Liên hệ khẩn cấp") ? (String(data.get("emergency_name") ?? "").trim() ? "emergency_phone" : "emergency_name")
        : fields.find(f => message.startsWith(SERVER_NAME[f.name]))?.name;
      setError(message);
      setBusy(false);
      if (named) { setWrong(named); (form.elements.namedItem(named) as HTMLElement | null)?.focus(); }
    }
  };
  const flag = (name: FieldName) => wrong === name ? { "aria-invalid": true, "aria-describedby": errorId } : {};
  return (
    <section className="campus-panel rec-panel" aria-label={t(title)}>
      <div className="campus-panel-head"><h2>{t(title)}</h2>{!editing && <button ref={edit} type="button" className="campus-text-button" onClick={() => { setFrom(now); setEditing(true); }}>{t("me.edit")}<span className="sr-only"> {t(title)}</span></button>}</div>
      <p className="campus-note">{t(note)}</p>
      {!editing ? <Facts items={fields.map(field => ({ label: t(field.label), value: shown(field) }))} /> : (
        <form className="campus-checked-form" noValidate aria-label={t(title)} onSubmit={event => void save(event)}>
          <div className="campus-fields">{fields.map((field, index) => (
            <label key={field.name} className="campus-field" data-wide={field.max > 100 || undefined}><span>{t(field.label)}</span>
              {field.choice ? <select name={field.name} {...flag(field.name)} defaultValue={from[field.name]}><option value="">{t("me.choose")}</option>{me.relations.map(value => <option key={value} value={value}>{RELATION[value] ? t(RELATION[value]) : value}</option>)}</select>
                : <input name={field.name} {...flag(field.name)} type={field.type} autoComplete={field.complete ?? "off"} maxLength={field.max} defaultValue={from[field.name]} autoFocus={index === 0} />}</label>
          ))}</div>
          {error && <p id={errorId} role="alert" className="campus-field-error">{error}</p>}
          <div className="campus-form-foot">
            {stale ? <button type="button" className="fluent-btn-primary" disabled={busy} onClick={event => void takeNewer(event.currentTarget.form!)}>{t("me.reload")}</button> : <button ref={submit} type="submit" className="fluent-btn-primary" disabled={busy}>{t(busy ? "me.saving" : "me.save")}</button>}
            <button type="button" className="fluent-btn-secondary" onClick={close}>{t("me.close")}</button>
          </div>
        </form>
      )}
    </section>
  );
}

function Password({ me, onDone }: { me: AccountProfile; onDone: () => void }) {
  const { t, language } = useLanguage();
  const [open, setOpen] = useState(false);
  const { changeable, changed_at, why, rules } = me.password;
  const toggle = useRef<HTMLButtonElement>(null);
  useFocusKept(open, toggle);
  return (
    <section className="campus-panel rec-panel" aria-label={t("pwd.section")}>
      <div className="campus-panel-head"><h2>{t("pwd.section")}</h2>{changeable && <button ref={toggle} type="button" className="campus-text-button" aria-expanded={open} onClick={() => setOpen(value => !value)}>{t(open ? "me.close" : "pwd.title")}</button>}</div>
      <p className="campus-note">{!changeable ? language === "en" ? t("pwd.elsewhere") : why : changed_at ? t("pwd.changed", { when: whenIn(changed_at, t) }) : t("pwd.neverChanged")}</p>
      {open && changeable && <PasswordForm rules={rules} username={me.username} onDone={() => { setOpen(false); onDone(); }} />}
    </section>
  );
}

/** Devices shown before "Xem thêm": an account used for months has hundreds of sign-ins. */
const SESSIONS_SHOWN = 5;

function Sessions() {
  const t = useT();
  const confirm = useConfirm();
  const list = useLoad("account-sessions", accountApi.sessions);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await work(); list.reload(); } catch (caught) { setError(trainingErrorMessage(caught, t("ses.failed"))); } finally { setBusy(false); }
  };
  const closeOne = async (item: AccountSession) => {
    const device = item.device ? deviceText(item.device) : t("ses.unknown");
    if (await confirm({ title: t("ses.closeAsk", { device }), description: t("ses.closeNote", { when: whenIn(item.created_at, t) }), confirmLabel: t("ses.close"), cancelLabel: t("rec.back"), destructive: true })) await act(() => accountApi.close(item.id));
  };
  const closeOthers = async () => { if (await confirm({ title: t("ses.othersAsk"), description: t("ses.othersNote"), confirmLabel: t("ses.others"), cancelLabel: t("rec.back"), destructive: true })) await act(accountApi.closeOthers); };
  // This device first, so that it is never among those folded away.
  const items: AccountSession[] = [...(list.data ?? [])].sort((a, b) => Number(b.current) - Number(a.current));
  const [all, setAll] = useState(false);
  return (
    <section className="campus-panel rec-panel" aria-label={t("ses.title")}>
      <div className="campus-panel-head"><h2>{t("ses.title")}</h2>{items.some(item => !item.current) && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void closeOthers()}>{t("ses.others")}</button>}</div>
      {list.error || list.forbidden ? <LoadError message={list.error} denied={t("me.noAccess")} onRetry={list.reload} /> : !list.data ? <Loading label={t("ses.loading")} /> : (
        <ul className="campus-entries">{(all ? items : items.slice(0, SESSIONS_SHOWN)).map(item => (
          <li key={item.id} className="campus-entry"><MonitorSmartphone size={24} aria-hidden="true" />
            <div className="campus-entry-what"><strong>{item.device ? deviceText(item.device) : t("ses.unknown")}</strong><span>{t("ses.since", { when: whenIn(item.created_at, t) })}{item.network && ` · ${item.network === "loopback" ? t("ses.sameMachine") : t("ses.network", { network: item.network })}`}</span></div>
            {item.current ? <span className="campus-pill" data-tone="success">{t("ses.here")}</span> : <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void closeOne(item)}>{t("ses.close")}<span className="sr-only"> {item.device ? deviceText(item.device) : t("ses.unknown")}</span></button>}</li>
        ))}</ul>
      )}
      {!all && items.length > SESSIONS_SHOWN && <button type="button" className="campus-text-button rec-ask" onClick={() => setAll(true)}>{t("ses.more", { n: items.length - SESSIONS_SHOWN })}</button>}
      {list.data && items.length === 0 && <p className="campus-note">{t("ses.none")}</p>}
      <p className="campus-note">{t("ses.hint")}</p>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
    </section>
  );
}
