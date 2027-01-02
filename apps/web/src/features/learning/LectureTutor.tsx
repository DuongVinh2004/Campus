"use client";
// The lecture assistant beside the PDF reader: a conversation about the whole lecture, answered by the server from the
// lecture only, with every quote checked against the page it names. The conversation is kept in this browser only
// (per account and version); the server keeps no question or answer.
import Link from "@/components/shared/PageLink";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { Eraser, Send, Sparkles } from "lucide-react";
import {
  LearningApiError, LearningGateway, wholeAnswer,
  type StudyAnswer, type StudyCapability, type StudyMode, type StudyQuestion, type StudyTurn,
} from "../../lib/data/api/learning-gateway";
import { useT, type MessageKey } from "../../lib/i18n";
import "@/lib/i18n/learning";
import { useConfirm } from "../../components/shared/ConfirmProvider";
import type { ReaderSelection } from "./reader/LearningPdfReader";
import styles from "./learning.module.css";

export type TutorMessage = {
  id: string; role: "student" | "assistant"; text: string; mode: StudyMode; page: number; quote?: string;
  answer?: StudyAnswer; error?: string; /** The student said the answer was wrong. */ reported?: boolean;
  /** What to send again when it failed for a reason that may pass. */ retry?: Omit<StudyQuestion, "history">;
};
const CHOOSABLE: StudyMode[] = ["ask", "explain", "example", "summary", "quiz", "hint"];
const KEEP = 40;
const WAIT_MS = 45_000; // a first question on a long file reads the whole file; past this the server is not going to answer
/** [1,2,3,5] as "1–3, 5". */
export function pageRanges(pages: number[]) {
  const runs: number[][] = [];
  for (const page of [...pages].sort((a, b) => a - b)) { const run = runs.at(-1); if (run && page === run[1] + 1) run[1] = page; else runs.push([page, page]); }
  return runs.map(([from, to]) => from === to ? `${from}` : `${from}–${to}`).join(", ");
}
const STATUS_TONE = { ANSWERED: "success", NOT_IN_MATERIAL: "neutral", OUT_OF_SCOPE: "neutral", UNVERIFIED: "warning", CLARIFY: "neutral", HOMEWORK: "neutral", FIGURE: "neutral" } as const;
const VERDICT_TONE = { CORRECT: "success", PARTIAL: "warning", INCORRECT: "danger" } as const;
const storageKey = (actorId: string, versionId: string) => `campus247.lecture-tutor.v1:${actorId}:${versionId}`;

export function loadTutorHistory(actorId: string | undefined, versionId: string): TutorMessage[] {
  if (!actorId || typeof window === "undefined") return [];
  try {
    const value = JSON.parse(window.localStorage.getItem(storageKey(actorId, versionId)) || "[]");
    return Array.isArray(value) ? value.filter(m => m && typeof m.id === "string" && (m.role === "student" || m.role === "assistant")
      && typeof m.text === "string" && Number.isInteger(m.page)).slice(-KEEP)
      .map(m => m.answer ? { ...m, answer: wholeAnswer(m.answer) } : m) : [];
  } catch { return []; }
}
function saveTutorHistory(actorId: string | undefined, versionId: string, messages: TutorMessage[]) {
  if (!actorId || typeof window === "undefined") return;
  try {
    if (messages.length) window.localStorage.setItem(storageKey(actorId, versionId), JSON.stringify(messages.slice(-KEEP)));
    else window.localStorage.removeItem(storageKey(actorId, versionId));
  } catch { /* Storage full or blocked: the conversation still works for this visit. */ }
}

/** Markdown with formulas ($…$ and $$…$$); raw HTML and images are never rendered. */
export function StudyMarkdown({ text }: { text: string }) {
  return <div className={styles.tutorMarkdown}>
    <ReactMarkdown skipHtml remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", trust: false }]]}
      components={{ img: ({ alt }) => <span>{alt}</span>, a: ({ children }) => <span>{children}</span> }}>{text}</ReactMarkdown>
  </div>;
}

function newId() { return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : String(Date.now() + Math.random()); }

