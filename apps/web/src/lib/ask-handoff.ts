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
