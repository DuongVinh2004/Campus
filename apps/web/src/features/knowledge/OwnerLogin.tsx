"use client";
import React, { useEffect, useState } from "react";
import { Eye, EyeOff, ArrowRight } from "lucide-react";
import { announceSessionChange } from "../learning/learning-session";
import { LanguageToggle } from "../../components/LanguageToggle";
import { ThemeToggle } from "../../components/ThemeToggle";
import { useT } from "../../lib/i18n";

export function OwnerLogin() {
  const t = useT();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  useEffect(() => setReady(true), []);
  return (
    <main className="campus-login">
      <div className="campus-login-card fluent-card border border-[var(--border-color)] bg-[var(--surface-card)] p-6 sm:p-7 shadow-xs space-y-5">
        <div className="campus-login-brand">
          <span className="campus-login-mark" aria-hidden="true">C</span>
          <span>Campus 24/7<small>{t("login.subtitle")}</small></span>
          <div className="ml-auto flex items-center gap-1.5">
            <ThemeToggle />
            <LanguageToggle />
          </div>
        </div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">{t("login.title")}</h1>
          <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-secondary)]">{t("login.intro")}</p>
        </div>
        <form method="post" className="space-y-4" onSubmit={async event => {
          event.preventDefault(); setBusy(true); setError("");
          const data = new FormData(event.currentTarget);
          try {
            const response = await fetch("/v1/knowledge/platform/session", { method: "POST", credentials: "include",
              headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: data.get("username"), password: data.get("password") }) });
            if (!response.ok) throw new Error(response.status === 401 || response.status === 403
              ? t("login.badCredentials")
              : response.status === 429 ? t("login.rateLimited")
              : t("login.unavailable"));
            const result = await response.json();
          announceSessionChange();
            const redirect = new URLSearchParams(window.location.search).get("redirect") || "";
            const internal = redirect.startsWith("/") && !redirect.startsWith("//") && !/[\\\u0000-\u0020\u007f]/.test(redirect);
            window.location.assign(internal ? redirect : result.roles?.includes("SUPPORT_OFFICER") ? "/staff" : result.roles?.some((role: string) => ["LECTURER", "SYSTEM_ADMIN"].includes(role)) ? "/learning" : result.roles?.includes("STUDENT") ? "/chat" : result.roles?.includes("KNOWLEDGE_CONTRIBUTOR") ? "/knowledge/documents" : "/knowledge/sources");
          } catch (e) { setError(e instanceof Error ? e.message : t("login.unavailable")); } finally { setBusy(false); }
        }}>
          <label className="block text-xs font-semibold text-[var(--text-secondary)]">{t("login.account")}<input className="fluent-input mt-1 w-full text-sm" name="username" autoComplete="username" required maxLength={100} /></label>
          <label className="block text-xs font-semibold text-[var(--text-secondary)]">{t("login.password")}
            <span className="campus-login-password">
              <input className="fluent-input mt-1 w-full text-sm" type={showPassword ? "text" : "password"} name="password" autoComplete="current-password" required maxLength={200} />
              <button type="button" className="campus-login-reveal inline-flex items-center gap-1" aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}>
                {showPassword ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
                <span>{showPassword ? t("login.hide") : t("login.show")}</span>
                <span className="sr-only">{t("login.passwordWord")}</span>
              </button>
            </span>
          </label>
          <button className="fluent-btn-primary w-full text-sm font-semibold shadow-xs" disabled={!ready || busy}>{busy ? t("login.busy") : t("login.submit")}</button>
          {error && <p role="alert" className="rounded-xl border border-[var(--color-danger-border)] bg-[var(--color-danger-subtle)] p-3 text-xs font-medium text-[var(--color-danger)]">{error}</p>}
        </form>
        <div className="pt-2 border-t border-[var(--border-color)] text-center">
          <a href="/chat" className="inline-flex min-h-[44px] items-center gap-1.5 text-xs font-medium text-[var(--color-primary)] hover:underline">
            <span>{t("login.openChat")}</span>
            <ArrowRight size={13} aria-hidden="true" />
          </a>
        </div>
      </div>
    </main>
  );
}
