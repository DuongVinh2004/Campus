"use client";

import React, { useRef, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { useFocusKept } from "@/components/shared/focus";
import { announceSessionChange } from "@/features/learning/learning-session";
import { accountApi } from "@/lib/account-api";
import { useLanguage } from "@/lib/i18n";
import { trainingErrorMessage } from "@/lib/training-api";

/** Changing one's own password. The rules are checked by the API; here only that the two new ones are the same. */
export function PasswordForm({ rules, forced, username, onDone }: { rules: string[]; forced?: boolean; username: string; onDone: () => void }) {
  const { t, language } = useLanguage();
  const [shown, setShown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = useRef<HTMLButtonElement>(null);
  useFocusKept(busy, submit);
  const send = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget, data = new FormData(form);
    const [current, next, again] = ["current", "next", "again"].map(name => String(data.get(name) ?? ""));
    const missing = !current ? "current" : !next ? "next" : next !== again ? "again" : "";
    if (missing) { setError(t(missing === "again" ? "pwd.notSame" : "pwd.fillAll")); form.querySelector<HTMLInputElement>(`[name=${missing}]`)?.focus(); return; }
    setBusy(true); setError("");
    try {
      await accountApi.changePassword(current, next);
      form.reset();
      announceSessionChange(); // the change ended every session of this account; other tabs ask again who is signed in
      onDone();
    } catch (caught) { setError(trainingErrorMessage(caught, t("pwd.failed"))); } finally { setBusy(false); }
  };
  const field = (name: string, label: string, complete: string) => (
    <label className="campus-field" key={name}><span>{label}</span>
      <input name={name} type={shown ? "text" : "password"} autoComplete={complete} autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={200} aria-describedby={name === "next" ? "password-rules" : undefined} onChange={() => error && setError("")} /></label>
  );
  return (
    <form className="acc-password" method="post" noValidate aria-label={t("pwd.title")} onSubmit={event => void send(event)}>
      {/* A password manager stores the new password under this name. */}
      <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
      {field("current", t(forced ? "pwd.temporary" : "pwd.current"), "current-password")}
      {field("next", t("pwd.next"), "new-password")}
      <ul id="password-rules" className="acc-rules">{language === "en" ? <li>{t("pwd.rules")}</li> : rules.map(rule => <li key={rule}>{rule}</li>)}</ul>
      {field("again", t("pwd.again"), "new-password")}
      <button type="button" className="campus-text-button" aria-pressed={shown} onClick={() => setShown(value => !value)}>{shown ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}{t(shown ? "pwd.hide" : "pwd.show")}</button>
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      <div className="campus-form-foot"><button ref={submit} type="submit" className="fluent-btn-primary" disabled={busy}>{t(busy ? "pwd.busy" : "pwd.submit")}</button></div>
    </form>
  );
}
