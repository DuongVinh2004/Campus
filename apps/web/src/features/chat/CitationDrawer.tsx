import React, { useEffect, useRef } from "react";
import { AlertTriangle, ExternalLink, LockKeyhole, X } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { CitationSource, type CitationSourceBinding } from "./CitationSource";
import { useSourceReviewStates } from "../../lib/use-source-review-states";
import { FeatureGate, useFeature } from "../../lib/features";
import { internalRef } from "./locator";
import { SourcePages } from "./SourcePage";
import { markNumbers } from "./markNumbers";

export { internalRef };

export interface CitationItem {
  id: string;
  /** Its number in the answer. */
  index?: number;
  title: string;
  documentRef: string;
  quote: string;
  authority?: string;
  locator?: string;
  effectiveDate?: string;
  validityStatus?: "active" | "stale" | "conflicting";
  isSimulation?: boolean;
  canonicalUrl?: string;
  sourceBinding?: CitationSourceBinding;
  confidence?: number;
  isAuthorized?: boolean;
  /** Knowledge source id, used only to look up whether the source is overdue for review. */
  sourceId?: string;
  /** The answer this source supports: its numbers are marked in the quote while chat.evidence_ui is on (F4.3). */
  answerText?: string;
}

/** What the reader should know before relying on this source; nothing when it is simply current. */
function warningOf(cite: CitationItem, overdue: boolean): [MessageKey, "warning" | "danger"] | null {
  if (cite.isSimulation) return ["c3CitationDrawer.35", "warning"];
  if (cite.validityStatus === "conflicting") return ["c3CitationDrawer.25", "danger"];
  if (cite.validityStatus === "stale") return ["c3CitationDrawer.24", "warning"];
  return overdue ? ["c3CitationDrawer.36", "warning"] : null;
}

export interface CitationDrawerProps {
  isOpen: boolean;
  citations: CitationItem[];
  /** The source the reader chose; it is scrolled into view. */
  activeId?: string;
  onClose: () => void;
  onReportIssue?: (citationId: string) => void;
}

/** A card of checked figures writes its dates the way a computer does; a person reads 06/11/2023. */
const plainDates = (text: string) => text.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, "$3/$2/$1");

export function CitationDrawer({ isOpen, citations, activeId, onClose, onReportIssue }: CitationDrawerProps) {
  const t = useT();
  const evidenceUi = useFeature("chat.evidence_ui");
  const reviewStates = useSourceReviewStates(citations.flatMap((cite) => (cite.sourceId ? [cite.sourceId] : [])), isOpen);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!isOpen || !activeId) return;
    const chosen = [...(list.current?.children ?? [])].find(item => (item as HTMLElement).dataset.source === activeId);
    chosen?.scrollIntoView?.({ block: "nearest" });
  }, [isOpen, activeId]);
  const quoteOf = (cite: CitationItem) => evidenceUi && cite.answerText ? markNumbers(plainDates(cite.quote), cite.answerText) : { nodes: [plainDates(cite.quote)], marked: 0 };
  const anyMarked = citations.some(cite => quoteOf(cite).marked > 0);

  return (
    <AccessibleDialog open={isOpen} onClose={onClose} labelledBy="citation-drawer-title" className="campus-citation-sheet">
      <header className="campus-sheet-head">
        <h2 id="citation-drawer-title">{t("c3CitationDrawer.28")}</h2>
        <button type="button" className="campus-icon-btn" onClick={onClose} aria-label={t("c3CitationDrawer.30")}><X size={20} aria-hidden="true" /></button>
      </header>
      {citations.length === 0 ? <p className="campus-citation-none">{t("c3CitationDrawer.31")}</p>
        : anyMarked && <p className="campus-citation-lead">{t("chatx.marked")}</p>}
      <div ref={list} className="campus-citation-list">
        {citations.map(cite => {
          if (cite.isAuthorized === false) return <article key={cite.id} data-source={cite.id} data-locked>
            <h3><LockKeyhole size={18} aria-hidden="true" />{t("c3CitationDrawer.32")}</h3>
            <p>{t("c3CitationDrawer.33")}</p>
          </article>;
          const warning = warningOf(cite, Boolean(cite.sourceId && reviewStates[cite.sourceId] === "OVERDUE"));
          const version = !cite.documentRef.startsWith("public-") && !internalRef(cite.documentRef) ? cite.documentRef : "";
          return <article key={cite.id} data-source={cite.id} data-active={citations.length > 1 && cite.id === activeId || undefined}>
            <h3>{cite.index !== undefined && <b className="campus-citation-n">{cite.index}</b>}{cite.title}</h3>
            {(cite.locator || version) && <p className="campus-citation-place">{[cite.locator, version].filter(Boolean).join(" · ")}</p>}
            {warning && <p className="campus-citation-warn" data-tone={warning[1]}><AlertTriangle size={18} aria-hidden="true" />{t(warning[0])}</p>}
            {cite.quote && <blockquote>{quoteOf(cite).nodes}</blockquote>}
            {(cite.authority || cite.effectiveDate) && <dl className="campus-facts">
              {cite.authority && <div><dt>{t("cite.1")}</dt><dd>{cite.authority}</dd></div>}
              {cite.effectiveDate && <div><dt>{t("cite.3")}</dt><dd>{plainDates(cite.effectiveDate)}</dd></div>}
            </dl>}
            <FeatureGate feature="chat.source_pages"><SourcePages citations={[cite]} /></FeatureGate>
            <footer>
              {cite.sourceBinding && <CitationSource binding={cite.sourceBinding} />}
              {cite.canonicalUrl ? <a className="campus-text-button" href={cite.canonicalUrl} target="_blank" rel="noopener noreferrer">{t("c3CitationDrawer.39")}<ExternalLink size={16} aria-hidden="true" /></a>
                : !cite.sourceBinding && <p>{t("c3CitationDrawer.40")}</p>}
              {onReportIssue && <button type="button" className="campus-text-button" onClick={() => onReportIssue(cite.id)}>{t("c3CitationDrawer.41")}</button>}
            </footer>
          </article>;
        })}
      </div>
    </AccessibleDialog>
  );
}
