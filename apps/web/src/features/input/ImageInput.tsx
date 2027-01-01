"use client";

import { sessionExpiredMessage } from "@/lib/api/session-message";
import React, { useRef, useState } from "react";
import { Camera, LoaderCircle } from "lucide-react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { useT } from "@/lib/i18n";
import { createPortal } from "react-dom";

export const MAX_SIDE = 2000;
export const MAX_TEXT = 2000;

export interface OcrLine { text: string; confidence: number; bbox: number[] }
export interface OcrResult { text: string; lines: OcrLine[]; mean_confidence: number; warnings: string[] }

/** Target size that keeps the long edge at or below MAX_SIDE. */
export function fitSize(width: number, height: number): { width: number; height: number } {
  const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/** Redraw to a fresh canvas and export PNG: drops EXIF and GPS before anything leaves the device. */
export async function imageToPng(file: Blob): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  const { width, height } = fitSize(bitmap.width, bitmap.height);
  const canvas = document.createElement("canvas");
  canvas.width = width; canvas.height = height;
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, width, height);
  return new Promise((resolve, reject) => canvas.toBlob(b => (b ? resolve(b) : reject(new Error("PNG_EXPORT_FAILED"))), "image/png"));
}

export async function ocrImage(png: Blob): Promise<OcrResult> {
  const form = new FormData();
  form.append("image", png, "image.png");
  const response = await fetch(`${CAMPUS_API_BASE_URL.replace(/\/$/, "")}/v1/input/image:ocr`, { method: "POST", body: form, credentials: "include" });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(response.status === 401 ? sessionExpiredMessage() : body.detail || "Không đọc được ảnh.");
  return body as OcrResult;
}

export function composeMessage(question: string, confirmedText: string): string {
  const text = confirmedText.trim().slice(0, MAX_TEXT);
  return text ? `${question.trim()}\n\nNội dung từ ảnh (đã xác nhận):\n${text}` : question.trim();
}

/**
 * Ask with a photo: read its text, let the user correct it, then send. `compact` draws only a camera icon (inside the chat
 * composer); what follows the pick (status, error, the check card) then opens in `panelHost`, above the composer.
 */
export function ImageInput({ onSend, convert = imageToPng, recognize = ocrImage, compact = false, panelHost = null }: {
  onSend: (message: string) => void; convert?: (file: Blob) => Promise<Blob>; recognize?: (png: Blob) => Promise<OcrResult>;
  compact?: boolean; panelHost?: HTMLElement | null;
}) {
  const t = useT();
  const [result, setResult] = useState<OcrResult | null>(null);
  const [text, setText] = useState("");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const pick = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true); setError(null); setResult(null);
    try {
      // The browser explains a file it cannot decode in English and in its own words.
      const png = await convert(file).catch(() => { throw new Error(t("inp.imageError")); });
      const read = await recognize(png);
      setResult(read); setText(read.text);
    } catch (e) { setError(e instanceof Error ? e.message : t("inp.imageError")); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };

  const open = busy || Boolean(error) || Boolean(result);
  const close = () => { setResult(null); setText(""); setQuestion(""); };
  // The native file control stays in the page for keyboard and screen readers but is drawn as a small button or an icon.
  const trigger = (
    <label className={compact ? "campus-input-icon" : "fluent-btn-secondary"} title={compact ? t("inp.pick") : undefined}>
      <Camera size={compact ? 20 : 18} aria-hidden="true" />
      <span className={compact ? "sr-only" : undefined}>{t("inp.pick")}</span>
      <input ref={input} type="file" accept="image/*" capture="environment" className="sr-only" disabled={busy}
        onChange={e => void pick(e.target.files?.[0])} />
    </label>
  );
  const card = open && (
    <section aria-label={t("inp.imageLabel")} className="ask-tool">
      {busy && <p role="status"><LoaderCircle size={18} className="animate-spin" aria-hidden="true" />{t("inp.reading")}</p>}
      {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
      {result && (
        <>
          {result.warnings.includes("LOW_CONFIDENCE") && <div role="status" className="campus-alert" data-tone="warning"><p>{t("inp.lowConfidence")}</p></div>}
          <label className="campus-field"><span>{t("inp.readText")}</span>
            <textarea value={text} maxLength={MAX_TEXT} rows={5} onChange={e => setText(e.target.value)} />
          </label>
          <label className="campus-field"><span>{t("inp.yourQuestion")}</span>
            <input type="text" value={question} placeholder={t("inp.questionHint")} onChange={e => setQuestion(e.target.value)} aria-describedby={question.trim() ? undefined : "photo-question-need"} />
            {!question.trim() && <small id="photo-question-need">{t("inp.needQuestion")}</small>}
          </label>
          <div className="ask-tool-foot">
            <button type="button" className="fluent-btn-secondary" onClick={close}>{t("inp.dropImage")}</button>
            <button type="button" className="fluent-btn-primary" disabled={!question.trim()}
              onClick={() => { onSend(composeMessage(question, text)); close(); }}>{t("inp.send")}</button>
          </div>
        </>
      )}
      {error && !busy && <div className="ask-tool-foot"><button type="button" className="fluent-btn-secondary" onClick={() => setError(null)}>{t("inp.dismiss")}</button></div>}
    </section>
  );
  return <>{trigger}{card && (compact && panelHost ? createPortal(card, panelHost) : card)}</>;
}
