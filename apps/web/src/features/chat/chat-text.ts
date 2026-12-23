/** The answer as plain text: the server's `[CIT-001]` marks read as `[1]`. */
export function displayText(text: string): string {
  return text.replace(/\[CIT-(\d{3})\]/g, (_, number: string) => `[${Number(number)}]`);
}

// The server ends some replies with a "next steps" block (fixed text and values from readable sources). It is shown
// as buttons instead of a bullet list; any other reader of the stored text still sees plain bullets.
const GUIDANCE_MARKER = "Gợi ý hỏi tiếp:";
export function splitGuidance(text: string): { body: string; suggestions: string[] } {
  const at = text.lastIndexOf("\n\n" + GUIDANCE_MARKER + "\n");
  if (at < 0) return { body: text, suggestions: [] };
  const items = text.slice(at + GUIDANCE_MARKER.length + 3).split("\n").map(line => line.trim())
    .filter(line => line.startsWith("- ")).map(line => line.slice(2).trim()).filter(Boolean);
  return items.length ? { body: text.slice(0, at), suggestions: items.slice(0, 5) } : { body: text, suggestions: [] };
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (typeof navigator === "undefined" || !navigator.clipboard) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}