export function LectureTutor({ actorId, versionId, pageNo, capability, request, draft, onDraftTaken, onSource, onElsewhere }: {
  actorId?: string; versionId: string; pageNo: number; capability: StudyCapability;
  request?: { sequence: number; selection: ReaderSelection };
  /** A question brought here from a practice question or another lecture: put into the box, never sent by itself. */ draft?: { sequence: number; text: string }; /** It is in the box now: coming back to this lecture later must not bring it again. */ onDraftTaken?: () => void;
  onSource: (page: number, quote?: string) => void; onElsewhere?: (versionId: string, page: number, question: string) => void;
}) {
  const t = useT();
  const confirm = useConfirm();
  const api = useMemo(() => new LearningGateway(undefined, actorId), [actorId]);
  const [messages, setMessages] = useState<TutorMessage[]>(() => loadTutorHistory(actorId, versionId));
  const [mode, setMode] = useState<StudyMode>("ask");
  const [scope, setScope] = useState<"page" | "section" | "document">("document");
  const [question, setQuestion] = useState("");
  const [selected, setSelected] = useState<{ page: number; quote: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const input = useRef<HTMLTextAreaElement>(null), thread = useRef<HTMLDivElement>(null);
  const [said, setSaid] = useState(""); // one short line for a screen reader; the answer itself is read when the person goes to it
  const latest = useRef<HTMLDivElement>(null), running = useRef<AbortController | null>(null);
  const generation = useRef(0), handled = useRef(0), brought = useRef(0);
  const modes = CHOOSABLE.filter(m => capability.modes.includes(m));

  useEffect(() => { generation.current++; setMessages(loadTutorHistory(actorId, versionId)); setSelected(null); setBusy(false); return () => running.current?.abort(); }, [actorId, versionId]);
  useEffect(() => { saveTutorHistory(actorId, versionId, messages); }, [actorId, versionId, messages]);
  useEffect(() => { if (!modes.includes(mode) && modes.length) setMode(modes[0]); }, [modes.join(","), mode]);
  // The last question goes to the top, so that a long answer is read from its beginning.
  useEffect(() => { const el = thread.current, at = latest.current; if (el) el.scrollTop = at ? at.offsetTop - el.offsetTop : el.scrollHeight; }, [messages.length, busy]);
  useEffect(() => {
    if (!request || request.sequence <= handled.current || request.selection.version_id !== versionId) return;
    handled.current = request.sequence;
    const quote = request.selection.anchor.text_quote?.exact?.trim();
    setSelected(quote ? { page: request.selection.page_no, quote: quote.slice(0, 2000) } : null);
    if (modes.includes("explain") && !question.trim()) setMode("explain");
    requestAnimationFrame(() => input.current?.focus());
  }, [request, versionId]);

  useEffect(() => {
    if (!draft || draft.sequence <= brought.current) return;
    brought.current = draft.sequence;
    setQuestion(draft.text.slice(0, 2000)); setSelected(null);
    if (modes.includes("ask")) setMode("ask");
    requestAnimationFrame(() => input.current?.focus({ preventScroll: true }));
    onDraftTaken?.();
  }, [draft]);

  async function report(message: TutorMessage) {
    const pages = [...new Set(message.answer?.citations.map(c => c.page_no))].slice(0, 5);
    const turn = generation.current;
    try {
      await api.studyReport(versionId, pages.length ? pages : [message.page]);
      if (generation.current === turn) setMessages(list => list.map(m => m.id === message.id ? { ...m, reported: true } : m));
      setSaid(t("sta.reported"));
    } catch { setSaid(t("sta.reportFailed")); throw new Error(t("sta.reportFailed")); }
  }

  function history(list: TutorMessage[]): StudyTurn[] {
    return list.filter(m => m.role === "student" ? m.text : m.answer?.answer).slice(-6)
      .map(m => ({ role: m.role, text: (m.role === "student" ? m.text : m.answer?.answer || "").slice(0, 900) }));
  }

  async function send(body: Omit<StudyQuestion, "history">, shown: string, before = messages) {
    if (busy || remaining === 0) return;
    const ask: TutorMessage = { id: newId(), role: "student", text: shown, mode: body.mode, page: body.page_no, quote: body.quote };
    const turn = generation.current;
    const past = history(before);
    const controller = running.current = new AbortController(), timer = window.setTimeout(() => controller.abort(), WAIT_MS);
    setMessages([...before, ask]); setBusy(true); setSaid("");
    try {
      const answer = await api.studyAsk(versionId, { ...body, history: past }, controller.signal);
      if (generation.current !== turn) return;
      setRemaining(answer.remaining_today);
      setMessages(list => [...list, { id: newId(), role: "assistant", text: answer.answer || "", mode: body.mode, page: body.page_no, answer }]);
      setSaid(t("sta.answered"));
    } catch (error) {
      if (generation.current !== turn) return;
      const code = error instanceof LearningApiError ? error.code : "";
      const key: MessageKey = code === "STUDY_DAILY_LIMIT" ? "sta.limit" : code === "STUDY_ASSISTANT_OFF" || code === "STUDY_MODE_OFF" ? "sta.off"
        : code === "NO_TEXT_SOURCE" ? "sta.noText" : code === "LEARNING_AI_CAP_REACHED" ? "sta.cap" : "sta.error";
      if (code === "STUDY_DAILY_LIMIT") setRemaining(0);
      setMessages(list => [...list, { id: newId(), role: "assistant", text: "", mode: body.mode, page: body.page_no, error: t(key), retry: key === "sta.error" ? body : undefined }]);
      setSaid(t(key));
    } finally { window.clearTimeout(timer); if (generation.current === turn) {
      setBusy(false);
      // The button that was pressed is gone and focus with it: back to the question box. Someone typing elsewhere is left alone, and a
      // phone would open its keyboard over the answer.
      if ((!document.activeElement || document.activeElement === document.body) && !window.matchMedia?.("(pointer: coarse)").matches) input.current?.focus({ preventScroll: true });
    } }
  }

  /** The same question again: the failed attempt leaves the conversation. */
  function again(message: TutorMessage) {
    const at = messages.findIndex(m => m.id === message.id), asked = messages[at - 1];
    if (!message.retry || asked?.role !== "student" || busy) return;
    void send(message.retry, asked.text, messages.filter(m => m.id !== message.id && m.id !== asked.id));
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (busy || remaining === 0) return; // Enter while an answer is on its way keeps what was typed
    const text = question.trim();
    if (!text && !selected && mode === "ask") return;
    const page = selected?.page ?? pageNo;
    const chosen: StudyMode = !text && mode === "ask" ? (modes.includes("explain") ? "explain" : "ask") : mode;
    const shown = text || (selected ? `${t(`sta.mode.${chosen}` as MessageKey)}: “${selected.quote.slice(0, 140)}”` : t(`sta.mode.${chosen}` as MessageKey));
    void send({ mode: chosen, question: text, page_no: page, quote: selected?.quote, scope: chosen === "summary" ? scope : undefined }, shown);
    setQuestion(""); setSelected(null);
  }

  function grade(message: TutorMessage, item: { id: string; question: string; page_no: number }) {
    const key = `${message.id}:${item.id}`, answer = (drafts[key] || "").trim();
    if (!answer || !capability.modes.includes("quiz")) return;
    void send({ mode: "check", question: item.question, page_no: item.page_no, student_answer: answer.slice(0, 2000) },
      `${item.question}\n${t("sta.quiz.answer")}: ${answer}`);
    setDrafts(value => ({ ...value, [key]: "" }));
  }

  async function clear() {
    const at = generation.current;
    if (!await confirm({ title: t("sta.clearTitle"), description: t("sta.clearText"), confirmLabel: t("sta.newChat"), cancelLabel: t("sta.clearKeep"), destructive: true })
      || generation.current !== at) return; // another lecture was opened meanwhile
    generation.current++; running.current?.abort(); setMessages([]); setBusy(false); setSelected(null);
  }

  const starters: { mode: StudyMode; label: MessageKey; scope?: "document" }[] = [
    { mode: "explain", label: "sta.starter.explain" }, { mode: "summary", label: "sta.starter.summary", scope: "document" }, { mode: "quiz", label: "sta.starter.quiz" },
  ];

  return <section className={styles.tutor} data-ask id="lecture-tutor" aria-label={t("sta.title")}>
    <header className={styles.tutorHead}>
      <div><h3><Sparkles size={18} aria-hidden="true" /> {t("sta.title")}</h3><p>{t("sta.subtitle")}</p></div>
      <button type="button" className={styles.tutorIcon} disabled={!messages.length} onClick={() => void clear()} aria-label={t("sta.newChat")} title={t("sta.newChat")}><Eraser size={18} aria-hidden="true" /></button>
    </header>
    <div ref={thread} className={styles.tutorThread} aria-busy={busy}>
      {!messages.length && <div className={styles.tutorEmpty}><p>{t("sta.empty")}</p><div className={styles.tutorChips}>
        {starters.filter(s => capability.modes.includes(s.mode)).map(s => <button type="button" key={s.label} disabled={busy || remaining === 0}
          onClick={() => void send({ mode: s.mode, question: "", page_no: pageNo, scope: s.scope }, t(s.label))}>{t(s.label)}</button>)}
      </div></div>}
      {messages.map((message, at) => message.role === "student"
        ? <div key={message.id} ref={at >= messages.length - 2 ? latest : undefined} className={styles.tutorAsk}><span className={styles.tutorWho}>{t(`sta.mode.${message.mode}` as MessageKey)}, {t("sta.page", { p: message.page }).toLowerCase()}</span><p>{message.text}</p></div>
        : <TutorReply key={message.id} message={message} t={t} busy={busy || remaining === 0} onAgain={again} drafts={drafts} setDrafts={setDrafts} onSource={onSource} onGrade={grade} onReport={capability.settings ? undefined : report}
          onElsewhere={onElsewhere && ((id, page) => onElsewhere(id, page, messages[at - 1]?.role === "student" ? messages[at - 1].text : ""))}
          onFollow={text => void send({ mode: "ask", question: text, page_no: message.page }, text)} />)}
      {busy && <p className={styles.tutorThinking} role="status">{t("sta.thinking")}</p>}
    </div>
    <p className="sr-only" role="status">{said}</p>
    {selected && <div className={styles.tutorSelected}><span>{t("sta.selected", { p: selected.page })}: “{selected.quote.slice(0, 160)}{selected.quote.length > 160 ? "…" : ""}”</span>
      <button type="button" onClick={() => setSelected(null)} aria-label={t("sta.clearSelection")}>×</button></div>}
    <div className={styles.tutorModes} role="radiogroup" aria-label={t("sta.modes")}>
      {modes.map(m => <label key={m}><input type="radio" name={`tutor-mode-${versionId}`} checked={mode === m} onChange={() => setMode(m)} />{t(`sta.mode.${m}` as MessageKey)}</label>)}
    </div>
    {mode === "summary" && <label className={styles.tutorScope}>{t("sta.scope")}<select value={scope} onChange={e => setScope(e.target.value as typeof scope)}>
      <option value="page">{t("sta.scope.page")}</option><option value="section">{t("sta.scope.section")}</option><option value="document">{t("sta.scope.document")}</option></select></label>}
    <form className={styles.tutorForm} onSubmit={submit}>
      <label className="sr-only" htmlFor="lecture-tutor-question">{t("sta.question")}</label>
      <textarea id="lecture-tutor-question" ref={input} rows={2} maxLength={2000} value={question} disabled={remaining === 0}
        placeholder={mode === "hint" ? t("sta.placeholder.hint") : t("sta.placeholder")} onChange={e => setQuestion(e.target.value)}
        onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }} />
      <button type="submit" className={styles.tutorSend} disabled={busy || remaining === 0 || (!question.trim() && !selected && mode === "ask")} aria-label={t("sta.send")} title={t("sta.send")}><Send size={18} aria-hidden="true" /></button>
    </form>
    <p className={styles.tutorFoot}>{remaining !== null && <strong>{t("sta.remaining", { n: remaining })}. </strong>}{t("sta.disclaimer")} {t("sta.localHistory")}</p>
  </section>;
}

