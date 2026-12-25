"use client";

// Pieces every training office screen uses: the rule findings, the preview -> confirm write flow, the simulated-data
// note and the plain loading / empty / error / forbidden states.
import React, { useCallback, useState, type ReactNode } from "react";
import { AlertTriangle, Ban, Inbox, Info } from "lucide-react";
import { AsyncState } from "@/components/AsyncState";
import { say } from "@/lib/api/page-language";
import { useConfirm, type ConfirmOptions } from "@/components/shared/ConfirmProvider";
import { keepFocus, placeOf } from "@/components/shared/focus";
import {
  TrainingApiError, findingLabel, hasBasis, hasBlock, isForbidden, newIdempotencyKey, trainingErrorMessage,
  type OutboxResult, type SyncState, type TrainingFinding, type WriteAction,
} from "@/lib/training-api";

export function SimulatedNote() {
  return (
    <p className="campus-data-note" data-testid="simulated-note">
      <Info size={16} aria-hidden="true" />
      Dữ liệu mô phỏng để chạy thử, không phải dữ liệu thật của HUCE.
    </p>
  );
}

interface FindingGroup { finding: TrainingFinding; count: number; weeks: number[]; days: string[]; people: string[] }

const STAMP = /\d{2}:\d{2} \d{2}\/\d{2}\/\d{4}/;
const DATE = /\d{2}\/\d{2}(?:\/\d{4})?/g;
/** The office reads whose registration a finding is about ("Sinh viên SV01: tổng 3 tín chỉ …"). */
const PERSON = /^Sinh viên (\S+): (.+)$/;

/**
 * One line per code + level + what it is about: the same clash in fifteen weeks is one finding with the weeks or days listed.
 * Without a ref the message with its numbers blanked stands in, so two different rooms never merge.
 */
export function groupFindings(findings: TrainingFinding[]): FindingGroup[] {
  const groups = new Map<string, FindingGroup>();
  for (const finding of findings) {
    const person = PERSON.exec(finding.message);
    // A message that names the date of each occurrence ("… NN1 02/08 (06:30 02/08/2039) và …") is the same finding on
    // another day once its dates are blanked; the per-occurrence ref would keep every week apart.
    const dated = STAMP.test(finding.message);
    const what = person ? person[2] : dated ? finding.message.replace(DATE, "#") : finding.ref ?? finding.message.replace(/\d+/g, "#");
    const key = `${finding.code}|${finding.level}|${what}`;
    const week = /tuần\s+(\d+)/i.exec(finding.message);
    const day = dated ? /\d{2}\/\d{2}/.exec(STAMP.exec(finding.message)?.[0].slice(6) ?? "") : null;
    const group = groups.get(key) ?? { finding, count: 0, weeks: [], days: [], people: [] };
    group.count += 1;
    if (week && !group.weeks.includes(Number(week[1]))) group.weeks.push(Number(week[1]));
    if (person && !group.people.includes(person[1])) group.people.push(person[1]);
    if (day && !group.days.includes(day[0])) group.days.push(day[0]);
    groups.set(key, group);
  }
  return [...groups.values()].map(group => ({ ...group, weeks: [...group.weeks].sort((a, b) => a - b) }));
}

/** "3 sinh viên (SV01, SV02, SV03): tổng 3 tín chỉ …": the same words about several people are one line. */
function wording({ finding, people }: FindingGroup): string {
  if (people.length < 2) return finding.message;
  const names = people.slice(0, 3).join(", ") + (people.length > 3 ? ", …" : "");
  return `${people.length} sinh viên (${names}): ${PERSON.exec(finding.message)?.[2] ?? finding.message}`;
}

function occurrences({ count, weeks, days }: FindingGroup): string {
  if (weeks.length > 1) return `${weeks.length} tuần: ${weeks.join(", ")}`;
  if (days.length > 1) return `${count} lần: ${days.slice(0, 6).join(", ")}${days.length > 6 ? ", …" : ""}`;
  return `${count} lần`;
}

