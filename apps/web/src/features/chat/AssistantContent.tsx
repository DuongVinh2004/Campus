import { useEffect, useState } from "react";

type Answer = typeof import("./ChatMarkdown").AssistantContent;
let drawn: Answer | null = null;

/** Called by ChatMarkdown itself as soon as it has loaded. */
export const provideAnswer = (answer: Answer) => { drawn = answer; };
/** The Markdown reader is a fifth of the code of the chat page and nothing needs it before the first answer, so it comes once the page is drawn. */
export const loadAnswer = () => import("./ChatMarkdown");

export function AssistantContent(props: Parameters<Answer>[0]) {
  const [state, setState] = useState<"wait" | "ready" | "failed">(drawn ? "ready" : "wait");
  useEffect(() => {
    let here = true;
    if (state === "wait") loadAnswer().then(() => here && setState("ready"), () => here && setState("failed"));
    return () => { here = false; };
  }, [state]);
  const Shown = state === "ready" ? drawn : null;
  if (Shown) return <Shown {...props} />;
  return state === "failed" ? <div className="chat-prose" style={{ whiteSpace: "pre-line" }}>{props.content}</div> // the words matter more than their form
    : <div className="chat-prose" aria-busy="true"><span className="campus-skeleton" style={{ display: "block", height: 72, borderRadius: 12 }} /></div>;
}
