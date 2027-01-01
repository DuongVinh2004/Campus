import React, { useState, useRef, useEffect, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { useT, type MessageKey } from "@/lib/i18n";
import {
  ArrowDown, ArrowUp, Square, ArrowRight, GraduationCap, FileText, Calendar, Building2, AlertTriangle, PanelLeft, SquarePen, Headset,
  ChevronDown, PanelsTopLeft, MessageSquare, X,
} from "lucide-react";
import { Mascot } from "../../components/brand/Mascot";
import { TopicIcon } from "../../components/brand/topics";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { ThemeToggle } from "../../components/ThemeToggle";
import { FeatureGate } from "../../lib/features";
import { roleGate, useShellActor } from "../../lib/shell-actor";
import { ImageInput } from "../input/ImageInput";
import { VoiceInput } from "../input/VoiceInput";
import type { CitationSourceBinding } from "./CitationSource";
import type { FeedbackRating } from "./AnswerFeedback";
import type { CaseKind } from "./case-intent";
import type { AssistantBlock } from "./answer-marks";
import { loadAnswer } from "./AssistantContent";
import { STARTER_GROUPS } from "./starters";
import { ChatSuggestionCards } from "./ChatSuggestionCards";
import { AssistantTurn, UserTurn, WaitingTurn } from "./ChatTurn";
import type { AgentProgress } from "./sse";

export { AssistantContent } from "./AssistantContent";
export type { AssistantBlock } from "./answer-marks";
export { splitGuidance } from "./chat-text";

export interface ChatCitation {
  id: string;
  index: number;
  title: string;
  page?: string;
  /** Where in the document the quoted passage is, in words ("Điều 12 · Trang 11"). */
  place?: string;
  /** Which stored citation it is, for the picture of its page. */
  sourceBinding?: CitationSourceBinding;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp?: string;
  status?: "streaming" | "success" | "failed" | "abstained" | "unknown" | "stopped";
  responseClass?: string;
  citations?: ChatCitation[];
  agentProgress?: AgentProgress;
  /** The reader's own stored rating of this answer. */
  rated?: FeedbackRating;
  blocks?: AssistantBlock[];
}

export interface ChatPanelProps {
  messages?: ChatMessage[];
  isStreaming?: boolean;
  onSendMessage?: (content: string) => void;
  onStopStreaming?: () => void;
  onRetry?: (messageId: string) => void;
  onHandover?: () => void;
  /** Open the case form of `kind`, filled from `question` (answered: the assistant gave a grounded answer). */
  onPrepareCase?: (question: string, kind: CaseKind, answered: boolean) => void;
  onCitationClick?: (citationId: string) => void;
  onFeedbackSubmit?: (answerId: string, rating: FeedbackRating, comment?: string) => Promise<void> | void;
  onClearMessages?: () => void;
  historyContent?: ReactNode;
  headerActions?: ReactNode;
  hideHeader?: boolean;
  chatContext?: ReactNode;
  conversationId?: string;
  onComposerTools?: () => void;
  onComposerSettings?: () => void;
  onOpenHistory?: () => void;
  composerValue?: string;
  initialDraft?: string;
  onComposerChange?: (value: string) => void;
  disabled?: boolean;
  audience?: "student" | "staff";
  initialSidebarOpen?: boolean;
  /** Shown where the conversation goes while it is loading or could not be opened. */
  notice?: ReactNode;
  /** A line above the composer, such as a question that may not have been sent. */
  composerNotice?: ReactNode;
}

interface PromptCardItem {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  desc: string;
  prompt: string;
  iconBg: string;
  iconColor: string;
  iconRing: string;
}

const PROMPT_CARDS: PromptCardItem[] = [
  {
    icon: GraduationCap,
    title: "Điều kiện xét học bổng",
    desc: "Kết quả học tập, điểm rèn luyện và điều kiện xét",
    prompt: "Điều kiện xét học bổng",
    iconBg: "bg-[#FF8C00]/15 dark:bg-[#FF8C00]/25",
    iconColor: "text-[#FF8C00]",
    iconRing: "ring-[#FF8C00]/30",
  },
  {
    icon: FileText,
    title: "Thủ tục xin cấp bảng điểm",
    desc: "Đăng ký qua Một cửa và nhận bảng điểm",
    prompt: "Thủ tục xin cấp bảng điểm",
    iconBg: "bg-[#2250D3]/12 dark:bg-[#8FB0FF]/20",
    iconColor: "text-[#2250D3] dark:text-[#8FB0FF]",
    iconRing: "ring-[#2250D3]/25",
  },
  {
    icon: Calendar,
    title: "Quy chế hoãn thi học kỳ",
    desc: "Vắng thi có lý do chính đáng và cách gửi đơn",
    prompt: "Quy chế hoãn thi học kỳ",
    iconBg: "bg-[#E8590C]/12 dark:bg-[#FF9A5C]/20",
    iconColor: "text-[#C94A06] dark:text-[#FF9A5C]",
    iconRing: "ring-[#E8590C]/25",
  },
  {
    icon: Building2,
    title: "Quy chế chuyển ngành",
    desc: "Đối tượng được chuyển ngành và thẩm quyền xét duyệt",
    prompt: "Quy chế chuyển ngành",
    iconBg: "bg-[#2250D3]/12 dark:bg-[#8FB0FF]/20",
    iconColor: "text-[#2250D3] dark:text-[#8FB0FF]",
    iconRing: "ring-[#2250D3]/25",
  },
];

const QUICK_TOPICS = [
  "Tư vấn quy chế & học vụ HUCE",
  "Điều kiện xét học bổng kỳ này",
  "Thủ tục xin cấp bảng điểm Một cửa",
  "Quy chế hoãn thi học kỳ",
  "Tra cứu phòng tự học thư viện",
];
// Titles are translated; the question sent stays Vietnamese because the published sources are Vietnamese.
const OPERATIONAL_PROMPTS: { titleKey: MessageKey; prompt: string }[] = [
  { titleKey: "chat.starter.q1", prompt: "Tôi cần tra học phí CNTT theo khóa và chương trình" },
  { titleKey: "chat.starter.q8", prompt: "Theo Quyết định 2114, người dùng cần bảo vệ tài khoản thế nào?" },
];

const AWAY_PX = 320;

/** Where the log rests: at the bottom, but never past the latest question, so a long answer is read from its start. */
function readingTop(log: HTMLElement): number {
  const bottom = log.scrollHeight - log.clientHeight;
  const turns = log.querySelectorAll<HTMLElement>("[data-from=user]");
  const question = turns[turns.length - 1];
  return question ? Math.min(bottom, question.getBoundingClientRect().top - log.getBoundingClientRect().top + log.scrollTop - 16) : bottom;
}

export function ChatPanel({
  messages = [],
  isStreaming = false,
  onSendMessage,
  onStopStreaming,
  onRetry,
  onHandover: handover,
  onPrepareCase: prepareCase,
  onCitationClick,
  onFeedbackSubmit,
  onClearMessages,
  historyContent, headerActions, hideHeader = false, chatContext, conversationId, onComposerTools, onComposerSettings, onOpenHistory, composerValue, initialDraft = "", onComposerChange, disabled = false, audience, initialSidebarOpen = true, notice, composerNotice,
}: ChatPanelProps) {
  const t = useT();
  // Only students send cases to the office; for anybody else the button would end on a page that turns them away.
  const sendsCases = roleGate(useShellActor(), ["STUDENT"]) !== "deny";
  const onHandover = sendsCases ? handover : undefined, onPrepareCase = sendsCases ? prepareCase : undefined;
  const operational = process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true";
  const [input, setInput] = useState(initialDraft);
  const [composerReady, setComposerReady] = useState(false);
  const composerTouched = useRef(false);
  const appliedDraft = useRef(initialDraft);
  useEffect(() => { setComposerReady(true); }, []);
  useEffect(() => { const timer = setTimeout(() => void loadAnswer().catch(() => {}), 1200); return () => clearTimeout(timer); }, []); // in hand before the first answer comes
  useEffect(() => {
    if (appliedDraft.current === initialDraft) return;
    appliedDraft.current = initialDraft;
    // A delayed query seed must never replace an edit, explicit clear or send.
    if (!composerTouched.current && initialDraft) setInput(initialDraft);
  }, [initialDraft]);
  const [isMobile, setIsMobile] = useState(false);
  const [toolPanel, setToolPanel] = useState<HTMLDivElement | null>(null);
  const [isSidebarOpen, setIsSidebarOpen] = useState(initialSidebarOpen);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const scrollAreaRef = useRef<HTMLDivElement>(null);
  const isNearBottomRef = useRef(true);
  const [away, setAway] = useState(false); // the reader scrolled up, far enough to want a way back

  const handleScroll = () => {
    if (!scrollAreaRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollAreaRef.current;
    const distanceToBottom = scrollHeight - (scrollTop + clientHeight);
    isNearBottomRef.current = distanceToBottom < 80 || Math.abs(scrollTop - readingTop(scrollAreaRef.current)) < 4;
    setAway(messages.length > 0 && !isNearBottomRef.current && distanceToBottom > AWAY_PX);
  };
  const toLatest = () => {
    const log = scrollAreaRef.current;
    if (!log) return;
    isNearBottomRef.current = true; setAway(false);
    log.scrollTo?.({ top: log.scrollHeight, behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };

  useEffect(() => {
    if (typeof window.matchMedia !== "function") {
      setIsMobile(window.innerWidth < 768);
      if (window.innerWidth < 768) setIsSidebarOpen(false);
      return;
    }
    const media = window.matchMedia("(max-width: 767px)");
    const update = () => { setIsMobile(media.matches); if (media.matches) setIsSidebarOpen(false); };
    update(); media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (messages.length === 0) {
      if (scrollAreaRef.current) scrollAreaRef.current.scrollTop = 0;
      return;
    }
    const log = scrollAreaRef.current;
    if (log && isNearBottomRef.current) log.scrollTop = readingTop(log);
  }, [messages, isStreaming]);
  // Cards under an answer arrive a moment later and push it around; until the reader scrolls, the log stays where it should rest.
  useEffect(() => {
    const log = scrollAreaRef.current;
    if (!log?.firstElementChild || typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(() => { if (isNearBottomRef.current && log.querySelector("[data-from=user]")) log.scrollTop = readingTop(log); });
    observer.observe(log.firstElementChild);
    return () => observer.disconnect();
  }, []);

  const handleSubmit = (e?: FormEvent) => {
    if (e) e.preventDefault();
    const trimmed = (composerValue ?? input).trim();
    if (!trimmed || isStreaming || disabled) return;
    composerTouched.current = true;
    isNearBottomRef.current = true;
    onSendMessage?.(trimmed);
    if (!onComposerChange) setInput("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    composerTouched.current = true;
    setInput(e.target.value);
    onComposerChange?.(e.target.value);
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  };

  const handlePromptClick = (promptText: string) => {
    if (isStreaming || disabled) return;
    onSendMessage?.(promptText);
  };

  const startNew = () => { onClearMessages?.(); if (isMobile) setIsSidebarOpen(false); };

  const lastQuestion = [...messages].reverse().find(message => message.role === "user")?.content;

  const historySidebar = (
    <aside aria-label={t("chat.38")} className="campus-chat-history">
      <header>
        <h2 id="chat-history-title">{t("chat.side")}</h2>
        <button type="button" className="campus-icon-btn" onClick={() => setIsSidebarOpen(false)} title={t("chat.39")} aria-label={t("chat.39")}>
          {isMobile ? <X size={20} aria-hidden="true" /> : <PanelLeft size={19} aria-hidden="true" />}
        </button>
      </header>
      <button type="button" onClick={startNew} className="fluent-btn-secondary"><SquarePen size={18} aria-hidden="true" />{t("chat.5")}</button>
      <div className="campus-chat-history-list">
        {historyContent}
        {!operational && <section>
          <h3>{t("chat.31")}</h3>
          {QUICK_TOPICS.map(title => <button key={title} type="button" className="campus-chat-topic" onClick={() => handlePromptClick(title)}>
            <MessageSquare size={17} aria-hidden="true" /><span>{title}</span>
          </button>)}
        </section>}
      </div>
    </aside>
  );

  return (
    <div data-empty={messages.length === 0} className="campus-chat-panel flex h-full w-full overflow-hidden">
      {isSidebarOpen && (isMobile ? <AccessibleDialog open onClose={() => setIsSidebarOpen(false)} labelledBy="chat-history-title" className="campus-history-dialog">{historySidebar}</AccessibleDialog> : historySidebar)}

      {/* Main Conversation Container (100% full height) */}
      <div className="campus-chat-main flex-1 flex flex-col h-full min-w-0 relative overflow-hidden">
        {chatContext && <div className="campus-context-anchor">{chatContext}</div>}
        {!hideHeader && <div className="campus-chat-header">
          <div>
            {/* On a phone the list lies over the page, and the button under it is where the focus goes back to. */}
            {(isMobile || !isSidebarOpen) && <>
              <button type="button" className="campus-icon-btn" onClick={onOpenHistory || (() => setIsSidebarOpen(true))}
                title={onOpenHistory ? t("chat.25") : t("chat.40")} aria-label={onOpenHistory ? t("chat.25") : t("chat.40")}><PanelLeft size={20} aria-hidden="true" /></button>
              {onClearMessages && <button type="button" className="campus-icon-btn" onClick={onClearMessages} title={t("chat.5")} aria-label={t("chat.5")}><SquarePen size={19} aria-hidden="true" /></button>}
            </>}
            {/* The welcome text brings its own h1; a conversation is titled by this one. */}
            {messages.length || notice ? <h1 className="campus-chat-title">{t("chat.30")}</h1> : <p className="campus-chat-title">{t("chat.30")}</p>}
          </div>

          <div>
            {headerActions}
            {!operational && <ThemeToggle className="campus-theme-toggle" />}

            {onHandover && (
              <button
                type="button"
                onClick={onHandover}
                aria-label={t("chat.10")}
                className="campus-chat-pill"
              >
                <Headset className="w-4 h-4" aria-hidden="true" />
                <span>{t("chat.10")}</span>
              </button>
            )}
          </div>
        </div>

        }
        {/* Messages Scroll Area */}
        <div
          ref={scrollAreaRef}
          onScroll={handleScroll}
          role="log"
          aria-busy={isStreaming || undefined} /* read once it is written, not word by word */
          aria-label={t("chat.26")}
          className="campus-chat-log flex-1 overflow-y-auto w-full px-4 flex flex-col"
        >
          <div className="max-w-3xl mx-auto w-full flex-1 flex flex-col justify-center py-6">
            {messages.length === 0 && notice}
            {messages.length === 0 && !notice && !isStreaming && (
              <div className="campus-chat-welcome">
                <header>
                  <Mascot pose="hello" size={112} />
                  <div><h1>{t("chat.32")}</h1><p>{t("chat.33")}</p></div>
                </header>
                {operational ? (
                  <div className="campus-starters">
                    {STARTER_GROUPS.map((group) => (
                      <section key={group.labelKey} className="campus-starter-group">
                        <h2><TopicIcon topic={group.topic} />{t(group.labelKey)}</h2>
                        <div className="campus-prompt-suggestions">
                          {group.items.map((promptCard) => (
                            <button
                              key={promptCard.prompt}
                              type="button"
                              aria-label={t(promptCard.titleKey)}
                              disabled={disabled}
                              onClick={() => handlePromptClick(promptCard.prompt)}
                              className="campus-prompt-chip"
                            >
                              <span>{t(promptCard.titleKey)}</span>
                              <ArrowRight size={17} aria-hidden="true" />
                            </button>
                          ))}
                        </div>
                      </section>
                    ))}
                  </div>
                ) : (
                  <div className="campus-prompt-suggestions">
                    {PROMPT_CARDS.map((promptCard) => (
                      <button
                        key={promptCard.prompt}
                        type="button"
                        aria-label={promptCard.title}
                        disabled={disabled}
                        onClick={() => handlePromptClick(promptCard.prompt)}
                        className="campus-prompt-chip"
                      >
                        {promptCard.title}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {(messages.length > 0 || isStreaming) && (
              <div className="chat-turns">
                {messages.map((message, index) => {
                  const asked = message.role === "user" ? undefined
                    : messages.slice(0, index).reverse().find(item => item.role === "user")?.content;
                  if (message.role === "system") return <p key={message.id} role="status" className="chat-note" data-tone="danger"><AlertTriangle size={18} aria-hidden="true" />{message.content}</p>;
                  if (message.role === "user") return <UserTurn key={message.id} message={message} />;
                  return <AssistantTurn key={message.id} message={message} asked={asked} audience={audience} conversationId={conversationId}
                    waiting={isStreaming || disabled} starters={operational ? OPERATIONAL_PROMPTS : []}
                    onAsk={handlePromptClick} onRetry={onRetry} onHandover={onHandover} onPrepareCase={onPrepareCase}
                    onCitationClick={onCitationClick} onFeedbackSubmit={onFeedbackSubmit} />;
                })}
                {isStreaming && messages[messages.length - 1]?.status !== "streaming" && <WaitingTurn />}
                {!isStreaming && lastQuestion && <ChatSuggestionCards text={lastQuestion} />}
              </div>
            )}
          </div>
        </div>

        {/* Floating Bottom Composer */}
        <div className="campus-composer shrink-0 w-full px-4 pb-3 pt-1 bg-transparent z-10">
          {away && <button type="button" className="chat-to-latest" onClick={toLatest}><ArrowDown size={18} aria-hidden="true" />{t("chatx.toLatest")}</button>}
          <div className="max-w-3xl mx-auto w-full">
            {/* The photo and voice check cards open here, above the bar, while their icons stay inside it. */}
            {composerNotice}
            <div ref={setToolPanel} className="campus-input-panels empty:hidden mb-2 space-y-2" />
            <form
              onSubmit={handleSubmit}
              className="campus-composer-bar"
            >
              {onComposerTools && <button type="button" className="campus-composer-add" aria-label={t("chat.44")} title={t("chat.44")} onClick={onComposerTools}><PanelsTopLeft size={19} aria-hidden="true" /></button>}
              <label htmlFor="chat-input" className="sr-only">
                {t("chat.27")}
              </label>
              <textarea
                ref={textareaRef}
                id="chat-input"
                data-keeps-text
                maxLength={10000}
                value={composerValue ?? input}
                disabled={!composerReady}
                onChange={handleInputChange}
                onKeyDown={handleKeyDown}
                aria-label={t("chat.27")}
                placeholder={t("chat.28")}
                rows={1}
                className="campus-composer-text"
              />

              {!disabled && <FeatureGate feature="input.image"><ImageInput compact panelHost={toolPanel} onSend={(text) => onSendMessage?.(text)} /></FeatureGate>}
              {!disabled && <FeatureGate feature="input.voice"><VoiceInput compact panelHost={toolPanel} onSend={(text) => onSendMessage?.(text)} /></FeatureGate>}
              {onComposerSettings && <button type="button" className="campus-composer-settings" aria-label={t("chat.45")} title={t("chat.45")} onClick={onComposerSettings}><span>{t("chat.22")}</span><ChevronDown size={14} aria-hidden="true" /></button>}
                  {isStreaming ? (
                    // Two buttons, not one that changes: a click on "stop" must not end as a submit of what is being typed.
                    <button
                      key="stop"
                      type="button"
                      onClick={onStopStreaming}
                      aria-label={t("chat.46")}
                      title={t("chat.46")}
                      className="campus-composer-send"
                    >
                      <Square className="w-3.5 h-3.5 fill-current" />
                    </button>
                  ) : (
                    <button
                      key="send"
                      type="submit"
                      disabled={disabled || !(composerValue ?? input).trim()}
                      aria-label={t("chat.29")}
                      title={t("chat.29")}
                      className="campus-composer-send"
                    >
                      <ArrowUp className="w-5 h-5" aria-hidden="true" />
                    </button>
                  )}
            </form>
            <p className="campus-composer-note">
              {t("chat.37")}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
