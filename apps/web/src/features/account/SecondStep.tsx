"use client";

// The second step of one's own sign-in: a code from an app on the phone. The secret and the recovery codes are shown once and kept nowhere here.
import React, { useMemo, useRef, useState } from "react";
import { Check, Copy, ShieldCheck, Smartphone } from "lucide-react";
import { useFocusKept } from "@/components/shared/focus";
import { announceSessionChange } from "@/features/learning/learning-session";
import { Loading, LoadError, useLoad } from "@/features/records/shared";
import { accountApi } from "@/lib/account-api";
import { useT } from "@/lib/i18n";
import { qrPath } from "@/lib/qr";
import { trainingErrorMessage } from "@/lib/training-api";
import { fullDate } from "@/lib/vn-date";

type Work = "phone" | "codes" | "off";

/** The part of the account page. `forced`: the account has to have it, and nothing else is open until it does. */
export function SecondStep({ forced, onDone, onTurnedOn }: { forced?: boolean; onDone?: () => void; onTurnedOn?: () => void }) {
  const t = useT();
  const mine = useLoad("account-second-step", accountApi.secondStep);
  const [work, setWork] = useState<Work | null>(null);
  const [setup, setSetup] = useState<{ secret: string; link: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const now = mine.data;

  const run = async (call: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await call(); } catch (caught) { setError(trainingErrorMessage(caught, t("two.failed"))); } finally { setBusy(false); }
  };
  const stop = () => { setWork(null); setSetup(null); setError(""); };
  const begin = (code: string) => run(async () => { setSetup(await accountApi.beginSecondStep(code)); setWork(null); });
  const send = (code: string) => work === "phone" ? begin(code) : run(async () => {
    if (work === "off") { await accountApi.turnOffSecondStep(code); mine.reload(); } else setCodes((await accountApi.newRecoveryCodes(code)).recovery_codes);
    stop();
  });
  const confirm = (code: string) => run(async () => {
    const made = await accountApi.confirmSecondStep(code);
    setCodes(made.recovery_codes); stop();
    announceSessionChange(); // the other devices of this account were signed out
    onTurnedOn?.();
  });
  const saved = () => { setCodes(null); if (onDone) onDone(); else mine.reload(); };

  return (
    <section className="campus-panel rec-panel" aria-label={t("two.title")}>
      <div className="campus-panel-head"><h2>{t(forced ? "two.forcedTitle" : "two.title")}</h2>{now?.on && !codes && <span className="campus-pill" data-tone="success"><ShieldCheck size={16} aria-hidden="true" />{t("two.on")}</span>}</div>
      {mine.error || mine.forbidden ? <LoadError message={mine.error} denied={t("me.noAccess")} onRetry={mine.reload} /> : !now ? <Loading label={t("two.loading")} />
        : codes ? <RecoveryCodes codes={codes} onSaved={saved} />
        : setup ? <NewPhone setup={setup} busy={busy} onSend={confirm} onClose={stop} />
        : <>
          <p className="campus-note">{now.on ? t("two.since", { when: now.since ? fullDate(now.since) : "", left: now.recovery_left }) : t(now.required ? "two.required" : "two.what")}</p>
          {work ? <CodeForm key={work} label={t("two.now")} hint={t("two.nowHint")} submit={t(work === "phone" ? "two.change" : work === "codes" ? "two.newCodes" : "two.off")} danger={work === "off"} busy={busy} onSend={send} onClose={stop} />
            : now.on ? <div className="rec-actions">
              <button type="button" className="fluent-btn-secondary" onClick={() => setWork("phone")}><Smartphone size={18} aria-hidden="true" />{t("two.change")}</button>
              <button type="button" className="campus-text-button" onClick={() => setWork("codes")}>{t("two.newCodes")}</button>
              {!now.required && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setWork("off")}>{t("two.off")}</button>}
            </div>
            : <div className="rec-actions"><button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void begin("")}><ShieldCheck size={18} aria-hidden="true" />{t("two.start")}</button></div>}
        </>}
      {error && <p role="alert" className="campus-field-error">{error}</p>}
    </section>
  );
}

/** One box for a code of the app or, where `hint` says so, a recovery code. */
function CodeForm({ label, hint, submit, danger, digits, busy, onSend, onClose }: {
  label: string; hint?: string; submit: string; danger?: boolean; digits?: boolean; busy: boolean; onSend: (code: string) => Promise<void>; onClose: () => void;
}) {
  const t = useT();
  const button = useRef<HTMLButtonElement>(null);
  useFocusKept(busy, button);
  return (
    <form className="acc-password" noValidate aria-label={submit} onSubmit={event => {
      event.preventDefault();
      const box = event.currentTarget.elements.namedItem("code") as HTMLInputElement;
      if (!box.value.trim()) { box.focus(); return; }
      void onSend(box.value).then(() => { box.select(); });
    }}>
      <label className="campus-field"><span>{label}</span>
        <input name="code" className="acc-digits" autoFocus required autoComplete="one-time-code" inputMode={digits ? "numeric" : undefined} autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={20} />
        {hint && <small>{hint}</small>}</label>
      <div className="campus-form-foot">
        <button ref={button} type="submit" className={danger ? "btn-danger" : "fluent-btn-primary"} disabled={busy}>{busy ? t("two.checking") : submit}</button>
        <button type="button" className="fluent-btn-secondary" onClick={onClose}>{t("rec.back")}</button>
      </div>
    </form>
  );
}

function NewPhone({ setup, busy, onSend, onClose }: { setup: { secret: string; link: string }; busy: boolean; onSend: (code: string) => Promise<void>; onClose: () => void }) {
  const t = useT();
  const code = useMemo(() => qrPath(setup.link), [setup.link]);
  return (
    <div className="acc-second">
      <ol className="acc-steps">
        <li><p>{t("two.scan")}</p>
          {code && <svg className="acc-qr" role="img" aria-label={t("two.qr")} viewBox={`0 0 ${code.size} ${code.size}`} shapeRendering="crispEdges"><rect width="100%" height="100%" fill="#fff" /><path d={code.path} fill="#000" /></svg>}
          <p><a className="campus-text-button" href={setup.link}><Smartphone size={18} aria-hidden="true" />{t("two.open")}</a></p>
          <p className="acc-code"><span>{t("two.key")}</span><strong className="acc-secret">{setup.secret.replace(/(.{4})(?=.)/g, "$1 ")}</strong><CopyButton text={setup.secret} label={t("two.copyKey")} /></p>
        </li>
        <li><p>{t("two.enter")}</p></li>
      </ol>
      <CodeForm label={t("two.shown")} submit={t("two.confirm")} digits busy={busy} onSend={onSend} onClose={onClose} />
    </div>
  );
}

function RecoveryCodes({ codes, onSaved }: { codes: string[]; onSaved: () => void }) {
  const t = useT();
  return (
    <div className="acc-second" data-testid="recovery-codes">
      <h3>{t("two.recovery")}</h3>
      <p>{t("two.recoveryNote")}</p>
      <ul className="acc-recovery">{codes.map(code => <li key={code}><code>{code}</code></li>)}</ul>
      <div className="rec-actions">
        <CopyButton text={codes.join("\n")} label={t("two.copyCodes")} />
        <button type="button" className="fluent-btn-primary" onClick={onSaved}>{t("two.saved")}</button>
      </div>
    </div>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const copy = async () => { try { await navigator.clipboard.writeText(text); setCopied(true); } catch { setCopied(false); } };
  return (
    <button type="button" className="campus-text-button" onClick={() => void copy()}>
      {copied ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}{copied ? t("me.copied") : label}</button>
  );
}
