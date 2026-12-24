/** What this browser keeps about one person: gone when they sign out, and never left for the next one (a shared computer). */
const PERSONAL = ["campus247.lecture-tutor.", "campus:sent-drafts"];

const personalKeys = () => Object.keys(window.localStorage).filter(key => PERSONAL.some(prefix => key.startsWith(prefix)));

/** Everything: the conversations with the lecture assistant, half-written replies and hand-overs. The theme, the language and the menu stay. */
export function forgetPerson(): void {
  try { personalKeys().forEach(key => window.localStorage.removeItem(key)); window.sessionStorage.clear(); } catch { /* storage refused */ }
}

/** Another account signed in without a sign-out before it (the session had ended): keep only what carries this account's id. */
export function forgetOthers(actorId: string): void {
  try {
    const mine = (key: string) => key.includes(actorId);
    personalKeys().filter(key => key.startsWith(PERSONAL[0]) && !mine(key)).forEach(key => window.localStorage.removeItem(key));
    Object.keys(window.sessionStorage).filter(key => key.startsWith(DESK_DRAFT) && !mine(key)).forEach(key => window.sessionStorage.removeItem(key));
  } catch { /* storage refused */ }
}

const DESK_DRAFT = "campus247.desk-draft:";
/** Where an officer's unsent answers wait while they look at another page (this tab only). */
export const deskDraftKey = (actorId: string) => `${DESK_DRAFT}${actorId}`;
