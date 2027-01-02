"use client";

// Pieces the class, grade and student record screens share: the preview -> confirm write with what went wrong beside it, the
// numbers as people read them, how much a student was away and the note that the data is simulated.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Ban, Download, Info } from "lucide-react";
import { beyondTitle, useConfirm } from "@/components/shared/ConfirmProvider";
import { focusBack, focusLost, keepFocus, placeOf, type Place } from "@/components/shared/focus";
import { useLanguage, useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import { saveFile, type Absence, type AttendanceState, type OwnState, type RecordAction, type RecordProblem, type Term } from "@/lib/records-api";
import { serverText } from "@/lib/server-text";
import { termName, trainingErrorMessage } from "@/lib/training-api";
import { clock, clockRange, dayName, type Translate } from "@/lib/vn-date";
import { searchKey } from "@/features/knowledge/platform-model";
import type { WriteCard } from "@/features/training/shared";
import { confirmOnce } from "@/lib/one-key";

export { KeepTyped, useUnsaved } from "@/components/shared/unsaved";
export { Empty, Forbidden, Loading, LoadError, NOTE_MIN, useLoad } from "@/features/training/shared";
export const REASON_MAX = 500;

/** For a row of parts that scrolls sideways on a phone: the open one is brought into view. */
export function useOpenPart(open: string, ready: unknown = true) {
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const part = bar.current?.querySelector<HTMLElement>("[aria-current=page]");
    if (part && bar.current) bar.current.scrollLeft = part.offsetLeft - bar.current.clientWidth / 2 + part.offsetWidth / 2;
  }, [open, ready]);
  return bar;
}

export function RecordsNote() {
  const t = useT();
  return <p className="campus-data-note" data-testid="simulated-note"><Info size={16} aria-hidden="true" />{t("rec.simulated")}</p>;
}

export interface RecordWrite {
  /** The API's answer, or null when nothing was written (refused, taken back or failed). */
  run: <T>(action: RecordAction<T>, card: WriteCard) => Promise<T | null>;
  busy: boolean; error: string | null; problems: RecordProblem[]; clear: () => void;
}

/** One write: the preview, a card with what will happen and what to look at, then the confirmation. Problems stop it before the card. */
export function useRecordWrite(): RecordWrite {
  const confirm = useConfirm();
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<RecordProblem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const started = useRef<Place | null>(null);
  const [ended, setEnded] = useState(0);

  // After the render that enables the buttons again: the control that started the write was disabled until now.
  useEffect(() => {
    const place = started.current;
    if (place && (focusLost() || document.activeElement!.contains(place.element))) focusBack(place);
  }, [ended]);

  const run = useCallback(async <T,>(action: RecordAction<T>, card: WriteCard): Promise<T | null> => {
    started.current = placeOf(document.activeElement);
    setBusy(true); setError(null); setProblems([]);
    try {
      const preview = await action.preview();
      const id = preview.preview_id, effects = beyondTitle(card.title, preview.effects);
      if (!preview.can_confirm || !id) {
        setProblems(preview.problems);
        setError(t(preview.problems.length ? "rec.refused" : "rec.refusedPlain"));
        return null;
      }
      const ok = await confirm({
        cancelLabel: t("rec.back"), ...card,
        description: <>
          {card.description}
          {effects.length > 0 && <ul className="confirm-effects" data-testid="preview-effects">{effects.map((line, index) => <li key={index}>{serverText(line)}</li>)}</ul>}
          {preview.warnings.length > 0 && (
            <div className="campus-alert" data-tone="warning"><div>
              <strong>{t("rec.look")}</strong>
              <ul>{preview.warnings.slice(0, 8).map((line, index) => <li key={index}>{serverText(line)}</li>)}</ul>
              {preview.warnings.length > 8 && <p>{t("rec.moreLines", { n: preview.warnings.length - 8 })}</p>}
            </div></div>
          )}
        </>,
      });
      if (!ok) return null;
      const result = await confirmOnce(key => action.confirm(id, key), setError);
      if (result !== null) { setError(null); keepFocus(started.current); }
      return result;
    } catch (caught) {
      setError(trainingErrorMessage(caught));
      return null;
    } finally {
      setBusy(false);
      setEnded(n => n + 1);
    }
  }, [confirm, t]);

  const clear = useCallback(() => { setProblems([]); setError(null); }, []);
  return { run, busy, error, problems, clear };
}

/** What stopped a write, next to its button. */
export function RecordOutcome({ write }: { write: Pick<RecordWrite, "error" | "problems"> }) {
  const alert = React.useRef<HTMLDivElement>(null);
  const t = useT();
  const { error, problems } = write;
  useEffect(() => { if (error) alert.current?.scrollIntoView?.({ block: "nearest" }); }, [error, problems]);
  if (!error) return null;
  return (
    <div ref={alert} role="alert" className="campus-alert" data-tone="danger"><div>
      <p>{error}</p>
      {problems.length > 0 && <ul className="rec-problems">{problems.slice(0, 20).map((p, index) => <li key={index}><Ban size={16} aria-hidden="true" />{p.message}</li>)}</ul>}
      {problems.length > 20 && <p>{t("rec.moreLines", { n: problems.length - 20 })}</p>}
    </div></div>
  );
}

