"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { Mic, Square } from "lucide-react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { INPUT_TOOL_BUTTON, INPUT_TOOL_FIELD, INPUT_TOOL_PANEL, INPUT_TOOL_PRIMARY } from "./styles";

export const MAX_SECONDS = 60;
const NOTE = "Âm thanh chỉ được nhận dạng trên máy chủ của trường và không được lưu.";
// Measured on the D6b set (evals/results/asr-20261126): WebM/Opus at 32 kbit/s keeps the word error rate under 20 %.
export const AUDIO_BITS_PER_SECOND = 32000;

export interface VoiceResult { text: string; segments: { start: number; end: number; text: string }[]; language: string; duration_s: number }

export async function transcribe(audio: Blob): Promise<VoiceResult> {
  const form = new FormData();
  form.append("audio", audio, audio.type.includes("ogg") ? "voice.ogg" : "voice.webm");
  const response = await fetch(`${CAMPUS_API_BASE_URL.replace(/\/$/, "")}/v1/input/voice:transcribe`, { method: "POST", body: form, credentials: "include" });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Không nhận dạng được giọng nói.");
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
export function VoiceInput({ onSend, recorder: makeRecorder = microphoneRecorder, recognize = transcribe }: {
  onSend: (message: string) => void; recorder?: () => Recorder; recognize?: (audio: Blob) => Promise<VoiceResult>;
}) {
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
      setError("Không mở được micro. Hãy cho phép trình duyệt dùng micro rồi thử lại.");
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
        setError("Không nghe thấy lời nói. Hãy nói gần micro hơn rồi thử lại.");
        setState("idle");
        return;
      }
      setText(result.text); setState("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không nhận dạng được giọng nói.");
      setState("idle");
    }
  }

  const open = state !== "idle" || Boolean(error);
  return (
    <section aria-label="Hỏi bằng giọng nói" className={open ? "w-full space-y-2" : undefined}>
      {state !== "recording"
        ? <button type="button" className={INPUT_TOOL_BUTTON} disabled={state === "working"} onClick={() => void start()}
            aria-describedby={noteId} title={NOTE}><Mic className="h-3.5 w-3.5" aria-hidden="true" />Ghi âm câu hỏi</button>
        : <button type="button" className={`${INPUT_TOOL_BUTTON} border-red-300 text-red-700 dark:border-red-800 dark:text-red-300`}
            onClick={() => void stop()}><Square className="h-3 w-3 fill-current" aria-hidden="true" />Dừng ghi ({seconds}/{MAX_SECONDS} giây)</button>}
      {/* Said before the microphone opens (screen readers through aria-describedby, sighted users on hover); shown in full while recording. */}
      <p id={noteId} className={open ? "text-xs text-slate-500 dark:text-slate-400" : "sr-only"}>{NOTE}</p>
      {state === "working" && <p role="status" className="text-xs text-slate-500 dark:text-slate-400">Đang nhận dạng giọng nói…</p>}
      {error && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{error}</p>}
      {state === "ready" && (
        <div className={INPUT_TOOL_PANEL}>
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-300">Câu hỏi nghe được (bạn có thể sửa)
            <textarea className={INPUT_TOOL_FIELD} value={text} maxLength={2000} rows={3} onChange={(e) => setText(e.target.value)} />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className={INPUT_TOOL_BUTTON} onClick={() => { setText(""); setState("idle"); }}>Bỏ</button>
            <button type="button" className={INPUT_TOOL_PRIMARY} disabled={!text.trim()}
              onClick={() => { onSend(text.trim()); setText(""); setState("idle"); }}>Gửi</button>
          </div>
        </div>
      )}
    </section>
  );
}
