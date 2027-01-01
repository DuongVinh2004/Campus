"use client";
import { AlertTriangle } from "lucide-react";
import { internalRef, readableLocator } from "./locator";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

import React, { useEffect, useRef, useState } from "react";
import { sessionLoginHref } from "./local-session";
import type { StreamCitation } from "./sse";

export interface CitationSourceBinding {
  conversationId: string;
  messageId: string;
  citation: StreamCitation["citation"];
}

interface SourceResult {
  issuer: string;
  effective_from: string;
  effective_until: string | null;
  content_text: string;
  applicability_note?: string;
}

const API_BASE_URL = CAMPUS_API_BASE_URL;
const UUID7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

export function CitationSource({ binding }: { binding: CitationSourceBinding }) {
  const t = useT();
  const [source, setSource] = useState<SourceResult | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "error" | "expired" | "denied" | "success">("idle");
  const controllerRef = useRef<AbortController | null>(null);
  useEffect(() => () => { controllerRef.current?.abort(); }, [binding]);

  async function open() {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const current = () => controllerRef.current === controller && !controller.signal.aborted;
    setSource(null); setState("loading");
    const timer = window.setTimeout(() => controller.abort(), 10000);
    try {
      const { conversationId, messageId, citation } = binding;
      if (![conversationId, messageId, citation.citation_id].every((id) => UUID7.test(id))) throw Error();
      const response = await fetch(`${API_BASE_URL}/v1/conversations/${conversationId}/messages/${messageId}/citations/${citation.citation_id}/source`, {
        credentials: "include", cache: "no-store", signal: controller.signal,
      });
      if (!current()) return;
      if (response.status === 401) { setState("expired"); return; }
      if ([403, 404].includes(response.status)) { setState("denied"); return; }
      if (!response.ok) throw Error();
      const result = await response.json();
      if (!current()) return;
      if (result.conversation_id !== conversationId || result.message_id !== messageId
          || result.representation !== "CITED_CHUNK" || !result.citation
          || Object.keys(citation).some((key) => key !== "locator" && result.citation[key] !== citation[key as keyof typeof citation])
          || Object.entries(citation.locator).some(([key, value]) => value != null && result.citation.locator?.[key] !== value)
          || typeof result.issuer !== "string" || !result.issuer.trim() || result.issuer.length > 300
          || typeof result.content_text !== "string" || !result.content_text.length || result.content_text.length > 20000
          || (result.applicability_note !== undefined && (typeof result.applicability_note !== "string" || result.applicability_note.length > 1000))
          || !citation.quote || !result.content_text.includes(citation.quote)
          || !/^[0-9a-f]{64}$/.test(result.content_sha256)
          || (citation.evidence_sha256 !== undefined && result.content_sha256 !== citation.evidence_sha256)
          || typeof result.effective_from !== "string" || !Number.isFinite(Date.parse(result.effective_from))
          || (result.effective_until !== null && (typeof result.effective_until !== "string" || !Number.isFinite(Date.parse(result.effective_until))))) throw Error();
      const bytes = new TextEncoder().encode(result.content_text);
      const digest = await window.crypto.subtle.digest("SHA-256", bytes);
      if (Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("") !== result.content_sha256) throw Error();
      if (current()) { setSource(result); setState("success"); }
    } catch {
      if (controllerRef.current === controller) { setSource(null); setState("error"); }
    } finally { window.clearTimeout(timer); }
  }

  const { citation } = binding;
  const day = (iso: string) => new Date(iso).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric" });
  // The server's answer was accepted only because it contains the quote, so the quote can be marked in its passage.
  const at = source ? source.content_text.indexOf(citation.quote ?? "") : -1;

  return <div className="campus-citation-source">
    {state !== "success" && <button type="button" className="campus-text-button" onClick={() => void open()} disabled={state === "loading"}>
      {state === "loading" ? t("c3CitationSource.17") : t("c3CitationSource.18")}
    </button>}
    {state === "expired" && <p role="alert">{t("sess.1")} <a href={sessionLoginHref(`/chat?conversation_id=${binding.conversationId}`)}>{t("sess.2")}</a>.</p>}
    {state === "denied" && <p role="alert">{t("c3CitationSource.19")}</p>}
    {state === "error" && <p role="alert">{t("c3CitationSource.20")}</p>}
    {source && <section aria-label={t("c3CitationSource.21")}>
      {citation.source_status === "SYNTHETIC" && <p className="campus-citation-warn" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" />{t("c3CitationSource.22")}</p>}
      <h4>{t("c3CitationSource.23")}</h4>
      <div className="campus-citation-passage" tabIndex={0} data-testid="original-source-text">{at < 0 || !citation.quote ? source.content_text
        : <>{source.content_text.slice(0, at)}<mark>{citation.quote}</mark>{source.content_text.slice(at + citation.quote.length)}</>}</div>
      {source.applicability_note && <p>{source.applicability_note}</p>}
      <dl className="campus-facts">
        <div><dt>{t("cite.1")}</dt><dd>{source.issuer}</dd></div>
        {!citation.version_label.startsWith("public-") && <>
          {!internalRef(citation.version_label) && <div><dt>{t("cite.4")}</dt><dd>{citation.version_label}</dd></div>}
          {!source.applicability_note && <div><dt>{t("cite.5")}</dt><dd>{day(source.effective_from)}{source.effective_until ? ` ${t("cite.6")} ${day(source.effective_until)}` : ""}</dd></div>}
        </>}
        <div><dt>{t("cite.7")}</dt><dd>{readableLocator(citation.locator, citation.source_title) || t("cite.8", { n: citation.locator.page_start ?? "" })}</dd></div>
      </dl>
    </section>}
  </div>;
}
