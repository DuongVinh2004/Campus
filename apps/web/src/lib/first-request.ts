import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

// Who is signed in and which features are on: nearly every page asks both before it can ask for anything else, and could
// only do so once all its code had arrived. The document sends them itself, so the answers are waiting when the code starts.
type First = "me" | "features";
const PATHS: Record<First, string> = { me: "/v1/users/me", features: "/v1/features" };
/** An answer older than this is not used: the page asks again. */
const FRESH_MS = 30_000;

declare global {
  interface Window { __campusFirst?: { at: number } & Partial<Record<First, Promise<Response>>> }
}

/** Runs in <head>, before any file has been downloaded. A failure is left to the page, which asks again. */
export const FIRST_REQUEST_SCRIPT = `(function(){try{
if(/^\\/(login|offline)/.test(location.pathname))return;
var w=window.__campusFirst={at:Date.now()},p=${JSON.stringify(PATHS)};
for(var k in p){w[k]=fetch(${JSON.stringify(CAMPUS_API_BASE_URL)}+p[k],{credentials:"include",cache:"no-store"});w[k].catch(function(){})}
}catch(e){}})();`;

/** The answer the document asked for, given to one caller only; null when there is none, or it is too old. */
export function takeFirst(name: First): Promise<Response> | null {
  const first = typeof window === "undefined" ? undefined : window.__campusFirst;
  const answer = first?.[name];
  if (!first || !answer) return null;
  delete first[name];
  return Date.now() - first.at < FRESH_MS ? answer : null;
}
