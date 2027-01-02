"use client";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { usePageOpen } from "@/lib/features";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { limitMessage } from "@/lib/api/client";
import { ApiCertificateGateway, CERTIFICATE_DEMO } from "../../lib/data/api/certificate-gateway";
import { ApiServiceGateway, SERVICE_DEMO, type ServiceKind } from "../../lib/data/api/service-gateway";
import { caseIntent, leaveHandover, type CaseKind } from "../../features/chat/case-intent";
import { readableLocator } from "../../features/chat/locator";
import dynamic from "next/dynamic";
import Link from "@/components/shared/PageLink";

import React, { useState, useCallback, useRef, useEffect } from "react";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { AppShell } from "../../components/AppShell";
import { useShellActor } from "@/lib/shell-actor";
import { type ChatMessage } from "../../features/chat/ChatPanel";
import { type FeedbackRating } from "../../features/chat/AnswerFeedback";
import { RouteDraftChatPanel, type DraftSendLifecycle } from "../../features/chat/route-drafts";
import { CitationDrawer, type CitationItem } from "../../features/chat/CitationDrawer";
import type { AsyncStatus } from "../../components/AsyncState";
import { FileText } from "lucide-react";
import { ChatStream, ChatStreamError, SseParser, FAILED_GUIDANCE,
  type StreamCitation, type StreamSnapshot } from "../../features/chat/sse";
import { decodeHistoryPage } from "../../features/chat/history";
import { keepUnsent, takeAsk, takeUnsent } from "@/lib/ask-handoff";
import { clearLegacyLocalToken, sessionLoginHref } from "../../features/chat/local-session";
import { ConversationHistory } from "../../features/chat/ConversationHistory";
import { assistantClientId } from "../../lib/assistant-state-service";
import { useOptionalUnifiedAssistant } from "@/lib/assistant-runtime-context";

// Only the demo builds draw these; the running platform must not send their code.
const CertificateWorkspace = dynamic(() => import("../../features/documents/CertificateWorkspace").then(module => module.CertificateWorkspace));
const UnifiedAssistantWorkspace = dynamic(() => import("@/features/assistance/UnifiedAssistantWorkspace").then(module => module.UnifiedAssistantWorkspace));

const API_BASE_URL = CAMPUS_API_BASE_URL;
const MULTI_AGENT = process.env.NEXT_PUBLIC_MULTI_AGENT === "true";
const UUID7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function rememberConversation(id: string | null, mode: "push" | "replace" = "replace") {
  const url = new URL(window.location.href);
  if (id && UUID7.test(id)) url.searchParams.set("conversation_id", id);
  else url.searchParams.delete("conversation_id");
  url.searchParams.delete("q");
  if (url.href !== window.location.href) window.history[mode === "push" ? "pushState" : "replaceState"](window.history.state, "", url);
}

function citationItems(citations: StreamCitation[], conversationId?: string | null, messageId?: string | null, answerText?: string): CitationItem[] {
  return citations.map(({ citation, turn_citation_id }) => ({
    ...(answerText ? { answerText } : {}),
    id: citation.citation_id, index: Number(turn_citation_id.slice(4)), sourceId: citation.source_id, title: citation.source_title, documentRef: citation.version_label,
    quote: citation.quote || "", isSimulation: citation.source_status === "SYNTHETIC",
    validityStatus: ["CURRENT", "SYNTHETIC"].includes(citation.source_status) ? "active" : "stale",
    locator: readableLocator(citation.locator, citation.source_title),
    canonicalUrl: citation.canonical_uri.startsWith("https://") ? citation.canonical_uri : undefined,
    ...(conversationId && messageId && UUID7.test(conversationId) && UUID7.test(messageId)
      ? { sourceBinding: { conversationId, messageId, citation } } : {}),
  }));
}

export default function ChatPage() {
  return process.env.NEXT_PUBLIC_UNIFIED_AI === "true" ? <UnifiedChatPage /> : <ExistingChatPage />;
}

function UnifiedChatPage() {
  const runtime = useOptionalUnifiedAssistant();
  return <AppShell activeNav="chat" userRole={runtime?.capabilities?.audience === "staff" ? "staff" : "student"} publicKnowledge={!runtime?.actor}><UnifiedAssistantWorkspace /></AppShell>;
}

