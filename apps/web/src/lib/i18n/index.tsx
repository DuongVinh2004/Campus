"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useFeatureSwitch } from "@/lib/features";
import { MESSAGES, loadLanguage, type Language } from "./messages";
import { vi, type MessageKey } from "./vi";

export type { Language, MessageKey };
export const LANGUAGE_COOKIE = "lang";
/** Text for a key in a language, with `{name}` placeholders filled from `params`. Vietnamese is the fallback. */
export function interpolate(text: string, params?: Record<string, string | number>): string {
  return params ? text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in params ? String(params[name]) : whole)) : text;
}

export function translate(language: Language, key: MessageKey, params?: Record<string, string | number>): string {
  return interpolate(MESSAGES[language]?.[key] ?? vi[key], params);
}

export function parseLanguage(value: string | null | undefined): Language {
  return value === "en" ? "en" : "vi";
}

function readCookie(): Language {
  try {
    const match = document.cookie.split("; ").find((part) => part.startsWith(`${LANGUAGE_COOKIE}=`));
    return parseLanguage(match?.slice(LANGUAGE_COOKIE.length + 1));
  } catch {
    return "vi";
  }
}

function writeCookie(language: Language): void {
  try {
    document.cookie = `${LANGUAGE_COOKIE}=${language}; path=/; max-age=31536000; samesite=lax`;
  } catch {
    /* the language still changes for this page */
  }
}

interface LanguageContextValue {
  language: Language;
  setLanguage: (language: Language) => void;
  /** False while the administrator has the English interface switched off: everything is Vietnamese and no control offers it. */
  switchable: boolean;
  t: (key: MessageKey, params?: Record<string, string | number>) => string;
}

const LanguageContext = createContext<LanguageContextValue>({
  language: "vi", setLanguage: () => undefined, switchable: true, t: (key, params) => translate("vi", key, params),
});

// An English reader's text starts downloading with the page's own code, not after the page has been drawn.
if (typeof document !== "undefined") void loadLanguage(readCookie())?.catch(() => undefined);

/**
 * The interface language. Vietnamese is the default; the choice is kept in the `lang` cookie and applied to `<html lang>`.
 * It is read in the browser after the first paint (the pages stay static), so an English reader may see Vietnamese for an instant.
 */
export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [chosen, setChosen] = useState<Language>("vi");
  const switchable = useFeatureSwitch()("web.i18n_en");
  const language = switchable ? chosen : "vi"; // the choice itself is kept for when English is back

  const wanted = useRef<Language>("vi");
  const show = useCallback((next: Language) => {
    wanted.current = next;
    const fetching = loadLanguage(next);
    if (!fetching) { setChosen(next); return; }
    // The page stays in its language until the text is here, and if the download fails.
    fetching.then(() => { if (wanted.current === next) setChosen(next); }).catch(() => undefined);
  }, []);
  useEffect(() => { show(readCookie()); }, [show]);
  useEffect(() => { document.documentElement.lang = language; }, [language]);

  const setLanguage = useCallback((next: Language) => {
    writeCookie(next);
    show(next);
  }, [show]);

  const value = useMemo<LanguageContextValue>(
    () => ({ language, setLanguage, switchable, t: (key, params) => translate(language, key, params) }), [language, setLanguage, switchable]);
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  return useContext(LanguageContext);
}

export function useT(): LanguageContextValue["t"] {
  return useContext(LanguageContext).t;
}
