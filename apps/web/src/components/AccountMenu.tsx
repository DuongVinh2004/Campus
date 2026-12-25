"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { ChevronsUpDown, Keyboard, Languages, LogIn, LogOut, Moon, ShieldCheck, Sun, UserRoundCog, CircleHelp, CircleUserRound } from "lucide-react";
import { useLanguage, type MessageKey } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";

/** Up to two letters for the avatar: first and last word of the name, the way Vietnamese names are shortened. */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "?";
  return (words.length === 1 ? words[0].slice(0, 1) : words[0][0] + words[words.length - 1][0]).toLocaleUpperCase("vi");
}

export interface AccountMenuProps {
  name: string | null;
  detail: string;
  /** The student code. It has no room under the name in the sidebar, so it is shown where the menu opens. */
  code?: string | null;
  /** The page with one's own details and password is switched on. */
  ownPage?: boolean;
  /** Still asking who is signed in: a placeholder, not "Bạn chưa đăng nhập". */
  waiting?: boolean;
  signedIn: boolean;
  canSignOut: boolean;
  signingOut: boolean;
  onSignOut: () => void;
  onNavigate?: () => void;
  /** Opens the list of keyboard shortcuts. Only the menu of a wide screen offers it. */
  onShortcuts?: () => void;
  /** "menu": a button that opens the choices above it (sidebar). "list": the same choices laid out in the phone menu. */
  layout: "menu" | "list";
}

/** Who is signed in, with everything that belongs to the account rather than to a page: privacy, language, theme, sign-out. */
export function AccountMenu({ name, detail, code, ownPage = false, waiting = false, signedIn, canSignOut, signingOut, onSignOut, onNavigate, onShortcuts, layout }: AccountMenuProps) {
  const { language, setLanguage, switchable, t } = useLanguage();
  const { theme, toggleTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => { if (!rootRef.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      triggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [open]);

  const leave = () => { setOpen(false); onNavigate?.(); };
  const label = (key: MessageKey) => <span className="flex-1 truncate text-left">{t(key)}</span>;
  const person = waiting ? (
    <>
      <span className="campus-avatar campus-skeleton" aria-hidden="true" />
      <span className="campus-account-info campus-account-wait" aria-hidden="true"><span className="campus-skeleton" /><span className="campus-skeleton" /></span>
    </>
  ) : (
    <>
      <span className="campus-avatar" aria-hidden="true">{name ? initials(name) : <LogIn size={18} />}</span>
      <span className="campus-account-info">
        <strong>{name ?? t("account.guest")}</strong>
        <small>{layout === "list" && code ? `${detail} · ${code}` : detail}</small>
      </span>
    </>
  );
  const choices = (
    <>
      {signedIn && ownPage && <Link href="/account" className="campus-account-action" onClick={leave}><CircleUserRound size={18} aria-hidden="true" />{label("nav.account")}</Link>}
      <Link href="/help" className="campus-account-action" onClick={leave}><CircleHelp size={18} aria-hidden="true" />{label("nav.help")}</Link>
      <Link href="/privacy" className="campus-account-action" onClick={leave}><ShieldCheck size={18} aria-hidden="true" />{label("nav.privacy")}</Link>
      {switchable && <button type="button" className="campus-account-action" onClick={() => setLanguage(language === "vi" ? "en" : "vi")}
        aria-label={language === "vi" ? t("lang.switchToEnglish") : t("lang.switchToVietnamese")}>
        <Languages size={18} aria-hidden="true" />{label("account.language")}<span className="campus-account-value" aria-hidden="true">{language === "vi" ? "Tiếng Việt" : "English"}</span>
      </button>}
      <button type="button" className="campus-account-action" onClick={toggleTheme} aria-pressed={theme === "dark"}
        aria-label={theme === "dark" ? t("account.toLight") : t("account.toDark")}>
        {theme === "dark" ? <Moon size={18} aria-hidden="true" /> : <Sun size={18} aria-hidden="true" />}{label("account.theme")}
        <span className="campus-account-value" aria-hidden="true">{theme === "dark" ? t("account.dark") : t("account.light")}</span>
      </button>
      {layout === "menu" && onShortcuts && (
        <button type="button" className="campus-account-action" onClick={() => { setOpen(false); onShortcuts(); }}><Keyboard size={18} aria-hidden="true" />{label("keys.title")}<span className="campus-account-value" aria-hidden="true">?</span></button>
      )}
      <Link href="/login" className="campus-account-action" onClick={leave}>
        {signedIn ? <UserRoundCog size={18} aria-hidden="true" /> : <LogIn size={18} aria-hidden="true" />}{label(signedIn ? "account.switch" : "account.signIn")}
      </Link>
      {canSignOut && (
        <button type="button" className="campus-account-action" data-tone="danger" disabled={signingOut} onClick={onSignOut}>
          <LogOut size={18} aria-hidden="true" />{label(signingOut ? "account.signingOut" : "account.signOut")}
        </button>
      )}
    </>
  );

  if (layout === "list") {
    return (
      <section className="campus-account-list" aria-label={t("account.section")}>
        <div className="campus-account">{person}</div>
        {choices}
      </section>
    );
  }
  return (
    <div className="campus-account-menu" ref={rootRef}>
      {open && <div id={panelId} className="campus-account-panel" role="group" aria-label={t("account.section")}>{name && code && <p className="campus-account-code">{t("account.code")} <strong>{code}</strong></p>}{choices}</div>}
      <button ref={triggerRef} type="button" className="campus-account" aria-expanded={open} aria-controls={open ? panelId : undefined}
        aria-label={name ? `${t("account.of", { name })}${detail ? `, ${detail}` : ""}` : t("account.open")} title={name ?? undefined} onClick={() => setOpen(value => !value)}>
        {person}
        <ChevronsUpDown size={16} className="campus-account-chevron" aria-hidden="true" />
      </button>
    </div>
  );
}
