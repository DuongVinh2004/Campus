import PageLink from "@/components/shared/PageLink";
import React, { createContext, useContext, useState, type ReactNode } from "react";
import ReactMarkdown, { defaultUrlTransform, type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy, Lightbulb, Mail, Phone } from "lucide-react";
import { useT } from "@/lib/i18n";
import { answerShapes } from "./answer-shapes";
import { copyText } from "./chat-text";

export type AssistantBlock =
  | { type: "steps"; items: string[] }
  | { type: "table"; columns: string[]; rows: string[][] }
  | { type: "status"; state: "pending" | "completed" | "interrupted" | "error"; text: string }
  | { type: "proposal"; title: string; changes: Array<{ field: string; before: string; after: string }>; action_authority: "none" }
  | { type: "navigation"; label: string; path: "/services" | "/my-requests" | "/privacy" | "/student/certificate" | "/student/complaint" | "/staff"; audience: "student" | "staff" };

const CITE = "#nguon-";
const CiteContext = createContext<((index: number) => void) | undefined>(undefined);

/** Turns the server's `[CIT-001]` marks into links, so a number in the answer opens the source behind it. Marks without a source stay plain text. */
export function linkCitations(text: string, known: ReadonlySet<number>): string {
  return text.replace(/\s?\[CIT-(\d{3})\]/g, (mark, digits: string) => {
    const n = Number(digits);
    return known.has(n) ? ` [${n}](${CITE}${n})` : `${mark.startsWith(" ") ? " " : ""}[${n}]`;
  });
}

function CodeBlock({ children, language }: { children: string; language?: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    if (!await copyText(children)) return;
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return <div className="chat-code">
    <div><span>{language || t("chat2.5")}</span>
      <button type="button" onClick={() => void copy()} aria-label={copied ? t("chat.47") : t("chat.24")}>
        {copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}{copied ? t("chat.23") : t("chat.24")}
      </button></div>
    <pre tabIndex={0}><code>{children}</code></pre>
  </div>;
}

function Table({ children }: { children?: ReactNode }) {
  const t = useT();
  return <div className="chat-table" tabIndex={0} role="region" aria-label={t("chatx.table")}><table>{children}</table></div>;
}

function Link({ href = "", children }: { href?: string; children?: ReactNode }) {
  const t = useT();
  const onCite = useContext(CiteContext);
  if (href.startsWith(CITE)) {
    const n = Number(href.slice(CITE.length));
    return <button type="button" className="chat-cite" onClick={() => onCite?.(n)} aria-label={t("chatx.cite", { n })}>{children}</button>;
  }
  if (/^(?:tel|mailto):/.test(href)) return <a href={href} className="chat-contact">{href.startsWith("tel:") ? <Phone size={14} aria-hidden="true" /> : <Mail size={14} aria-hidden="true" />}{children}</a>;
  return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
}

/** The library drops every address it does not know; a telephone number found by answer-shapes is digits only. */
const keepUrl = (url: string) => /^tel:\d+$/.test(url) ? url : defaultUrlTransform(url);
const WRITING = [[answerShapes, { writing: true }]] as const;
const WRITTEN = [answerShapes] as const;

const MARKDOWN: Components = {
  a: Link,
  // The page already has its h1; a heading inside an answer starts one level lower.
  h1: ({ children }) => <h2>{children}</h2>,
  table: Table,
  li: ({ className, children }) => className?.includes("answer-derived")
    ? <li className={className}><Lightbulb size={19} aria-hidden="true" /><div>{children}</div></li> : <li className={className}>{children}</li>,
  code: ({ className, children }) => {
    const language = /language-(\w+)/.exec(className || "")?.[1];
    return language || String(children).includes("\n")
      ? <CodeBlock language={language}>{String(children).replace(/\n$/, "")}</CodeBlock> : <code>{children}</code>;
  },
  pre: ({ children }) => <>{children}</>,
};

export function AssistantContent({ content, blocks = [], audience, components, onCite, answered = false }: {
  content: string; blocks?: AssistantBlock[]; audience?: "student" | "staff"; components?: Components; onCite?: (index: number) => void;
  /** A finished answer with sources: its lists of amounts, dates and steps get their own form. */
  answered?: boolean;
}) {
  const t = useT();
  const text = (value: unknown): value is string => typeof value === "string" && value.length <= 4000;
  const safe = (Array.isArray(blocks) ? blocks : []).slice(0, 12).filter(block => block && (
    block.type === "steps" ? Array.isArray(block.items) && block.items.length <= 20 && block.items.every(text)
      : block.type === "table" ? Array.isArray(block.columns) && block.columns.length <= 12 && block.columns.every(text) && Array.isArray(block.rows) && block.rows.length <= 100 && block.rows.every(row => Array.isArray(row) && row.length === block.columns.length && row.every(text))
        : block.type === "status" ? ["pending", "completed", "interrupted", "error"].includes(block.state) && text(block.text)
          : block.type === "proposal" ? block.action_authority === "none" && text(block.title) && Array.isArray(block.changes) && block.changes.length <= 30 && block.changes.every(change => text(change.field) && text(change.before) && text(change.after))
            : block.type === "navigation" && block.audience === audience && text(block.label) && (audience === "student" ? ["/services", "/my-requests", "/privacy", "/student/certificate", "/student/complaint"] : ["/staff", "/privacy"]).includes(block.path)));
  return <div className="chat-prose">
    <CiteContext.Provider value={onCite}><ReactMarkdown skipHtml remarkPlugins={[remarkGfm]} rehypePlugins={[...(answered ? WRITTEN : WRITING)] as never} urlTransform={keepUrl} components={{ ...MARKDOWN, ...components,
      img: ({ alt }) => <span>{alt || t("chat.43")}</span>,
    }}>{content}</ReactMarkdown></CiteContext.Provider>
    {safe.map((block, index) => <div key={index} className="chat-block">{block.type === "steps" ? <ol>{block.items.map((item, i) => <li key={i}>{item}</li>)}</ol>
      : block.type === "table" ? <div className="chat-table" tabIndex={0} role="region" aria-label={t("chatx.table")}><table><thead><tr>{block.columns.map((cell, i) => <th key={i}>{cell}</th>)}</tr></thead><tbody>{block.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>)}</tbody></table></div>
        : block.type === "status" ? <p role="status">{({ pending: t("chat2.1"), completed: t("chat2.2"), interrupted: t("chat2.3"), error: t("chat2.4") })[block.state]} · {block.text}</p>
          : block.type === "proposal" ? <div className="chat-proposal"><p><strong>{block.title} · {t("chatm.1")}</strong></p>{block.changes.map((change, i) => <p key={i}>{change.field}: {change.before} → {change.after}</p>)}</div>
            : <PageLink href={block.path} className="fluent-btn-secondary">{block.label}</PageLink>}</div>)}
  </div>;
}
