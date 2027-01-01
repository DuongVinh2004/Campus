"use client";
import React, { useEffect, useState } from "react";
import { Check, ChevronRight, Copy, Headset, RefreshCw } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { Mascot, MascotHead, type MascotPose } from "../../components/brand/Mascot";
import { DocumentIcon } from "../../components/brand/topics";
import { FeatureGate } from "../../lib/features";
import { ReadAloud } from "../input/ReadAloud";
import { AnswerEvidence } from "./AnswerEvidence";
import { AnswerFeedback, type FeedbackRating } from "./AnswerFeedback";
import { CaseSuggestion } from "./CaseSuggestion";
import { OwnDetails } from "./OwnDetails";
import type { CaseKind } from "./case-intent";
import { linkCitations } from "./answer-marks";
import { AssistantContent } from "./AssistantContent";
import type { ChatMessage } from "./ChatPanel";
import { copyText, displayText, splitGuidance } from "./chat-text";
import { groupCitations } from "./citation-groups";
import { GapReport } from "./GapReport";
import { SourcePages } from "./SourcePage";
import { FAILED_GUIDANCE, TOMORROW, type AgentProgress } from "./sse";

/** An answer can only be rated once the server has stored it; until then its id is a local placeholder. */
const SERVER_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const PHASES: Record<AgentProgress["phase"], MessageKey> = {
  planning: "chat2.6", researching: "chat2.7", verifying: "chat2.8", reviewing: "chat2.9", synthesizing: "chat2.10", waiting_user: "chat2.11",
  failed: "chat2.12", completed: "chat2.13", cancelled: "chat2.14", partial: "chat2.15", interrupted: "chat2.16", uncertain: "chat2.17",
};

export function UserTurn({ message }: { message: ChatMessage }) {
  const t = useT();
  return <article className="chat-turn" data-from="user" aria-label={t("chatm.3", { text: message.content.slice(0, 30) })}>
    <p className="campus-chat-user-bubble">{message.content}</p>
    {message.timestamp && <time>{message.timestamp}</time>}
  </article>;
}

function Avatar({ pose = "hello" }: { pose?: MascotPose }) {
  return <span className="chat-avatar" data-pose={pose} aria-hidden="true"><MascotHead pose={pose} size={34} /></span>;
}

function Dots() {
  return <span className="chat-dots" aria-hidden="true"><i /><i /><i /></span>;
}

/** After this long the reader is told that the wait is normal, instead of watching the same three words. */
const LONG_WAIT_MS = 8000;

/** Shown from sending until the first word of the answer. */
export function WaitingTurn() {
  const t = useT();
  const [long, setLong] = useState(false);
  useEffect(() => { const timer = window.setTimeout(() => setLong(true), LONG_WAIT_MS); return () => window.clearTimeout(timer); }, []);
  return <div className="chat-turn" data-from="assistant" role="status" aria-live="polite">
    <Avatar pose="search" />
    <div className="chat-turn-body" data-waiting><Dots /><span>{t(long ? "chatx.longer" : "chat.21")}</span></div>
  </div>;
}

function Sources({ citations, onOpen }: { citations: NonNullable<ChatMessage["citations"]>; onOpen?: (id: string) => void }) {
  const t = useT();
  return <section className="campus-answer-sources">
    <h3>{t("chatm.7")}</h3>
    <ul>{groupCitations(citations).map(group => {
      const places = [...new Set(citations.filter(item => group.indexes.includes(item.index)).map(item => item.place).filter(Boolean))];
      return <li key={group.id}><button type="button" className="chat-source" onClick={() => onOpen?.(group.id)}
        aria-label={t("chatm.8", { index: group.indexes.join(", "), title: group.title })}>
        <DocumentIcon title={group.title} />
        <span className="chat-source-what"><strong>{group.title}</strong>{places.length > 0 && <small>{places.join("; ")}</small>}</span>
        <span className="chat-source-nums">{group.indexes.map(n => <b key={n}>{n}</b>)}</span>
        <ChevronRight size={18} aria-hidden="true" />
      </button></li>;
    })}</ul>
  </section>;
}

