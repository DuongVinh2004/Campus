"use client";
import React, { useEffect, useId, useState } from "react";
import { Expand, FileText, X } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
import type { CitationSourceBinding } from "./CitationSource";
import { sessionLoginHref } from "./local-session";

/** A page of an original file that a cited passage stands on. */
export interface SourceLeaf { binding: CitationSourceBinding; page: number; index?: number; title: string }

const MOST = 6; // pages offered for one answer
const WAIT_MS = 25_000; // the server gives up at 20 s

/** The pages behind these citations, each once. A source without page numbers (a web page) and made-up sample data have none. */
export function leavesOf(citations: { sourceBinding?: CitationSourceBinding; index?: number; title: string }[]): SourceLeaf[] {
  const leaves = new Map<string, SourceLeaf>();
  for (const { sourceBinding: binding, index, title } of citations) {
    const { page_start: first, page_end: last } = binding?.citation.locator ?? {};
    if (!binding || !first || binding.citation.source_status === "SYNTHETIC") continue;
    for (let page = first; page <= (last ?? first); page++) {
      const key = `${binding.citation.document_version_id}:${page}`;
      if (!leaves.has(key)) leaves.set(key, { binding, page, index, title });
    }
  }
  return [...leaves.values()].slice(0, MOST);
}

type Picture = { state: "loading" | "failed" | "none" | "expired" } | { state: "ready"; url: string };

/** Asks for the picture of a page; the browser forgets it when the reader leaves (the server lets nobody keep a copy). */
function usePicture(leaf: SourceLeaf, attempt: number): Picture {
  const [picture, setPicture] = useState<Picture>({ state: "loading" });
  const { conversationId, messageId, citation } = leaf.binding;
  const address = `${CAMPUS_API_BASE_URL}/v1/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/citations/${encodeURIComponent(citation.citation_id)}/page?page=${leaf.page}`;
  useEffect(() => {
    const controller = new AbortController();
    let url = "", left = false;
    setPicture({ state: "loading" });
    const timer = window.setTimeout(() => controller.abort(), WAIT_MS);
    fetch(address, { credentials: "include", cache: "no-store", signal: controller.signal }).then(async response => {
      if (!response.ok) return setPicture({ state: response.status === 401 ? "expired" : [403, 404].includes(response.status) ? "none" : "failed" });
      const file = await response.blob();
      if (left) return;
      if (!file.type.startsWith("image/")) return setPicture({ state: "failed" });
      url = URL.createObjectURL(file);
      setPicture({ state: "ready", url });
    }).catch(() => { if (!left) setPicture({ state: "failed" }); }).finally(() => window.clearTimeout(timer));
    return () => { left = true; controller.abort(); window.clearTimeout(timer); if (url) URL.revokeObjectURL(url); };
  }, [address, attempt]);
  return picture;
}

function Leaf({ leaf }: { leaf: SourceLeaf }) {
  const t = useT();
  const [attempt, setAttempt] = useState(0);
  const [large, setLarge] = useState(false);
  const picture = usePicture(leaf, attempt);
  const heading = useId();
  const caption = t("leaf.caption", { n: leaf.page });
  const alt = t("leaf.alt", { n: leaf.page, title: leaf.title });

  if (picture.state === "expired") return <p role="alert" className="source-leaf-note">{t("sess.1")} <a href={sessionLoginHref(`/chat?conversation_id=${leaf.binding.conversationId}`)}>{t("sess.2")}</a>.</p>;
  if (picture.state === "none") return <p role="status" className="source-leaf-note">{t("leaf.none")}</p>;
  if (picture.state === "failed") return <p role="alert" className="source-leaf-note">{t("leaf.failed")} <button type="button" className="campus-text-button" onClick={() => setAttempt(n => n + 1)}>{t("inbox.retry")}</button></p>;
  return <figure className="source-leaf">
    <div className="source-leaf-window" tabIndex={picture.state === "ready" ? 0 : undefined} role={picture.state === "ready" ? "region" : undefined} aria-label={picture.state === "ready" ? caption : undefined}>
      {picture.state === "ready" ? <img src={picture.url} alt={alt} />
        : <div role="status" className="source-leaf-wait"><span className="sr-only">{t("leaf.loading", { n: leaf.page })}</span><i aria-hidden="true" /></div>}
    </div>
    <figcaption>
      <span><strong>{caption}</strong>{leaf.title}</span>
      <button type="button" className="campus-text-button" disabled={picture.state !== "ready"} onClick={() => setLarge(true)}><Expand size={18} aria-hidden="true" />{t("leaf.larger")}</button>
    </figcaption>
    <AccessibleDialog open={large && picture.state === "ready"} onClose={() => setLarge(false)} labelledBy={heading} className="source-leaf-dialog">
      <header className="campus-sheet-head">
        <h2 id={heading}>{caption}</h2>
        <button type="button" className="campus-icon-btn" onClick={() => setLarge(false)} aria-label={t("leaf.close")}><X size={20} aria-hidden="true" /></button>
      </header>
      <div className="source-leaf-full" tabIndex={0} role="region" aria-label={alt}>
        {picture.state === "ready" && <img src={picture.url} alt={alt} />}
      </div>
    </AccessibleDialog>
  </figure>;
}

/** The original page under the answer, drawn only when somebody asks to see it. */
export function SourcePages({ citations }: { citations: Parameters<typeof leavesOf>[0] }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState(0);
  const leaves = leavesOf(citations);
  if (leaves.length === 0) return null;
  const leaf = leaves[Math.min(chosen, leaves.length - 1)];
  const several = new Set(leaves.map(item => item.index)).size > 1;
  return <div className="source-pages">
    <button type="button" className="source-pages-open" aria-expanded={open} onClick={() => setOpen(value => !value)}>
      <FileText size={18} aria-hidden="true" />{t(open ? "leaf.hide" : "leaf.open")}
    </button>
    {open && <>
      {leaves.length > 1 && <div role="group" aria-label={t("leaf.choose")} className="source-pages-choose">
        {leaves.map((item, i) => <button key={`${item.binding.citation.citation_id}-${item.page}`} type="button" aria-pressed={item === leaf} onClick={() => setChosen(i)}>
          {several && item.index !== undefined && <b>{item.index}</b>}{t("leaf.page", { n: item.page })}</button>)}
      </div>}
      <Leaf key={`${leaf.binding.citation.citation_id}-${leaf.page}`} leaf={leaf} />
    </>}
  </div>;
}
