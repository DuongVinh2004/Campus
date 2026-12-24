/** One of two fixed sentences, in the language the page is shown in (`LanguageProvider` keeps it on `<html lang>`). */
export function say(vi: string, en: string): string {
  return typeof document !== "undefined" && document.documentElement.lang === "en" ? en : vi;
}
