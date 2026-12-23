import { vi, type MessageKey } from "./vi";

export type Language = "vi" | "en";
type Messages = Record<MessageKey, string>;
// English is fetched when someone reads in it: it is as large as the Vietnamese text and most people never need it.
export const MESSAGES: Partial<Record<Language, Messages>> & { vi: Messages } = { vi };
let fetchingEnglish: Promise<void> | null = null;

export function registerEnglish(messages: Messages): void { MESSAGES.en = messages; }

/** Null when the text of the language is already here; otherwise a promise for it. A failed download can be tried again. */
export function loadLanguage(language: Language): Promise<void> | null {
  if (MESSAGES[language]) return null;
  fetchingEnglish ??= import("./en").then(module => registerEnglish(module.en)).finally(() => { fetchingEnglish = null; });
  return fetchingEnglish;
}