function TutorReply({ message, t, busy, onAgain, drafts, setDrafts, onSource, onGrade, onFollow, onReport, onElsewhere }: {
  message: TutorMessage; t: ReturnType<typeof useT>; busy: boolean; onAgain: (message: TutorMessage) => void; drafts: Record<string, string>;
  setDrafts: (update: (value: Record<string, string>) => Record<string, string>) => void;
  onSource: (page: number, quote?: string) => void; onGrade: (message: TutorMessage, item: { id: string; question: string; page_no: number }) => void;
  onFollow: (text: string) => void; onReport?: (message: TutorMessage) => Promise<void>; onElsewhere?: (versionId: string, page: number) => void;
}) {
  const [reporting, setReporting] = useState<"" | "sending" | "failed">("");
  if (message.error || !message.answer) return <div className={styles.tutorReply} data-status="ERROR"><p className={styles.tutorNote}>{message.error || t("sta.error")}</p>
    {message.retry && <div className={styles.tutorChips}><button type="button" disabled={busy} onClick={() => onAgain(message)}>{t("asx.retry")}</button></div>}</div>;
  const a = message.answer;
  return <div className={styles.tutorReply} data-status={a.status}>
    <div className={styles.tutorWho}>{t("sta.ai")}<span className="campus-pill" data-tone={STATUS_TONE[a.status]}>{t(`sta.status.${a.status}` as MessageKey)}</span>
      {a.verdict && <span className="campus-pill" data-tone={VERDICT_TONE[a.verdict]}>{t(`sta.verdict.${a.verdict}` as MessageKey)}</span>}</div>
    {a.status === "UNVERIFIED" ? <p>{t("sta.unverified")}</p> : a.status !== "ANSWERED" ? <p>{t(`sta.refusal.${a.status}` as MessageKey)}</p> : a.answer ? <StudyMarkdown text={a.answer} /> : null}
    {a.status === "OUT_OF_SCOPE" && <Link className={styles.tutorLink} href="/chat">{t("sta.askAssistant")}</Link>}
    {a.covered_pages && a.covered_pages.length > 0 && <p className={styles.tutorWho}>{t("sta.covered", { pages: pageRanges(a.covered_pages) })}</p>}
    {a.status !== "FIGURE" && (a.unreadable_pages?.length ?? 0) > 0 && <p className={styles.tutorNote}>{t("sta.unreadable", { pages: pageRanges(a.unreadable_pages!) })}</p>}
    {onElsewhere && (a.elsewhere?.length ?? 0) > 0 && <div className={styles.tutorSources}><span>{t("sta.elsewhere")}</span><div className={styles.tutorChips}>
      {a.elsewhere!.map(e => <button type="button" key={`${e.version_id}:${e.page_no}`} onClick={() => onElsewhere(e.version_id, e.page_no)}>{t("sta.elsewhereOpen", { title: e.title, p: e.page_no })}{e.heading ? `: ${e.heading.slice(0, 60)}` : ""}</button>)}</div></div>}
    {a.illustrative && <p className={styles.tutorNote}>{t("sta.illustrative")}</p>}
    {a.quiz.length > 0 && <ol className={styles.tutorQuiz}>{a.quiz.map(item => {
      const key = `${message.id}:${item.id}`;
      return <li key={item.id}><p>{item.question}</p>
        <label className="sr-only" htmlFor={`quiz-${key}`}>{t("sta.quiz.answer")}</label>
        <textarea id={`quiz-${key}`} rows={2} maxLength={2000} placeholder={t("sta.quiz.answer")} value={drafts[key] || ""}
          onChange={e => { const value = e.target.value; setDrafts(d => ({ ...d, [key]: value })); }} />
        <div className={styles.tutorChips}><button type="button" disabled={busy || !(drafts[key] || "").trim()} onClick={() => onGrade(message, item)}>{t("sta.quiz.check")}</button>
          <button type="button" onClick={() => onSource(item.page_no)}>{t("sta.quiz.see", { p: item.page_no })}</button></div></li>;
    })}</ol>}
    {a.citations.length > 0 && <div className={styles.tutorSources}><span>{t("sta.sources")}</span><ul>{a.citations.map((c, i) => <li key={i}>
      <button type="button" onClick={() => onSource(c.page_no, c.quote && c.kind === "PAGE" && c.source === "PDF" ? c.quote : undefined)}
        aria-label={t(c.quote && c.kind === "PAGE" && c.source === "PDF" ? "sta.openPage" : "sta.openPageOnly", { p: c.page_no })}>
        {t("sta.page", { p: c.page_no })}{c.source === "OCR" ? `, ${t("sta.ocrSource")}` : c.source === "LECTURER" ? `, ${t("sta.lecturerNote")}` : ""}</button>
      {c.quote && <blockquote>{c.quote.length > 220 ? `${c.quote.slice(0, 220)}…` : c.quote}</blockquote>}</li>)}</ul></div>}
    {(a.related_pages?.length ?? 0) > 0 && <div className={styles.tutorSources}><span>{t("sta.related")}</span><div className={styles.tutorChips}>
      {a.related_pages!.map(p => <button type="button" key={p.page_no} onClick={() => onSource(p.page_no)}>{t("sta.page", { p: p.page_no })}{p.heading ? `: ${p.heading.slice(0, 40)}` : ""}</button>)}</div></div>}
    {a.follow_ups.length > 0 && <div className={styles.tutorSources}><span>{t(a.status === "CLARIFY" ? "sta.didYouMean" : "sta.followUps")}</span><div className={styles.tutorChips}>
      {a.follow_ups.map((f, i) => <button type="button" key={i} disabled={busy} onClick={() => onFollow(f)}>{f}</button>)}</div></div>}
    {a.status === "ANSWERED" && onReport && (message.reported ? <p className={styles.tutorWho}>{t("sta.reported")}</p>
      : <p className={styles.tutorWho}><button type="button" className="campus-text-button" disabled={reporting === "sending"}
        onClick={() => { setReporting("sending"); onReport(message).then(() => setReporting(""), () => setReporting("failed")); }}>{t("sta.report")}</button>
        {reporting === "failed" && <span>{t("sta.reportFailed")}</span>}</p>)}
  </div>;
}