/** A file from the server; the button says when it could not be made. */
export function SaveFileButton({ path, children, plain }: { path: string; children: React.ReactNode; plain?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    setBusy(true); setError("");
    try { await saveFile(path); } catch (caught) { setError(trainingErrorMessage(caught)); } finally { setBusy(false); }
  };
  return (
    <span className="rec-save">
      <button type="button" className={plain ? "campus-text-button" : "fluent-btn-secondary"} disabled={busy} onClick={() => void save()}><Download size={18} aria-hidden="true" />{children}</button>
      {error && <span role="alert" className="campus-field-error">{error}</span>}
    </span>
  );
}

// ------------------------------------------------------------------------------------------------------ numbers and days
/** Tenths as a mark: 85 -> "8,5" ("8.5" in English); nothing yet -> "–". */
export function markText(tenths: number | null | undefined, language = "vi"): string {
  return tenths === null || tenths === undefined ? "–" : `${Math.floor(tenths / 10)}${language === "en" ? "." : ","}${tenths % 10}`;
}
/** Hundredths as a 4-point average: 305 -> "3,05". */
export const averageText = (value: number | null | undefined, language = "vi") =>
  value === null || value === undefined ? "–" : `${Math.floor(value / 100)}${language === "en" ? "." : ","}${String(value % 100).padStart(2, "0")}`;
export function useNumbers() {
  const { language } = useLanguage();
  // 6,6 but 0 and 20: a share of the time is not a mark, so no trailing nought.
  return { mark: (value: number | null | undefined) => markText(value, language), share: (tenths: number) => markText(tenths, language).replace(/[.,]0$/, ""), average: (value: number | null | undefined) => averageText(value, language) };
}

export const sessionDay = (s: { starts_at: string }, t: Translate) => dayName(s.starts_at, t);
export const sessionTime = (s: { starts_at: string; ends_at: string }) => clockRange(clock(s.starts_at), clock(s.ends_at));
export const sessionText = (s: { starts_at: string; ends_at: string }, t: Translate) => `${sessionDay(s, t)}, ${sessionTime(s)}`;

/** One word per state, for the narrow buttons and the cells of the term table. */
export const STATES: AttendanceState[] = ["PRESENT", "LATE", "EXCUSED", "UNEXCUSED"];
export const STATE_KEY: Record<OwnState, MessageKey> = {
  PRESENT: "att.present", LATE: "att.late", EXCUSED: "att.excused", UNEXCUSED: "att.unexcused",
  CANCELLED: "att.cancelled", NOT_IN_CLASS: "att.notIn", UPCOMING: "att.upcoming", NO_DATA: "att.noData",
};
export const STATE_TONE: Record<OwnState, string | undefined> = {
  PRESENT: "success", LATE: "warning", EXCUSED: "info", UNEXCUSED: "danger", CANCELLED: undefined, NOT_IN_CLASS: undefined, UPCOMING: undefined, NO_DATA: undefined,
};

/** The unexcused share as the regulation counts it, in words once it matters. The number is never the only sign. */
export function AbsencePill({ absence }: { absence: Absence | null | undefined }) {
  const t = useT();
  const { share } = useNumbers();
  if (!absence) return null;
  if (absence.level === 0) return absence.missed_minutes > 0 ? <span className="rec-share">{t("att.share", { pct: share(absence.percent_x10) })}</span> : null;
  const tone = absence.level === 3 ? "danger" : "warning";
  return <span className="campus-pill" data-tone={tone}>{t(absence.level === 3 ? "att.over" : "att.near", { pct: share(absence.percent_x10) })}</span>;
}

/** Labelled facts about one thing. */
/** `numbers`: the values are counts, read down the right edge. */
export function Facts({ items, numbers, wide }: { items: { label: string; value: React.ReactNode; tone?: "danger" }[]; numbers?: boolean; /** Two columns where the card is as wide as the page. */ wide?: boolean }) {
  return <dl className="campus-facts" data-numbers={numbers || undefined} data-wide={wide || undefined}>{items.map(item => <div key={item.label} data-tone={item.tone}><dt>{item.label}</dt><dd>{typeof item.value === "string" ? <Address text={item.value} /> : item.value}</dd></div>)}</dl>;
}

/** An e-mail address that needs two lines breaks before its @, not one letter before its end. */
export function Address({ text }: { text: string }) {
  const at = /^\S+@\S+$/.test(text) ? text.indexOf("@") : -1;
  return at > 0 ? <>{text.slice(0, at)}<wbr />{text.slice(at)}</> : <>{text}</>;
}

export function TermSelect({ terms, value, onChange, autoFocus }: { terms: Term[]; value: string; onChange: (id: string) => void; autoFocus?: boolean }) {
  const t = useT();
  if (terms.length < 2) return null;
  return (
    <label className="campus-field rec-term"><span>{t("cls.term")}</span>
      <select value={value} autoFocus={autoFocus} onChange={event => onChange(event.target.value)}>{terms.map(term => <option key={term.id} value={term.id}>{termName(term)}</option>)}</select>
    </label>
  );
}

/** Words typed into a search box against a name and a code, without accents. */
export const matches = (words: string, ...fields: (string | null | undefined)[]) => {
  const asked = searchKey(words.trim());
  return !asked || fields.some(field => field && searchKey(field).includes(asked));
};
