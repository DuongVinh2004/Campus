import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { useT } from "../../lib/i18n";
import "@/lib/i18n/chat";

type Answer = typeof import("./ChatMarkdown").AssistantContent;
let drawn: Answer | null = null;

/** Called by ChatMarkdown itself as soon as it has loaded. */
export const provideAnswer = (answer: Answer) => { drawn = answer; };
/** The Markdown reader is a fifth of the code of the chat page and nothing needs it before the first answer, so it comes once the page is drawn. */
export const loadAnswer = () => import("./ChatMarkdown");

/** An answer without its form, for when the reader could not be fetched: the words matter more than how they stand. */
function Plain({ content, blocks = [], onRetry }: Parameters<Answer>[0] & { onRetry: () => void }) {
  const t = useT();
  const words = content.replace(/\[(\d+)\]\(#nguon-\d+\)/g, "[$1]").replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, "$1 ($2)").replace(/^#{1,6} +/gm, "").replace(/\*\*(.+?)\*\*/g, "$1");
  const lines = blocks.flatMap((block) => block.type === "steps" ? block.items.map((item, i) => `${i + 1}. ${item}`)
    : block.type === "table" ? block.rows.map((row) => row.map((cell, i) => `${block.columns[i]}: ${cell}`).join("; ")) : block.type === "status" ? [block.text] : []);
  return <div className="chat-prose">
    <p style={{ whiteSpace: "pre-line" }}>{[words, ...lines].join("\n")}</p>
    <button type="button" className="campus-text-button" onClick={onRetry}><RefreshCw size={18} aria-hidden="true" />{t("chatx.form")}</button>
  </div>;
}

export function AssistantContent(props: Parameters<Answer>[0]) {
  const [state, setState] = useState<"wait" | "ready" | "failed">(drawn ? "ready" : "wait");
  useEffect(() => {
    let here = true;
    if (state === "wait") loadAnswer().then(() => here && setState("ready"), () => here && setState("failed"));
    return () => { here = false; };
  }, [state]);
  const Shown = state === "ready" ? drawn : null;
  if (Shown) return <Shown {...props} />;
  return state === "failed" ? <Plain {...props} onRetry={() => setState("wait")} />
    : <div className="chat-prose" aria-busy="true"><span className="campus-skeleton" style={{ display: "block", height: 72, borderRadius: 12 }} /></div>;
}
