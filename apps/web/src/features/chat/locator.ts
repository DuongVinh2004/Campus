// Where in a document a citation points, in words a student reads ("Điều 12 · Trang 111"). The retrieval locator also
// carries the document title again and a character range ("chars 0:2437"): both are for machines and are left out here.
// Display only: the stored citation and its source check keep the full locator.

export type Locator = { section_path?: string | null; paragraph_id?: string | null; page_start?: number | null; page_end?: number | null };

const CHAR_RANGE = /^chars?\s+\d+\s*[:-]\s*\d+$/i;
const PAGE = /^(trang|page|tr\.)\s*(\d+)(\s*[-–]\s*\d+)?$/i;

function pages(locator: Locator): string {
  const start = locator.page_start;
  if (start == null) return "";
  return locator.page_end != null && locator.page_end !== start ? `Trang ${start}–${locator.page_end}` : `Trang ${start}`;
}

export function readableLocator(locator: Locator, title?: string | null): string {
  const name = (title ?? "").trim().toLocaleLowerCase("vi");
  const parts = (locator.section_path ?? "").split("·").map((part) => part.trim()).filter(Boolean)
    .filter((part) => !CHAR_RANGE.test(part) && part.toLocaleLowerCase("vi") !== name)
    .map((part) => { const page = PAGE.exec(part); return page ? `Trang ${page[2]}${page[3] ? page[3].replace(/\s/g, "").replace("-", "–") : ""}` : part; });
  if (!parts.some((part) => part.startsWith("Trang ")) && pages(locator)) parts.push(pages(locator));
  if (parts.length) return parts.join(" · ");
  return (locator.paragraph_id ?? "").trim() || pages(locator);
}

/** A machine reference (version slug with a long hex/UUID tail), not a label a student can read. */
export function internalRef(ref: string): boolean {
  return /[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}/i.test(ref) || /^metadata-/i.test(ref);
}
