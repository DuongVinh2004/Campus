"use client";
import Link from "@/components/shared/PageLink";
import React, { useEffect, useState } from "react";
import { Eye, EyeOff, ArrowRight, BookOpenCheck, ClipboardList, CalendarDays, GraduationCap } from "lucide-react";
import { announceSessionChange } from "../learning/learning-session";
import { Mascot } from "../../components/brand/Mascot";
import { LanguageToggle } from "../../components/LanguageToggle";
import { ThemeToggle } from "../../components/ThemeToggle";
import { ownPage } from "../../lib/app-pages";
import { useT } from "../../lib/i18n";
import { say } from "@/lib/api/page-language";

export function OwnerLogin() {
  const t = useT();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  // The name and the password that were right, while the code of the phone is asked for. In memory only.
  const [entered, setEntered] = useState<{ username: string; password: string } | null>(null);
  useEffect(() => setReady(true), []);
  const features = [
    { icon: BookOpenCheck, text: t("login.feature1") },
    { icon: ClipboardList, text: t("login.feature2") },
    { icon: CalendarDays, text: t("login.feature3") },
  ];
  return (
    <main className="campus-login">
      <section className="campus-login-panel" aria-hidden="true">
        <div className="campus-login-brand campus-login-brand-inverse">
          <span className="campus-login-mark"><GraduationCap size={25} strokeWidth={1.9} /></span>
          <span>Campus 24/7<small>{t("login.subtitle")}</small></span>
        </div>
        <div className="campus-login-pitch">
          <p className="campus-login-panel-title">{t("login.panelTitle")}</p>
          <p className="campus-login-panel-lead">{t("login.panelLead")}</p>
          <ul className="campus-login-features">
            {features.map(({ icon: Icon, text }) => <li key={text}><span><Icon size={20} /></span>{text}</li>)}
          </ul>
        </div>
        <Mascot pose="hello" size={196} onBrand className="campus-login-mascot" />
        <p className="campus-login-panel-foot">{t("auth.footer")}</p>
      </section>

      <title>{`${t("login.title")} · Campus 24/7`}</title>
      <section className="campus-login-side">
        <div className="campus-login-toolbar">
          <ThemeToggle />
          <LanguageToggle />
        </div>
        <div className="campus-login-card space-y-6">
          <div className="campus-login-brand campus-login-brand-compact">
            <span className="campus-login-mark" aria-hidden="true"><GraduationCap size={25} strokeWidth={1.9} /></span>
            <span>Campus 24/7<small>{t("login.subtitle")}</small></span>
          </div>
          <div>
            <h1>{t(entered ? "login.codeTitle" : "login.title")}</h1>
            <p className="mt-2 text-sm leading-relaxed text-[var(--text-secondary)]">{t(entered ? "login.codeNote" : "login.intro")}</p>
            {!entered && <p className="mt-2 text-sm font-semibold leading-relaxed">{t("login.notice")}</p>}
          </div>
          <form method="post" className="space-y-4" onSubmit={async event => {
            event.preventDefault(); setBusy(true); setError("");
            const data = new FormData(event.currentTarget);
            const { username, password } = entered ?? { username: String(data.get("username") ?? "").trim(), password: String(data.get("password") ?? "") };
            try {
              const response = await fetch("/v1/knowledge/platform/session", { method: "POST", credentials: "include",
                headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username, password, ...(entered ? { code: String(data.get("code") ?? "") } : {}) }) });
              if (response.status === 403) {  // the server says when an administrator locked the account; any other 403 is a refusal like a wrong password
                const detail = (await response.json().catch(() => null))?.detail;
                throw new Error(typeof detail === "string" && detail.startsWith("Tài khoản đã bị khóa") ? say(detail, "This account has been locked. Please contact the administrator.")
                  : typeof detail === "string" && detail.startsWith("Mật khẩu tạm đã hết hạn") ? say(detail, "The temporary password has expired. Please ask the administrator for a new one.") : t("login.badCredentials"));
              }
              const told = response.status === 401 ? await response.json().catch(() => null) : null;
              if (told?.code === "SECOND_STEP_REQUIRED") { setEntered({ username, password }); return; }
              if (told?.code === "SECOND_STEP_WRONG") throw new Error(t(String(told.detail).startsWith("Mã này vừa được dùng") ? "login.codeUsed" : "login.codeWrong"));
              if (!response.ok) throw new Error(response.status === 401
                ? t(/^\s|\s$/.test(password) ? "login.spaceInPassword" : "login.badCredentials")
                : response.status === 429 ? t("login.rateLimited")
                : t("login.unavailable"));
              const result = await response.json();
              announceSessionChange();
              if (result.must_change_password || result.must_set_up_second_step) { window.location.assign("/account"); return; }
              const asked = ownPage(new URLSearchParams(window.location.search).get("redirect") ?? "");
              window.location.assign(asked ?? (result.roles?.includes("SUPPORT_OFFICER") ? "/staff" : result.roles?.includes("TRAINING_OFFICER") ? "/training" : result.roles?.includes("ACADEMIC_BOARD") ? "/training/approvals" : result.roles?.some((role: string) => ["LECTURER", "SYSTEM_ADMIN", "STUDENT"].includes(role)) ? "/" : result.roles?.includes("KNOWLEDGE_CONTRIBUTOR") ? "/knowledge/documents" : "/knowledge/sources"));
            } catch (e) { setError(e instanceof Error ? e.message : t("login.unavailable")); } finally { setBusy(false); }
          }}>
            {entered ? <>
            <label className="campus-login-label">{t("login.code")}
              <input key="code" className="fluent-input campus-login-input" name="code" autoFocus required autoComplete="one-time-code" autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={20} /></label>
            </> : <>
            <label className="campus-login-label">{t("login.account")}<input className="fluent-input campus-login-input" name="username" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false} required maxLength={100} /></label>
            <label className="campus-login-label">{t("login.password")}
              <span className="campus-login-password">
                <input className="fluent-input campus-login-input" type={showPassword ? "text" : "password"} name="password" autoComplete="current-password" required maxLength={200} />
                <button type="button" className="campus-login-reveal inline-flex items-center gap-1" aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}>
                  {showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
                  <span>{showPassword ? t("login.hide") : t("login.show")}</span>
                  <span className="sr-only">{t("login.passwordWord")}</span>
                </button>
              </span>
            </label>
            </>}
            <button className="fluent-btn-primary campus-login-submit" disabled={!ready || busy}>{busy ? t("login.busy") : t(entered ? "login.codeSubmit" : "login.submit")}</button>
            {entered && <button type="button" className="campus-login-alt" onClick={() => { setEntered(null); setError(""); }}>{t("login.otherAccount")}</button>}
            {error && <p role="alert" className="rounded-xl border border-[var(--color-danger-border)] bg-[var(--color-danger-subtle)] p-3 text-sm font-medium text-[var(--color-danger)]">{error}</p>}
          </form>
          <Link href="/chat" className="campus-login-alt">
            <span>{t("login.openChat")}</span>
            <ArrowRight size={17} aria-hidden="true" />
          </Link>
          <p className="campus-login-help">{t("login.forgot")} <a href="/help">{t("nav.help")}</a> · <a href="/privacy">{t("nav.privacy")}</a></p>
        </div>
      </section>
    </main>
  );
}
