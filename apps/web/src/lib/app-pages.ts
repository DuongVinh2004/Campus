/** Every page of the app a person can be sent to after signing in. The test compares it with `src/app`. */
export const APP_PAGES = [
  "/", "/account", "/admin", "/admin/features", "/advising", "/announcements", "/announcements/manage", "/chat", "/classes",
  "/exams", "/grades", "/grades/approvals", "/help",
  "/knowledge", "/knowledge/crawl", "/knowledge/documents", "/knowledge/freshness", "/knowledge/policy-graph",
  "/knowledge/policy-impact", "/knowledge/policy-rules", "/knowledge/quality", "/knowledge/sources",
  "/learning", "/memory", "/notifications", "/overview", "/policy/simulator", "/privacy", "/programme", "/registration", "/rooms", "/schedule",
  "/services", "/services/procedures", "/staff", "/student-records", "/teaching", "/tickets", "/training", "/training/approvals", "/training/assignments",
] as const;

/**
 * Where `?redirect=` may lead: one of our own pages, with its query. The address is built from the list above and never
 * from the text itself, so a link to the sign-in page cannot send a person to another site or run a script.
 */
export function ownPage(target: string): string | null {
  const [path, ...query] = target.split("?");
  const page = APP_PAGES.find(item => item === path);
  if (!page) return null;
  return query.length ? page + "?" + query.join("?") : page;
}