export function AssistantTurn({ message, asked, audience, conversationId, waiting, starters, onAsk, onRetry, onHandover, onPrepareCase, onCitationClick, onFeedbackSubmit }: {
  message: ChatMessage;
  /** The question this answers. */
  asked?: string;
  audience?: "student" | "staff";
  conversationId?: string;
  /** Another answer is being written, or the conversation is closed: nothing new can be asked. */
  waiting: boolean;
  /** Questions the published sources can answer, offered after a refusal. */
  starters: { titleKey: MessageKey; prompt: string }[];
  onAsk: (question: string) => void;
  onRetry?: (messageId: string) => void;
  onHandover?: () => void;
  onPrepareCase?: (question: string, kind: CaseKind, answered: boolean) => void;
  onCitationClick?: (citationId: string) => void;
  onFeedbackSubmit?: (answerId: string, rating: FeedbackRating, comment?: string) => Promise<void> | void;
}) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const { status, citations = [], agentProgress: progress } = message;
  const writing = status === "streaming", stopped = status === "stopped", unknown = status === "unknown";
  const failed = status === "failed" || unknown;
  const clarifying = message.responseClass === "clarification_request";
  const refused = status === "abstained" && !clarifying;
  const done = !writing && !failed && !stopped;
  const stored = SERVER_ID.test(message.id);
  const { body, suggestions } = splitGuidance(message.content);
  const state: [MessageKey, string] | null = writing ? ["chat.34", "info"] : unknown ? ["chatx.unknown", "danger"] : stopped ? ["chat.35", "neutral"]
    : clarifying ? ["chat.51", "info"] : refused ? ["chat.52", "warning"] : message.responseClass === "partial_answer" ? ["chat.13", "warning"] : null;

  const copy = async () => {
    if (!await copyText(displayText(body))) return;
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  const openByNumber = (index: number) => {
    const cited = citations.find(item => item.index === index);
    if (cited) onCitationClick?.(cited.id);
  };

  return <article className="chat-turn campus-assistant-message" data-from="assistant" aria-label={t("chatm.4", { text: message.content.slice(0, 30) })}>
    <Avatar pose={writing ? "search" : failed ? "error" : refused ? "missing" : "hello"} />
    <div className="chat-turn-body">
      <header>
        <strong>{t("chat.12")}</strong>
        {message.timestamp && <time>{message.timestamp}</time>}
        {state && (!writing || body) && <span role="status" className="campus-pill" data-tone={state[1]}>{t(state[0])}</span>}
      </header>

      {writing && progress && <div role="status" aria-live="polite" className="chat-progress">
        <Dots /><p>{t(PHASES[progress.phase])}
          {progress.tasks.length > 0 && <small>{t("chatm.5", { done: progress.tasks.filter(task => ["succeeded", "partial"].includes(task.status)).length, total: progress.tasks.length, sources: progress.sourceCount })}</small>}</p>
      </div>}

      {failed ? <div className="chat-failed">
        <p>{unknown ? FAILED_GUIDANCE : message.content}</p>
        {onRetry && !TOMORROW.test(message.content) && <button type="button" className="fluent-btn-secondary" onClick={() => onRetry(message.id)}><RefreshCw size={18} aria-hidden="true" />{t("chat.15")}</button>}
      </div>
        : body ? <div aria-busy={writing || undefined} /* read once it is written, not word by word; what is being done is still told */>
          <AssistantContent content={linkCitations(body, new Set(citations.map(item => item.index)))} blocks={message.blocks} audience={audience} onCite={openByNumber} answered={done && citations.length > 0} /></div>
          : writing && !progress && <p className="chat-writing" role="status"><Dots />{t("chat.21")}</p>}

      {stopped && onRetry && asked && <button type="button" className="campus-text-button" disabled={waiting} onClick={() => onRetry(message.id)}><RefreshCw size={18} aria-hidden="true" />{t("chatx.askAgain")}</button>}

      {done && citations.length > 0 && <Sources citations={citations} onOpen={onCitationClick} />}
      {done && <FeatureGate feature="chat.source_pages"><SourcePages citations={citations} /></FeatureGate>}

      {refused && <div role="note" className="chat-help">
        <div className="chat-help-lead">
          <div><h2>{t("chat.17")}</h2>
            <ul><li>{t("chat.18")}</li><li>{t("chat.19")}</li><li>{t("chat.20")}</li></ul></div>
          <Mascot pose="missing" size={96} />
        </div>
        <div className="chat-help-actions">
          {onHandover && <button type="button" className="fluent-btn-primary" onClick={onHandover}><Headset size={18} aria-hidden="true" />{t("chat.16")}</button>}
          {/* A refusal is where a missing source shows: let the student report it right here (opt-in, redacted). */}
          {onFeedbackSubmit && asked && <FeatureGate feature="chat.gap_report"><GapReport question={asked} variant="abstain" /></FeatureGate>}
        </div>
        {starters.length > 0 && <div className="chat-asks" role="group" aria-label={t("chatx.examples")}>
          <p>{t("chatx.examples")}</p>
          {starters.map(item => <button key={item.prompt} type="button" disabled={waiting} onClick={() => onAsk(item.prompt)}>{t(item.titleKey)}</button>)}
        </div>}
      </div>}
      {clarifying && onHandover && <button type="button" className="campus-text-button" onClick={onHandover}><Headset size={18} aria-hidden="true" />{t("chat.16")}</button>}

      {done && asked && audience !== "staff" && <OwnDetails asked={asked} answer={body} waiting={waiting} onAsk={onAsk} />}
      {done && suggestions.length > 0 && <div className="chat-asks" role="group" aria-label={t("chat2.18")} data-testid="guidance-chips">
        <p>{t("chatm.6")}</p>
        {suggestions.map(item => <button key={item} type="button" disabled={waiting} onClick={() => onAsk(item)}>{item}</button>)}
      </div>}

      {done && !refused && !clarifying && asked && onPrepareCase && audience !== "staff"
        && <CaseSuggestion question={asked} onPrepare={kind => onPrepareCase(asked, kind, true)} />}

      {done && !refused && !clarifying && <div className="campus-answer-actions">
        <button type="button" className="chat-act" onClick={() => void copy()} aria-label={copied ? t("chat.48") : t("chat.49")} title={copied ? t("chat.23") : t("chat.50")}>
          {copied ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}
        </button>
        <FeatureGate feature="output.read_aloud"><ReadAloud text={message.content} /></FeatureGate>
        {onFeedbackSubmit && stored && <AnswerFeedback answerId={message.id} rated={message.rated} onFeedbackSubmit={onFeedbackSubmit} />}
        {conversationId && stored && <FeatureGate feature="chat.evidence_ui"><AnswerEvidence conversationId={conversationId} messageId={message.id} /></FeatureGate>}
        {onFeedbackSubmit && stored && asked && <GapReport question={asked} />}
      </div>}
    </div>
  </article>;
}
