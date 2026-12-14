import React, { useState } from "react";
import { useT } from "@/lib/i18n";
import { ThumbsUp, ThumbsDown } from "lucide-react";

export type FeedbackRating = "helpful" | "not_helpful";

export interface AnswerFeedbackProps {
  answerId: string;
  onFeedbackSubmit?: (answerId: string, rating: FeedbackRating, comment?: string) => Promise<void> | void;
}

const REASON_KEYS = ["c3AnswerFeedback.r1", "c3AnswerFeedback.r2", "c3AnswerFeedback.r3", "c3AnswerFeedback.r4"] as const;

export function AnswerFeedback({ answerId, onFeedbackSubmit }: AnswerFeedbackProps) {
  const t = useT();
  const [selectedRating, setSelectedRating] = useState<FeedbackRating | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // "Chưa hữu ích" first asks why (optional), so the thanks is not the end of what the student wanted to say.
  const [askingWhy, setAskingWhy] = useState(false);
  const [reason, setReason] = useState("");
  const [detail, setDetail] = useState("");

  const handleVote = async (rating: FeedbackRating, comment?: string) => {
    setSelectedRating(rating);
    setIsSubmitting(true);
    setErrorMessage(null);
    try {
      if (onFeedbackSubmit) {
        await onFeedbackSubmit(answerId, rating, comment);
      }
      setSubmitted(true); setAskingWhy(false);
    } catch {
      setErrorMessage(t("c3AnswerFeedback.1"));
    } finally {
      setIsSubmitting(false);
    }
  };

  if (submitted) {
    return (
      <div
        aria-live="polite"
        className="text-xs text-emerald-600 dark:text-emerald-400 py-1 font-medium"
      >
        {t("c3AnswerFeedback.2")}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1 mt-2">
      <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <span>{t("c3AnswerFeedback.3")}</span>
        <button
          type="button"
          onClick={() => handleVote("helpful")}
          disabled={isSubmitting}
          aria-label={t("c3AnswerFeedback.4")}
          aria-pressed={selectedRating === "helpful"}
          className={`min-h-[36px] px-3.5 py-1.5 text-xs font-medium rounded-full inline-flex items-center gap-1.5 transition-colors cursor-pointer border ${
            selectedRating === "helpful"
              ? "border-blue-300 dark:border-blue-700 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 shadow-none"
              : "border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700 shadow-xs"
          } ${isSubmitting ? "cursor-not-allowed opacity-60" : ""}`}
        >
          <ThumbsUp className="w-3.5 h-3.5" />
          <span>{t("c3AnswerFeedback.4")}</span>
        </button>
        <button
          type="button"
          onClick={() => { setSelectedRating("not_helpful"); setAskingWhy(true); setErrorMessage(null); }}
          disabled={isSubmitting}
          aria-label={t("c3AnswerFeedback.5")}
          aria-pressed={selectedRating === "not_helpful"}
          className={`min-h-[36px] px-3.5 py-1.5 text-xs font-medium rounded-full inline-flex items-center gap-1.5 transition-colors cursor-pointer border ${
            selectedRating === "not_helpful"
              ? "border-rose-300 dark:border-rose-700 bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 shadow-none"
              : "border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700 shadow-xs"
          } ${isSubmitting ? "cursor-not-allowed opacity-60" : ""}`}
        >
          <ThumbsDown className="w-3.5 h-3.5" />
          <span>{t("c3AnswerFeedback.5")}</span>
        </button>
      </div>

      {askingWhy && (
        <fieldset className="mt-1 space-y-2 rounded-xl border border-[var(--border-color)] p-3 text-xs" disabled={isSubmitting}>
          <legend className="px-1 font-medium">{t("c3AnswerFeedback.why")}</legend>
          <div className="flex flex-wrap gap-1.5">
            {REASON_KEYS.map(key => (
              <button key={key} type="button" aria-pressed={reason === t(key)} onClick={() => setReason(reason === t(key) ? "" : t(key))}
                className={`rounded-full border px-3 py-1 ${reason === t(key) ? "border-rose-300 bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300" : "border-[var(--border-color)]"}`}>
                {t(key)}
              </button>
            ))}
          </div>
          <label className="block">{t("c3AnswerFeedback.detail")}
            <textarea className="fluent-input mt-1 w-full text-xs" rows={2} maxLength={500} value={detail} onChange={e => setDetail(e.target.value)} />
          </label>
          <div className="flex gap-2">
            <button type="button" className="fluent-btn-primary text-xs" onClick={() => {
              const comment = [reason, detail.trim()].filter(Boolean).join(" — ");
              void handleVote("not_helpful", comment || undefined);
            }}>{t("c3AnswerFeedback.send")}</button>
            <button type="button" className="fluent-btn-secondary text-xs" onClick={() => void handleVote("not_helpful")}>{t("c3AnswerFeedback.skip")}</button>
          </div>
        </fieldset>
      )}

      {errorMessage && (
        <div
          role="alert"
          className="flex items-center gap-2 text-xs text-rose-600 dark:text-rose-400 mt-1"
        >
          <span>{errorMessage}</span>
          {selectedRating && (
            <button
              type="button"
              onClick={() => handleVote(selectedRating, [reason, detail.trim()].filter(Boolean).join(" — ") || undefined)}
              className="text-xs underline bg-transparent border-0 text-rose-600 dark:text-rose-400 cursor-pointer px-1 py-0.5 font-medium hover:text-rose-700 dark:hover:text-rose-300"
            >
              {t("c3AnswerFeedback.6")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