function ExistingChatPage() {
  const t = useT();
  const [initialDraft, setInitialDraft] = useState("");
  const [unsent, setUnsent] = useState(""); // what could not be sent when the session ended, back after the sign-in
  const [askNow, setAskNow] = useState("");
  const [certificateIntent, setCertificateIntent] = useState(false);
  const [certificateOpen, setCertificateOpen] = useState(false);
  const [certificateError, setCertificateError] = useState("");
  const [serviceIntent, setServiceIntent] = useState<ServiceKind | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [citations, setCitations] = useState<CitationItem[]>([]);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [isDrawerOpen, setIsDrawerOpen] = useState<boolean>(false);
  const [openSource, setOpenSource] = useState<string | undefined>();
  const [status, setStatus] = useState<AsyncStatus>("success");
  const [errorMessage, setErrorMessage] = useState<string>("");
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [historyRevision, setHistoryRevision] = useState(0);
  const [historyTarget, setHistoryTarget] = useState<string | null | undefined>(undefined);
  const [restoreRevision, setRestoreRevision] = useState(0);

  // Persistent conversation ID for the active session
  const conversationIdRef = useRef<string | null>(null);
  const attemptRef = useRef<symbol | null>(null);
  const sequenceRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);
  const citationSetsRef = useRef<Record<string, CitationItem[]>>({});
  const historyControllerRef = useRef<AbortController | null>(null);
  const historyBlockedRef = useRef(false);
  const unlistedConversationRef = useRef(false);
  const waitingRunRef = useRef<string | null>(null);
  const [waitingClarification, setWaitingClarification] = useState(false);

  /** Rates a saved answer. Only answers the server has stored (their id is the server's message id) can be rated. */
  const submitFeedback = useCallback(async (answerId: string, rating: FeedbackRating, comment?: string) => {
    const conversationId = conversationIdRef.current;
    if (!conversationId || !UUID7.test(conversationId) || !UUID7.test(answerId)) throw new Error("Answer is not stored yet");
    const response = await fetch(`${API_BASE_URL}/v1/conversations/${conversationId}/messages/${answerId}/feedback`, {
      method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rating: rating === "helpful" ? "HELPFUL" : "NOT_HELPFUL", client_id: assistantClientId(),
        ...(comment?.trim() ? { comment: comment.trim().slice(0, 2000) } : {}) }),
    });
    if (!response.ok) throw new Error("Feedback was not saved");
  }, []);

  const switchConversation = useCallback((id: string | null, navigate = true) => {
    attemptRef.current = null;
    const previousStream = controllerRef.current; controllerRef.current = null;
    const previousHistory = historyControllerRef.current; historyControllerRef.current = null;
    previousStream?.abort(); previousHistory?.abort();
    historyBlockedRef.current = id !== null;
    conversationIdRef.current = null; sequenceRef.current = 0; citationSetsRef.current = {};
    waitingRunRef.current = null;
    setWaitingClarification(false); setIsStreaming(false); setMessages([]); setCitations([]); setIsDrawerOpen(false);
    setCertificateIntent(false); setCertificateError(""); setServiceIntent(null);
    setActiveConversationId(id); setHistoryTarget(id); setRestoreRevision(value => value + 1);
    setInitialDraft(""); setStatus(id === null ? "success" : "loading"); setErrorMessage("");
    if (unlistedConversationRef.current) { unlistedConversationRef.current = false; setHistoryRevision(value => value + 1); }
    if (navigate) { setUnsent(""); rememberConversation(id, "push"); }
  }, []);

  useEffect(() => {
    clearLegacyLocalToken();
    const restoreLocation = () => {
      const params = new URL(window.location.href).searchParams;
      const id = params.get("conversation_id");
      switchConversation(id, false);
      const question = params.get("q")?.trim() || "";
      if (id || !question) return;
      if (takeAsk(question)) setAskNow(question); // typed and sent on another page of this tab
      else setInitialDraft(question);
    };
    const moved = () => { setUnsent(""); restoreLocation(); };
    restoreLocation(); window.addEventListener("popstate", moved);
    return () => window.removeEventListener("popstate", moved);
  }, [switchConversation]);

  useEffect(() => {
    if (historyTarget === undefined || historyTarget === null) return;
    const conversationId = historyTarget;
    const controller = new AbortController();
    historyControllerRef.current = controller;
    const current = () => historyControllerRef.current === controller && !controller.signal.aborted;
    const deadline = window.setTimeout(() => controller.abort(), 10000);
    setStatus("loading");
    /** Marks the answers the reader already rated. Only a mark: a failure here leaves the conversation as it is. */
    const showRatings = async (id: string, stillHere: () => boolean) => {
      try {
        const response = await fetch(`${API_BASE_URL}/v1/conversations/${id}/feedback`, { credentials: "include", cache: "no-store", signal: controller.signal });
        const items: unknown = response.ok ? (await response.json())?.items : null;
        if (!stillHere() || !Array.isArray(items) || !items.length) return;
        const rated = new Map(items.map(item => [item?.message_id, item?.rating === "HELPFUL" ? "helpful" as const : "not_helpful" as const]));
        setMessages(list => list.map(message => rated.has(message.id) ? { ...message, rated: rated.get(message.id) } : message));
      } catch { /* the marks are not shown */ }
    };
    const restore = async () => {
      try {
        if (!UUID7.test(conversationId)) throw new Error("Invalid conversation");
        const restored: ChatMessage[] = [];
        const sets: Record<string, CitationItem[]> = {};
        let cursor: string | null = null;
        let lastSequence = 0;
        // An interrupted or oversized restore never publishes a partial page set.
        for (let pages = 0; pages < 20; pages++) {
          const query = new URLSearchParams({ limit: "100" });
          if (cursor) query.set("cursor", cursor);
          const response = await fetch(`${API_BASE_URL}/v1/conversations/${conversationId}/messages?${query}`, {
            credentials: "include", cache: "no-store", signal: controller.signal,
          });
          if (!current()) return;
          if (response.status === 401) {
            setStatus("unauthorized"); setErrorMessage(t("cpage.1"));
            return;
          }
          if (!response.ok) throw new Error("History unavailable");
          const page = decodeHistoryPage(await response.json(), conversationId, lastSequence);
          if (!current()) return;
          for (const message of page.messages) {
            if (restored.some((item) => item.id === message.id)) throw new Error("Duplicate history identity");
            const mapped = citationItems(message.final?.citations || [], conversationId, message.id, message.content);
            if (message.final) sets[message.id] = mapped;
            restored.push({ id: message.id, role: message.role, content: message.content,
              timestamp: new Date(message.createdAt).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
              ...(message.role === "assistant" ? {
                status: !message.final ? "unknown" : message.final.finishStatus === "cancelled" ? "stopped"
                  : message.final.phase === "failed" ? "failed" : message.final.phase === "abstained" ? "abstained" : "success",
                responseClass: message.final?.responseClass,
                citations: mapped.map(item => ({ id: item.id, title: item.title, index: item.index!, place: item.locator, sourceBinding: item.sourceBinding })),
              } : {}),
            });
            lastSequence = message.sequence;
          }
          cursor = page.nextCursor;
          if (!cursor) {
            const last = page.messages[page.messages.length - 1];
            if (MULTI_AGENT && last?.final?.responseClass === "clarification_request" && last.final.runId) {
              waitingRunRef.current = last.final.runId;
              setWaitingClarification(true);
            }
            conversationIdRef.current = conversationId;
            citationSetsRef.current = sets;
            sequenceRef.current = lastSequence;
            // The page was closed or reloaded before the answer came, and the server stops working for nobody: say so, with the way to ask again.
            const unanswered = restored[restored.length - 1];
            if (unanswered?.role === "user") restored.push({ id: `unanswered-${unanswered.id}`, role: "assistant", content: t("cpage.7"), timestamp: unanswered.timestamp, status: "stopped" });
            const latestAssistant = [...restored].reverse().find(message => message.role === "assistant");
            setMessages(restored); setCitations(latestAssistant ? sets[latestAssistant.id] || [] : []);
            setStatus("success"); setErrorMessage("");
            historyBlockedRef.current = false;
            // Only a real answer has rating buttons; a refusal or a question back has none.
            if (restored.some(message => message.role === "assistant" && message.status === "success")) void showRatings(conversationId, current);
            return;
          }
        }
        throw new Error("History page limit");
      } catch {
        if (historyControllerRef.current === controller) {
          setStatus("error"); setErrorMessage(t("cpage.2"));
        }
      } finally {
        window.clearTimeout(deadline);
      }
    };
    void restore();
    return () => {
      historyControllerRef.current = null;
      controller.abort(); window.clearTimeout(deadline);
    };
  }, [historyTarget, restoreRevision]);

  useEffect(() => () => {
    attemptRef.current = null;
    controllerRef.current?.abort();
  }, []);

  const handleSendMessage = useCallback(async (content: string, draft?: DraftSendLifecycle) => {
    if (!content.trim() || attemptRef.current || historyBlockedRef.current) return;
    if (SERVICE_DEMO) {
      void new ApiServiceGateway().propose(content).then(proposal => {
        if (proposal.intent) setServiceIntent(proposal.intent);
      }).catch(() => setCertificateError(t("cpage.3")));
    }
    if (CERTIFICATE_DEMO) {
      setCertificateError("");
      void new ApiCertificateGateway().propose(content).then(proposal => {
        if (proposal.intent === "STUDENT_CERTIFICATE") setCertificateIntent(true);
      }).catch(() => setCertificateError(t("cpage.4")));
    }
    const attempt = Symbol("chat-attempt");
    attemptRef.current = attempt;
    const controller = new AbortController();
    controllerRef.current = controller;
    const current = () => attemptRef.current === attempt;
    const sequence = ++sequenceRef.current;

    const userMessage: ChatMessage = {
      id: `user-${sequence}`,
      role: "user",
      content,
      timestamp: new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
    };

    setMessages((prev) => [...prev, userMessage]);
    setIsStreaming(true);
    setStatus("success");
    setErrorMessage("");
    setCitations([]);
    setIsDrawerOpen(false);

    let assistantMsgId = `assistant-${sequence}`;
    let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
    let stream: ChatStream | undefined;
    let createdConversation = false;
    const showAssistant = (text: string, messageStatus: ChatMessage["status"],
      mapped: CitationItem[] = [], finalId?: string, responseClass?: string,
      agentProgress?: StreamSnapshot["agentProgress"]) => {
      if (!current()) return;
      const targetId = assistantMsgId;
      const nextId = finalId || targetId;
      const message: ChatMessage = {
        id: nextId, role: "assistant", content: text, status: messageStatus, timestamp: userMessage.timestamp,
        responseClass,
        agentProgress,
        citations: mapped.map((item, index) => ({ id: item.id, title: item.title, index: item.index ?? index + 1, place: item.locator, sourceBinding: item.sourceBinding })),
      };
      setMessages((previous) => previous.some((item) => item.id === targetId)
        ? previous.map((item) => item.id === targetId ? message : item) : [...previous, message]);
      assistantMsgId = nextId;
    };
    const showSnapshot = (snapshot: StreamSnapshot) => {
      if (!current()) return;
      if (snapshot.phase === "failed") {
        showAssistant(snapshot.text, "failed", [], snapshot.messageId || undefined, snapshot.responseClass);
        setStatus("error"); setErrorMessage(snapshot.text); setCitations([]);
        return;
      }
      if (snapshot.phase === "streaming") {
        showAssistant(snapshot.text, "streaming", [], undefined, undefined, snapshot.agentProgress);
        return;
      }
      if (snapshot.responseClass === "clarification_request" && (snapshot.agentProgress?.runId || snapshot.runId)) {
        waitingRunRef.current = snapshot.agentProgress?.runId || snapshot.runId || null;
        setWaitingClarification(true);
      }
      const mapped = citationItems(snapshot.citations, conversationIdRef.current, snapshot.messageId, snapshot.text);
      showAssistant(snapshot.text, snapshot.phase === "abstained" ? "abstained"
        : snapshot.finishStatus === "cancelled" ? "stopped" : "success", mapped,
        snapshot.messageId || undefined, snapshot.responseClass);
      if (snapshot.messageId) citationSetsRef.current[snapshot.messageId] = mapped;
      setCitations(mapped);
    };

    const stopAttempt = () => {
      if (!current() || stream?.terminal) return;
      showAssistant(t("cpage.5"), "stopped");
      setCitations([]);
      setIsDrawerOpen(false);
      attemptRef.current = null;
      controllerRef.current = null;
      setIsStreaming(false);
      // UI cancellation must not wait for transport or its cleanup promise.
      if (reader) void reader.cancel().catch(() => { /* Connection may already be closed. */ });
    };
    controller.signal.addEventListener("abort", stopAttempt, { once: true });

    // Refused before anything was saved: the limit of a minute, or of a day, which says so itself.
    const overLimit = async (refused: Response) => {
      const limit = limitMessage((await refused.json().catch(() => null))?.detail);
      if (!current()) return;
      setStatus("error");
      setErrorMessage(limit);
      setCitations([]);
      showAssistant(limit, "failed");
    };

    try {
      const authHeaders: Record<string, string> = {
        "Content-Type": "application/json",
      };

      // 2. Ensure active conversation session exists
      let convId = conversationIdRef.current;
      if (!convId) {
        const convRes = await fetch(`${API_BASE_URL}/v1/conversations`, {
          method: "POST",
          headers: authHeaders,
          credentials: "include",
          body: JSON.stringify({}),
          signal: controller.signal,
        });

        if (!current()) return;

        if (convRes.status === 401) {
          setStatus("unauthorized");
          setErrorMessage(t("cpage.1"));
          return;
        }

        if (convRes.status === 429) return await overLimit(convRes);

        if (!convRes.ok) {
          throw new Error(t("cpm.1", { status: convRes.status }));
        }

        const convData = await convRes.json();
        if (!current()) return;
        convId = convData.id;
        if (!convId || !UUID7.test(convId)) throw new Error("Invalid created conversation");
        if (draft && !draft.created(convId)) throw new Error("Private draft binding conflict");
        conversationIdRef.current = convId;
        if (convId && UUID7.test(convId)) {
          rememberConversation(convId); setActiveConversationId(convId); createdConversation = true;
          unlistedConversationRef.current = true;
        }
      }

      if (MULTI_AGENT && waitingRunRef.current && convId) {
        const pendingPath = `${API_BASE_URL}/v1/conversations/${convId}/agent-runs/${waitingRunRef.current}`;
        const pending = await fetch(pendingPath, { headers: authHeaders, credentials: "include", cache: "no-store", signal: controller.signal });
        if (!current()) return;
        if (pending.status === 401) {
          setStatus("unauthorized"); setErrorMessage(t("cpage.1")); return;
        }
        if (pending.ok) {
          const run = await pending.json();
          if (run.status !== "waiting_user" || !Number.isSafeInteger(run.version) || run.version < 1) throw new Error("Run changed");
          const resumed = await fetch(`${pendingPath}:resume`, { method: "POST", headers: authHeaders, credentials: "include",
            body: JSON.stringify({ expected_version: run.version, content }), signal: controller.signal });
          if (!current()) return;
          if (resumed.status === 401) {
            setStatus("unauthorized"); setErrorMessage(t("cpage.1")); return;
          }
          if (!resumed.ok) throw new Error("Resume unavailable");
          const data = await resumed.json();
          const resumedStream = new ChatStream(convId);
          resumedStream.accept({ id: data.message.message_id, event: "message.started", data: JSON.stringify({ conversation_id: convId, message_id: data.message.message_id }) });
          const snapshot = resumedStream.accept({ id: data.run.id, event: "message.completed", data: JSON.stringify(data.message) });
          resumedStream.finish();
          draft?.accepted();
          waitingRunRef.current = data.run.status === "waiting_user" ? data.run.id : null;
          setWaitingClarification(data.run.status === "waiting_user");
          showSnapshot(snapshot);
          return;
        }
        if (pending.status !== 404) throw new Error("Current run access unavailable");
        // Older conversations may have a clarification without a run record.
        // A new explicit user message follows the established stream contract.
        waitingRunRef.current = null;
        setWaitingClarification(false);
      }

      // 3. Stream message from backend
      const response = await fetch(
        `${API_BASE_URL}/v1/conversations/${convId}/messages:stream`,
        {
          method: "POST",
          headers: authHeaders,
          credentials: "include",
          body: JSON.stringify({ content, client_id: assistantClientId() }),
          signal: controller.signal,
        }
      );

      if (!current()) return;

      if (response.status === 401) {
        setStatus("unauthorized");
        setErrorMessage(t("cpage.1"));
        return;
      }

      if (response.status === 503 && response.headers?.get("Retry-After")) {
        // Admission control: the server refused the turn before saving anything, so nothing was sent and
        // retrying the same question is safe.
        setStatus("error");
        setErrorMessage(t("cpage2.1"));
        setCitations([]);
        showAssistant(t("cpage2.1"), "failed");
        return;
      }

      if (response.status === 429) return await overLimit(response);

      if (!response.ok) {
        throw new Error(t("cpm.2", { status: response.status }));
      }

      if (!response.body) {
        throw new Error(t("cpage.6"));
      }

      reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8", { fatal: true });
      const parser = new SseParser();
      stream = new ChatStream(convId!, response.headers?.get("X-Request-Id"));
      const acceptFrames = (frames: ReturnType<SseParser["push"]>) => {
        for (const frame of frames) {
          if (stream!.terminal || !current()) break;
          const snapshot = stream!.accept(frame);
          // The API persists the user message before emitting message.started.
          if (frame.event === "message.started") draft?.accepted();
          showSnapshot(snapshot);
        }
      };

      while (!stream.terminal) {
        const { value, done } = await reader.read();
        if (!current()) return;
        if (done) {
          acceptFrames(parser.push(decoder.decode()));
          acceptFrames(parser.finish());
          stream.finish();
          break;
        }
        acceptFrames(parser.push(decoder.decode(value, { stream: true })));
      }
    } catch (err: unknown) {
      if (!current() || stream?.terminal) return;
      if (controller.signal.aborted) {
        showAssistant(t("cpage.5"), "stopped");
        setCitations([]);
        return;
      }
      const msg = err instanceof ChatStreamError ? err.message : FAILED_GUIDANCE;
      if (err instanceof ChatStreamError) console.warn("chat_stream_protocol", err.code);
      setStatus("error");
      setErrorMessage(msg);
      setCitations([]);
      showAssistant(msg, err instanceof ChatStreamError && err.code === "UNKNOWN_STREAM" ? "unknown" : "failed");
    } finally {
      controller.signal.removeEventListener("abort", stopAttempt);
      if (current()) {
        if (createdConversation) { unlistedConversationRef.current = false; setHistoryRevision(value => value + 1); }
        attemptRef.current = null;
        controllerRef.current = null;
        setIsStreaming(false);
      }
      if (reader) {
        void reader.cancel().catch(() => { /* Connection may already be closed. */ });
        reader.releaseLock();
      }
    }
  }, []);

  useEffect(() => {
    if (!askNow) return;
    setAskNow("");
    void handleSendMessage(askNow);
  }, [askNow, handleSendMessage]);

  const cases = usePageOpen()("/tickets");
  function prepareCase(question: string, kind: CaseKind, answered: boolean) {
    if (question.trim()) leaveHandover({ question, answered });
    window.location.assign(`/tickets?kind=${kind}`);
  }

  return (
    <AppShell activeNav="chat" publicKnowledge>
      <div className="campus-chat-page">
        <AfterSignIn onFound={setUnsent} />
        {waitingClarification && <p role="status" className="campus-chat-strip">{t("cpage2.2")}</p>}
        {SERVICE_DEMO && serviceIntent && <div className="campus-chat-strip"><p>{t("cpage2.3")}</p>
          <Link className="fluent-btn-primary" href={`/services?kind=${serviceIntent}`}>{serviceIntent === "GRADE_APPEAL" ? t("cpm.3") : t("cpm.4")}</Link></div>}
        {CERTIFICATE_DEMO && certificateError && <p role="alert" className="campus-chat-strip" data-tone="danger">{certificateError}</p>}
        {CERTIFICATE_DEMO && certificateIntent && <div className="campus-chat-strip"><p>{t("cpage2.4")}</p>
          <button type="button" className="fluent-btn-primary" onClick={() => setCertificateOpen(true)}>{t("cpage2.5")}</button></div>}
        {certificateOpen && <AccessibleDialog open onClose={() => setCertificateOpen(false)} labelledBy="chat-certificate-title" className="campus-request-dialog"><h2 id="chat-certificate-title" className="sr-only">{t("cpage2.6")}</h2>
          <button type="button" className="fluent-btn-secondary m-4" onClick={() => setCertificateOpen(false)}>{t("cpage2.7")}</button>
          <CertificateWorkspace embedded />
        </AccessibleDialog>}
        {status === "unauthorized" && <SignInStrip ended={errorMessage} question={[...messages].reverse().find(message => message.role === "user")?.content} />}

        <div className="flex-1 min-h-0 w-full">
          <RouteDraftChatPanel
            notice={status === "loading" ? <div role="status" className="chat-opening"><span className="sr-only">{t("chatx.opening")}</span><i className="campus-skeleton" /><i className="campus-skeleton" /><i className="campus-skeleton" /></div>
              : status === "error" && historyBlockedRef.current ? <div className="campus-empty-state">
                <FileText aria-hidden="true" />
                <p role="alert">{errorMessage || t("cpage.2")}</p>
                <div className="chat-opening-actions">
                  <button type="button" className="fluent-btn-primary" onClick={() => switchConversation(activeConversationId, false)}>{t("chat.15")}</button>
                  <button type="button" className="fluent-btn-secondary" onClick={() => switchConversation(null)}>{t("chat.5")}</button>
                </div>
              </div> : undefined}
            draftId={activeConversationId || "new"}
            initialDraft={unsent || (activeConversationId ? "" : initialDraft)}
            retainUntilAcknowledged
            disabled={historyBlockedRef.current || status === "unauthorized"}
            historyContent={<ConversationHistory activeId={activeConversationId} revision={historyRevision} onSelect={id => switchConversation(id)} />}
            conversationId={activeConversationId || undefined}
            messages={messages}
            isStreaming={isStreaming}
            onSendMessage={handleSendMessage}
            onStopStreaming={() => controllerRef.current?.abort()}
            onClearMessages={() => switchConversation(null)}
            onHandover={cases ? () => {
              // Not a dead end: open the case form that fits the last question, filled in; nothing is sent until the student confirms.
              const lastUserIndex = messages.map((m) => m.role).lastIndexOf("user");
              const question = lastUserIndex >= 0 ? messages[lastUserIndex].content : "";
              const reply = messages.slice(lastUserIndex + 1).find((m) => m.role === "assistant");
              const answered = !!reply && !["abstained", "failed", "unknown", "stopped", "streaming"].includes(reply.status ?? "");
              prepareCase(question, caseIntent(question) ?? "GENERAL_SUPPORT", answered);
            } : undefined}
            onPrepareCase={cases ? prepareCase : undefined}
            onFeedbackSubmit={submitFeedback}
            onCitationClick={(citationId) => {
              const selected = Object.values(citationSetsRef.current).find((items) => items.some((item) => item.id === citationId));
              if (selected) { setCitations(selected); setOpenSource(citationId); setIsDrawerOpen(true); }
            }}
            onRetry={() => {
              const lastUserMsg = [...messages].reverse().find((m) => m.role === "user");
              if (lastUserMsg) {
                void handleSendMessage(lastUserMsg.content);
              }
            }}
          />
        </div>

        <CitationDrawer
          isOpen={isDrawerOpen}
          citations={citations}
          activeId={openSource}
          onClose={() => setIsDrawerOpen(false)}
        />
      </div>
    </AppShell>
  );
}

/** Gives back what the person could not send before the sign-in. A part of its own: only inside the shell is it known who is signed in. */
function AfterSignIn({ onFound }: { onFound: (question: string) => void }) {
  const reader = useShellActor()?.id;
  useEffect(() => { const question = reader && takeUnsent(reader); if (question) onFound(question); }, [reader, onFound]);
  return null;
}

/** Asks a visitor to sign in, and tells whoever was signed in that the session has ended. */
function SignInStrip({ ended, question }: { ended: string; question?: string }) {
  const t = useT();
  const actor = useShellActor(), visitor = actor?.visitor;
  return <div className="campus-chat-strip" data-tone={visitor ? undefined : "warning"}>
    <p role="alert">{visitor ? t("chatx.signInToAsk") : ended}</p><a className="fluent-btn-secondary" href={sessionLoginHref()} onClick={() => { if (question) keepUnsent(question, actor?.id); }}>{t("cpage2.8")}</a>
  </div>;
}
