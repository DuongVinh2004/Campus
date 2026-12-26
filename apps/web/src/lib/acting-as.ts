// Which account this tab is showing. The session cookie belongs to the whole browser: when someone signs in with another account in a
// second tab, a form still open here would be written in that person's name. Every write therefore says whose page it comes from, and
// the server refuses it when the session is no longer theirs (IdentityMiddleware).
export const ACTOR_HEADER = "X-Campus-Actor";

let actor: string | null = null;

export function actAs(id: string | null): void { actor = id; }

/** The headers of a write, with the account of this tab when it is known. */
export function asThisActor(headers: HeadersInit | undefined): HeadersInit | undefined {
  if (!actor) return headers;
  const all = new Headers(headers);
  all.set(ACTOR_HEADER, actor);
  return all;
}
