"use client";

import { sessionExpiredMessage } from "@/lib/api/session-message";
import React, { useEffect, useId, useRef, useState } from "react";
import { LoaderCircle, Mic, Square } from "lucide-react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { useT } from "@/lib/i18n";
import { createPortal } from "react-dom";

export const MAX_SECONDS = 60;
// Measured on the D6b set (evals/results/asr-20261126): WebM/Opus at 32 kbit/s keeps the word error rate under 20 %.
export const AUDIO_BITS_PER_SECOND = 32000;

export interface VoiceResult { text: string; segments: { start: number; end: number; text: string }[]; language: string; duration_s: number }

export async function transcribe(audio: Blob): Promise<VoiceResult> {
  const form = new FormData();
  form.append("audio", audio, audio.type.includes("ogg") ? "voice.ogg" : "voice.webm");
  const response = await fetch(`${CAMPUS_API_BASE_URL.replace(/\/$/, "")}/v1/input/voice:transcribe`, { method: "POST", body: form, credentials: "include" });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(response.status === 401 ? sessionExpiredMessage() : body.detail || "Không nhận dạng được giọng nói.");
  return body as VoiceResult;
}

export interface Recorder { start(): Promise<void>; stop(): Promise<Blob>; cancel(): void }

/** MediaRecorder on the microphone; audio stays in memory until the person sends it for recognition. */
export function microphoneRecorder(): Recorder {
  let recorder: MediaRecorder | null = null;
  let stream: MediaStream | null = null;
  let chunks: Blob[] = [];
  const release = () => { stream?.getTracks().forEach((t) => t.stop()); stream = null; };
  return {
    async start() {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm"].find((t) => MediaRecorder.isTypeSupported?.(t)) ?? "";
      recorder = new MediaRecorder(stream, { mimeType: type || undefined, audioBitsPerSecond: AUDIO_BITS_PER_SECOND });
      chunks = [];
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
      recorder.start();
    },
    stop() {
      return new Promise<Blob>((resolve) => {
        if (!recorder) { resolve(new Blob()); return; }
        recorder.onstop = () => { release(); resolve(new Blob(chunks, { type: recorder?.mimeType || "audio/webm" })); };
        recorder.stop();
      });
    },
    cancel() { try { recorder?.stop(); } catch { /* already stopped */ } release(); chunks = []; },
  };
}

/** Speak a question: record (at most 60 s), see the recognised text, correct it, then send it yourself. Nothing is sent alone. */
/** `compact` draws only a microphone icon (inside the chat composer); the note, status and check card then open in `panelHost`. */
export function VoiceInput({ onSend, recorder: makeRecorder = microphoneRecorder, recognize = transcribe, compact = false, panelHost = null }: {
  onSend: (message: string) => void; recorder?: () => Recorder; recognize?: (audio: Blob) => Promise<VoiceResult>;
  compact?: boolean; panelHost?: HTMLElement | null;
}) {
  const t = useT();
  const NOTE = t("inp.voiceNote");
  const [state, setState] = useState<"idle" | "recording" | "working" | "ready">("idle");
  const [seconds, setSeconds] = useState(0);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const noteId = useId();
  const recorder = useRef<Recorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (timer.current) clearInterval(timer.current); recorder.current?.cancel(); }, []);

  async function start() {
    setError(null); setText("");
    try {
      recorder.current = makeRecorder();
      await recorder.current.start();
      setSeconds(0); setState("recording");
      timer.current = setInterval(() => setSeconds((s) => {
        if (s + 1 >= MAX_SECONDS) void stop();
        return s + 1;
      }), 1000);
    } catch {
      setError(t("inp.micError"));
      setState("idle");
    }
  }

  async function stop() {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    if (!recorder.current) return;
    const current = recorder.current;
    recorder.current = null;
    setState("working");
    try {
      const audio = await current.stop();
      const result = await recognize(audio);
      if (!result.text.trim()) {
        setError(t("inp.noSpeech"));
        setState("idle");
        return;
      }
      setText(result.text); setState("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("inp.voiceError"));
      setState("idle");
    }
  }

  const open = state !== "idle" || Boolean(error);
  const iconLabel = state === "recording" ? t("inp.finish") : t("inp.record");
  const trigger = state === "recording" && !compact ? null : (
    <button type="button" className={compact ? `campus-input-icon${state === "recording" ? " campus-input-recording" : ""}` : "fluent-btn-secondary"}
      disabled={state === "working"} aria-describedby={noteId} aria-label={compact ? iconLabel : undefined}
      title={compact ? iconLabel : NOTE} onClick={() => void (state === "recording" ? stop() : start())}>
      {state === "recording" ? <Square size={15} fill="currentColor" aria-hidden="true" /> : <Mic size={compact ? 19 : 17} aria-hidden="true" />}
      {!compact && t("inp.record")}
    </button>
  );
  // The note is said before the microphone opens (screen readers through aria-describedby, sighted users on hover); shown in
  // full while recording. It stays in the page all the time so aria-describedby always resolves.
  const card = open && (
    <section aria-label={t("inp.voiceLabel")} className="ask-tool">
      {state === "recording" && (
        <>
          <div className="ask-tool-live">
            <i aria-hidden="true" /><strong>{t("inp.live", { s: seconds, max: MAX_SECONDS })}</strong>
            <button type="button" className="fluent-btn-primary" onClick={() => void stop()}>{t("inp.stop")}</button>
          </div>
          <div className="ask-tool-meter" aria-hidden="true"><span style={{ width: `${(seconds / MAX_SECONDS) * 100}%` }} /></div>
        </>
      )}
      {state === "working" && <p role="status"><LoaderCircle size={18} className="animate-spin" aria-hidden="true" />{t("inp.recognising")}</p>}
      {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
      {state === "ready" && (
        <label className="campus-field"><span>{t("inp.heard")}</span>
          <textarea value={text} maxLength={2000} rows={3} onChange={(e) => setText(e.target.value)} />
        </label>
      )}
      <p id={noteId}>{NOTE}</p>
      {state === "ready" && (
        <div className="ask-tool-foot">
          <button type="button" className="fluent-btn-secondary" onClick={() => { setText(""); setState("idle"); }}>{t("inp.discard")}</button>
          <button type="button" className="fluent-btn-primary" disabled={!text.trim()}
            onClick={() => { onSend(text.trim()); setText(""); setState("idle"); }}>{t("inp.send")}</button>
        </div>
      )}
      {error && state === "idle" && <div className="ask-tool-foot"><button type="button" className="fluent-btn-secondary" onClick={() => setError(null)}>{t("inp.dismiss")}</button></div>}
    </section>
  );
  return <>{trigger}{!open && <p id={noteId} className="sr-only">{NOTE}</p>}{card && (compact && panelHost ? createPortal(card, panelHost) : card)}</>;
}
