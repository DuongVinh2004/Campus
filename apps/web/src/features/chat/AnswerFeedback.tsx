import React, { useState } from "react";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/chat";
import { Check, ThumbsDown, ThumbsUp } from "lucide-react";

export type FeedbackRating = "helpful" | "not_helpful";

export interface AnswerFeedbackProps {
  answerId: string;
  /** The reader's stored rating of this answer: shown again after the page is reloaded. */
  rated?: FeedbackRating;
  onFeedbackSubmit?: (answerId: string, rating: FeedbackRating, comment?: string) => Promise<void> | void;
}

const REASON_KEYS = ["c3AnswerFeedback.r1", "c3AnswerFeedback.r2", "c3AnswerFeedback.r3", "c3AnswerFeedback.r4"] as const;

export function AnswerFeedback({ answerId, rated, onFeedbackSubmit }: AnswerFeedbackProps) {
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

  if (submitted) return <p aria-live="polite" className="chat-thanks"><Check size={18} aria-hidden="true" />{t("c3AnswerFeedback.2")}</p>;

  const shown = selectedRating ?? rated ?? null;
  const comment = [reason, detail.trim()].filter(Boolean).join(" — ") || undefined;
  return (
    // `contents`: the two thumbs sit in the answer's action row; the reason form and errors wrap to a line of their own.
    <div className="contents">
      <div role="group" aria-label={t("c3AnswerFeedback.3")} className="chat-rate">
        <button type="button" className="chat-act" onClick={() => void handleVote("helpful")} disabled={isSubmitting}
          aria-label={t("c3AnswerFeedback.4")} aria-pressed={shown === "helpful"} title={t("c3AnswerFeedback.4")}><ThumbsUp size={18} aria-hidden="true" /></button>
        <button type="button" className="chat-act" onClick={() => { setSelectedRating("not_helpful"); setAskingWhy(true); setErrorMessage(null); }} disabled={isSubmitting}
          aria-label={t("c3AnswerFeedback.5")} aria-pressed={shown === "not_helpful"} title={t("c3AnswerFeedback.5")}><ThumbsDown size={18} aria-hidden="true" /></button>
      </div>

      {askingWhy && (
        <fieldset className="chat-why" disabled={isSubmitting}>
          <legend>{t("c3AnswerFeedback.why")}</legend>
          <div className="chat-why-reasons">
            {REASON_KEYS.map(key => (
              <button key={key} type="button" aria-pressed={reason === t(key)} onClick={() => setReason(reason === t(key) ? "" : t(key))}>{t(key)}</button>
            ))}
          </div>
          <label className="campus-field"><span>{t("c3AnswerFeedback.detail")}</span>
            <textarea rows={2} maxLength={500} value={detail} onChange={e => setDetail(e.target.value)} />
          </label>
          <div className="chat-why-foot">
            <button type="button" className="fluent-btn-primary" onClick={() => void handleVote("not_helpful", comment)}>{t("c3AnswerFeedback.send")}</button>
            <button type="button" className="campus-text-button" onClick={() => void handleVote("not_helpful")}>{t("c3AnswerFeedback.skip")}</button>
          </div>
        </fieldset>
      )}

      {errorMessage && <p role="alert" className="chat-note" data-tone="danger">{errorMessage}
        {selectedRating && <button type="button" className="campus-text-button" onClick={() => void handleVote(selectedRating, comment)}>{t("c3AnswerFeedback.6")}</button>}
      </p>}
    </div>
  );
}
