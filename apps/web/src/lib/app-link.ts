/** A stored in-app address as this version of the web serves it. Announcement notices saved before 22/12/2026 point to
 *  "/announcements/<id>", which was never a page; the same announcement opens at "/announcements?id=<id>". */
export function appLink(link: string | null | undefined): string | null {
  if (!link?.startsWith("/") || link.startsWith("//")) return null;
  const old = /^\/announcements\/([0-9a-f-]{36})$/i.exec(link);
  return old ? `/announcements?id=${old[1]}` : link;
}