export function FindingList({ findings, title = "Kết quả kiểm theo quy chế", refused = false }: {
  findings: TrainingFinding[]; title?: string;
  /** The list stands right under a sentence saying that the write was refused. */
  refused?: boolean;
}) {
  if (!findings.length) return null;
  // Under that sentence, when every line is a reason, a heading and "Phải sửa" on each line say nothing more.
  const reasonsOnly = refused && findings.every(f => f.level === "BLOCK");
  const ordered = groupFindings(findings).sort((a, b) => (a.finding.level === b.finding.level ? 0 : a.finding.level === "BLOCK" ? -1 : 1));
  return (
    <section aria-label={title} className="findings">
      {!reasonsOnly && <h3>{title}</h3>}
      <ul>
        {ordered.map((group, index) => {
          const { finding: f, count, people } = group;
          const Mark = f.level === "BLOCK" ? Ban : AlertTriangle;
          return (
            <li key={`${f.code}-${f.ref ?? ""}-${index}`} data-level={f.level} data-code={f.code}>
              <Mark size={18} aria-hidden="true" />
              <div>
                <p><strong>{findingLabel(f.code)}</strong>{!reasonsOnly && <span>{f.level === "BLOCK" ? "Phải sửa" : "Nên xem lại"}</span>}</p>
                <p>{wording(group)}{count > Math.max(1, people.length) && <span data-testid="finding-count"> ({occurrences(group)})</span>}</p>
                {hasBasis(f.basis) && <small>Căn cứ: {f.basis}</small>}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/**
 * Sends a confirmation. The answer can be lost after the server has saved: asking once more with the same key brings that same
 * answer back (or does the work now), while starting again from a new preview would do it a second time. Null when it is still
 * not known whether anything was saved; `tell` then has said so.
 */
export async function confirmOnce<T>(send: (idempotencyKey: string) => Promise<T>, tell: (text: string) => void): Promise<T | null> {
  const key = newIdempotencyKey();
  const unknown = (caught: unknown) => caught instanceof TrainingApiError && caught.status === 0;
  try { return await send(key); } catch (caught) {
    if (!unknown(caught)) throw caught;
    tell(say("Mất kết nối. Đang kiểm tra kết quả…", "Connection lost. Checking what happened…"));
    try { return await send(key); } catch (again) {
      if (!unknown(again)) throw again;
      tell(say("Mất kết nối nên chưa rõ đã ghi hay chưa. Hãy tải lại trang để xem trước khi làm lại.",
        "The connection was lost, so it is not known whether this was saved. Reload the page to check before trying again."));
      return null;
    }
  }
}

export interface WriteCard extends Omit<ConfirmOptions, "description"> { description?: ReactNode }

/**
 * Runs one write: preview, then a confirm card that lists the effects and the warnings, then the confirmation with an
 * Idempotency-Key. A BLOCK finding stops before the card: the findings stay on screen and nothing is written.
 * Returns the API result, or null when nothing was written (refused, cancelled or failed).
 */
export function useTrainingWrite() {
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  const [findings, setFindings] = useState<TrainingFinding[]>([]);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async <T,>(action: WriteAction<T>, card: WriteCard): Promise<T | null> => {
    const started = placeOf(document.activeElement);
    setBusy(true); setError(null); setFindings([]);
    try {
      const preview = await action.preview();
      const found = preview.findings ?? [];
      setFindings(found);
      if (!preview.can_confirm || hasBlock(found)) {
        setError(found.length === 0 ? "Chưa thực hiện được. Hãy tải lại trang rồi thử lại." : found.every(f => f.level === "BLOCK")
          ? "Chưa thực hiện được vì còn vướng quy định dưới đây." : "Chưa thực hiện được vì còn vướng quy định. Hãy xử lý các mục “Phải sửa” rồi thử lại.");
        return null;
      }
      const warnings = found.filter(f => f.level === "WARN");
      const effects = Array.isArray(preview.effects) ? preview.effects : [];
      const ok = await confirm({
        ...card,
        description: <>
          {card.description}
          {effects.length > 0 && (
            <ul className="confirm-effects" data-testid="preview-effects">
              {effects.map((line, index) => <li key={index}>{line}</li>)}
            </ul>
          )}
          {warnings.length > 0 && (
            <div className="campus-alert" data-tone="warning"><div>
              <strong>{warnings.length === 1 ? "Lưu ý trước khi tiếp tục" : `${warnings.length} điều cần lưu ý trước khi tiếp tục`}</strong>
              <ul>{warnings.map((w, index) => <li key={index}>{findingLabel(w.code)}: {w.message}</li>)}</ul>
            </div></div>
          )}
        </>,
        details: card.details,
      });
      if (!ok) return null;
      const result = await confirmOnce(key => action.confirm(preview.preview_id, key), setError);
      setFindings([]);
      if (result !== null) setError(null);
      return result;
    } catch (caught) {
      setError(trainingErrorMessage(caught));
      if (caught instanceof TrainingApiError && caught.findings.length) setFindings(caught.findings);
      return null;
    } finally {
      setBusy(false);
      keepFocus(started); // refused too: the button that started it was disabled meanwhile
    }
  }, [confirm]);

  const clear = useCallback(() => { setFindings([]); setError(null); }, []);
  return { run, busy, findings, error, clear };
}

/** The outcome area of a write: the error sentence and the findings. The button can be far down the page, so a new error comes into view. */
export function WriteOutcome({ error, findings }: { error: string | null; findings: TrainingFinding[] }) {
  const alert = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { if (error) alert.current?.scrollIntoView?.({ block: "nearest" }); }, [error, findings]);
  return (
    <>
      {error && <div ref={alert} role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
      <FindingList findings={findings} refused={!!error} />
    </>
  );
}

export function Loading({ label = "Đang tải…" }: { label?: string }) {
  return <AsyncState status="loading" loadingMessage={label} />;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="campus-empty-state" data-testid="empty"><Inbox aria-hidden="true" /><p>{children}</p></div>;
}

export function LoadError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <AsyncState status="error" errorMessage={message} onRetry={onRetry} autoFocusRetry={false} />;
}

export { Forbidden } from "@/components/Forbidden";

/** Loads once per change of `key` (null = wait); `reload()` asks again. 401/403 set `forbidden` instead of an error. */
export function useLoad<R>(key: string | null, load: () => Promise<R>) {
  const [state, setState] = useState<{ data: R | null; error: string | null; forbidden: boolean; loading: boolean }>(
    { data: null, error: null, forbidden: false, loading: key !== null });
  const [tick, setTick] = useState(0);
  const loader = React.useRef(load);
  loader.current = load;
  const loaded = React.useRef(key);
  React.useEffect(() => {
    if (key === null) return;
    let active = true;
    // Rows of the term or year shown before must not stand under the new heading; asking again for the same one keeps them.
    const same = loaded.current === key;
    loaded.current = key;
    setState(previous => ({ ...previous, data: same ? previous.data : null, loading: true, error: null }));
    loader.current()
      .then(data => { if (active) setState({ data, error: null, forbidden: false, loading: false }); })
      .catch(caught => {
        if (!active) return;
        const forbidden = isForbidden(caught);
        setState({ data: null, error: forbidden ? null : trainingErrorMessage(caught, "Không tải được dữ liệu."), forbidden, loading: false });
      });
    return () => { active = false; };
  }, [key, tick]);
  const reload = useCallback(() => setTick(n => n + 1), []);
  return { ...state, reload };
}

/** A decision note or a reason: at least 8 characters (service NOTE_MIN). */
export const NOTE_MIN = 8;

/** Comma or space separated course codes, upper-cased, without repeats. */
export function codes(text: string): string[] {
  return Array.from(new Set(text.split(/[\s,;]+/).map(s => s.trim().toUpperCase()).filter(Boolean)));
}

/** "IT3090-66IT1" says the course already; a code that does not ("01") gets it in front. */
export function sectionName(section: { course_code: string; section_code: string }): string {
  return section.section_code.includes(section.course_code) ? section.section_code : `${section.course_code} ${section.section_code}`;
}

/** "Học kỳ 1 năm học 2026–2027" next to the year it belongs to is just "Học kỳ 1". */
export const shortTerm = (name: string) => name.replace(/\s*năm học.*$/i, "") || name;

/** What an edit form changed: only those boxes are sent, so the confirmation and the log name them and nothing else. */
export function changedOnly<T extends object>(before: T, after: T): Partial<T> {
  return Object.fromEntries(Object.entries(after).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(before[key as keyof T]))) as Partial<T>;
}

/** Week numbers the short way: 1, 2, 3, 5 -> "1–3, 5". */
export function weekRanges(weeks: number[]): string {
  const out: string[] = [];
  const sorted = [...weeks].sort((a, b) => a - b);
  for (let i = 0; i < sorted.length; i++) {
    let end = i;
    while (sorted[end + 1] === sorted[end] + 1) end++;
    out.push(end === i ? `${sorted[i]}` : `${sorted[i]}–${sorted[end]}`);
    i = end;
  }
  return out.join(", ");
}

const SYNC_LABEL: Record<string, string> = { MATERIALIZE: "lịch học, lịch dạy", LEARNING_SYNC: "lớp trong Học liệu", NOTIFY: "thông báo" };

/** What the finalized timetable still has to send out, in one sentence. */
export function syncText(sync: SyncState): string {
  if (sync.total === 0) return "Mọi thay đổi đã đến lịch cá nhân và Học liệu.";
  return `Còn ${sync.total} việc đang chờ gửi: ${Object.entries(sync.pending).map(([kind, n]) => `${n} ${SYNC_LABEL[kind] ?? "việc khác"}`).join(", ")}.`;
}

/** What the outbox did right after a finalization or a change (`what` = "Đã chốt danh sách lớp"): counts, or that the background job sends it. */
export function OutboxNote({ outbox, what }: { outbox: OutboxResult; what: string }) {
  const { materialized = 0, notified = 0, retry = 0, deferred } = outbox;
  return (
    <div role="status" data-testid="outbox-result" className="campus-alert" data-tone={retry > 0 ? "warning" : "success"}>
      <p>{what}. {deferred
        ? "Lịch và thông báo đang được gửi ở nền; phần nào lỗi hệ thống tự gửi lại."
        : `Đã cập nhật ${materialized} lịch và gửi ${notified} thông báo.${retry > 0 ? ` ${retry} việc chưa gửi được, hệ thống sẽ tự thử lại.` : ""}`}</p>
    </div>
  );
}
