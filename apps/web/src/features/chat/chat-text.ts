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

// The sentences with which the assistant asks which cohort and programme a question is about. ask-back-sentences.json lists them; a test
// on the server's side keeps that list equal to what the server writes.
const ASKS_WHO = [/Mức này phụ thuộc vào ([^.]+)\. Bạn cho biết thêm/, /Bạn học (ngành nào, [^?]+)\?/, /Nếu bạn học (ngành, hệ hoặc khóa khác)/,
  /Bạn ghi tên đầy đủ của (ngành, .+?) để mình tra lại/, /Bạn cho biết (.+?) để mình tra đúng nguồn/];
export function asksWho(text: string): { cohort: boolean; program: boolean } {
  const asked = ASKS_WHO.map(pattern => pattern.exec(text)?.[1]).find(Boolean) ?? "";
  return { cohort: /khóa/.test(asked), program: /ngành/.test(asked) };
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
