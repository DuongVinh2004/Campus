/**
 * A question typed outside the chat page (the "Hôm nay" page, the search bar) is sent as soon as the chat opens, so nobody has
 * to press "send" twice. The mark is kept in this tab's own storage and used once: a link from somewhere else that merely
 * carries `?q=` still only fills the box.
 */
const KEY = "campus247_ask";

export function markAsk(question: string): void {
  try { window.sessionStorage.setItem(KEY, question.trim()); } catch { /* storage refused: the box is filled, the person sends it */ }
}

export function takeAsk(question: string): boolean {
  try {
    const marked = window.sessionStorage.getItem(KEY);
    if (marked !== null) window.sessionStorage.removeItem(KEY);
    return !!marked && marked === question;
  } catch {
    return false;
  }
}

/**
 * A question that could not be sent because nobody was signed in any more. It waits for the sign-in in this tab's own storage, never in an
 * address (addresses end up in logs and in the browser's history), and goes back to the box of the person who wrote it, not of the next one.
 */
const UNSENT = "campus247_unsent";
const UNSENT_MS = 30 * 60_000;

export function keepUnsent(question: string, owner = ""): void {
  try { window.sessionStorage.setItem(UNSENT, JSON.stringify({ question, owner, at: Date.now() })); } catch { /* storage refused: it has to be typed again */ }
}

/** `reader`: who is signed in now. What a visitor wrote goes to whoever signs in next. */
export function takeUnsent(reader: string): string {
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(UNSENT) ?? "null");
    window.sessionStorage.removeItem(UNSENT);
    return kept && typeof kept.question === "string" && (!kept.owner || kept.owner === reader) && Date.now() - kept.at < UNSENT_MS ? kept.question : "";
  } catch {
    return "";
  }
}
