"use client";

import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/client";
import React, { useRef, useState } from "react";
import { Camera } from "lucide-react";
import { CAMPUS_API_BASE_URL } from "../../lib/api/base-url";
import { useT } from "@/lib/i18n";
import { createPortal } from "react-dom";
import { INPUT_TOOL_BUTTON, INPUT_TOOL_FIELD, INPUT_TOOL_ICON, INPUT_TOOL_PANEL, INPUT_TOOL_PRIMARY } from "./styles";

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
  if (!response.ok) throw new Error(response.status === 401 ? SESSION_EXPIRED_MESSAGE : body.detail || "Không đọc được ảnh.");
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
      const read = await recognize(await convert(file));
      setResult(read); setText(read.text);
    } catch (e) { setError(e instanceof Error ? e.message : t("inp.imageError")); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };

  const open = busy || Boolean(error) || Boolean(result);
  // The native file control stays in the page for keyboard and screen readers but is drawn as a small button or an icon.
  const trigger = (
    <label className={compact ? INPUT_TOOL_ICON : `${INPUT_TOOL_BUTTON} cursor-pointer focus-within:ring-2 focus-within:ring-blue-500`}
      title={compact ? t("inp.pick") : undefined}>
      <Camera className={compact ? "h-[18px] w-[18px]" : "h-3.5 w-3.5"} aria-hidden="true" />
      <span className={compact ? "sr-only" : undefined}>{t("inp.pick")}</span>
      <input ref={input} type="file" accept="image/*" capture="environment" className="sr-only" disabled={busy}
        onChange={e => void pick(e.target.files?.[0])} />
    </label>
  );
  const details = (
    <>
      {busy && <p role="status" className="text-xs text-slate-500 dark:text-slate-400">{t("inp.reading")}</p>}
      {error && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{error}</p>}
      {result && (
        <div className={INPUT_TOOL_PANEL}>
          {result.warnings.includes("LOW_CONFIDENCE") && <p role="status" className="text-xs text-amber-700 dark:text-amber-400">{t("inp.lowConfidence")}</p>}
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-300">{t("inp.readText")}
            <textarea className={INPUT_TOOL_FIELD} value={text} maxLength={MAX_TEXT} rows={5} onChange={e => setText(e.target.value)} />
          </label>
          <label className="block text-xs font-medium text-slate-600 dark:text-slate-300">{t("inp.yourQuestion")}
            <input className={INPUT_TOOL_FIELD} type="text" value={question} onChange={e => setQuestion(e.target.value)} />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" className={INPUT_TOOL_BUTTON} onClick={() => { setResult(null); setText(""); setQuestion(""); }}>{t("inp.dropImage")}</button>
            <button type="button" className={INPUT_TOOL_PRIMARY} disabled={!question.trim()}
              onClick={() => { onSend(composeMessage(question, text)); setResult(null); setText(""); setQuestion(""); }}>{t("inp.send")}</button>
          </div>
        </div>
      )}
    </>
  );
  if (compact) {
    const card = open && <section aria-label={t("inp.imageLabel")} className="campus-input-panel w-full space-y-2">{details}</section>;
    return <>{trigger}{card && (panelHost ? createPortal(card, panelHost) : card)}</>;
  }
  return (
    <section aria-label={t("inp.imageLabel")} className={open ? "w-full space-y-2" : undefined}>
      {trigger}
      {details}
    </section>
  );
}
