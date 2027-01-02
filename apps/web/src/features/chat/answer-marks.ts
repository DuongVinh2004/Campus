export type AssistantBlock =
  | { type: "steps"; items: string[] }
  | { type: "table"; columns: string[]; rows: string[][] }
  | { type: "status"; state: "pending" | "completed" | "interrupted" | "error"; text: string }
  | { type: "proposal"; title: string; changes: Array<{ field: string; before: string; after: string }>; action_authority: "none" }
  | { type: "navigation"; label: string; path: "/services" | "/my-requests" | "/privacy" | "/student/certificate" | "/student/complaint" | "/staff"; audience: "student" | "staff" };

export const CITE = "#nguon-";

/** Turns the server's `[CIT-001]` marks into links, so a number in the answer opens the source behind it. Marks without a source stay plain text. */
export function linkCitations(text: string, known: ReadonlySet<number>): string {
  return text.replace(/\s?\[CIT-(\d{3})\]/g, (mark, digits: string) => {
    const n = Number(digits);
    return known.has(n) ? ` [${n}](${CITE}${n})` : `${mark.startsWith(" ") ? " " : ""}[${n}]`;
  });
}
