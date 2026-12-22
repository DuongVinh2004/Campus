"use client";

// Pieces every training office screen uses: the rule findings, the preview -> confirm write flow, the simulated-data
// note and the plain loading / empty / error / forbidden states.
import React, { useCallback, useState, type ReactNode } from "react";
import { AlertTriangle, Ban, Info } from "lucide-react";
import { useConfirm, type ConfirmOptions } from "@/components/shared/ConfirmProvider";
import {
  TrainingApiError, hasBlock, isForbidden, trainingErrorMessage,
  type OutboxResult, type TrainingFinding, type WriteAction,
} from "@/lib/training-api";

export function SimulatedNote() {
  return (
    <p className="campus-notice text-sm" data-testid="simulated-note">
      <Info size={14} aria-hidden="true" className="mr-1 inline" />
      Dữ liệu mô phỏng: kế hoạch năm học, lớp học phần, phân công, đăng ký và tài khoản ở đây là dữ liệu tạo cho demo, không phải dữ liệu thật của HUCE. Chương trình đào tạo nhập từ KHGD gốc thì ghi rõ văn bản và trang nguồn.
    </p>
  );
}

interface FindingGroup { finding: TrainingFinding; count: number; weeks: number[]; days: string[] }

const STAMP = /\d{2}:\d{2} \d{2}\/\d{2}\/\d{4}/;
const DATE = /\d{2}\/\d{2}(?:\/\d{4})?/g;

/**
 * One line per code + level + what it is about: the same clash in fifteen weeks is one finding with the weeks or days listed.
 * Without a ref the message with its numbers blanked stands in, so two different rooms never merge.
 */
export function groupFindings(findings: TrainingFinding[]): FindingGroup[] {
  const groups = new Map<string, FindingGroup>();
  for (const finding of findings) {
    // A message that names the date of each occurrence ("… NN1 02/08 (06:30 02/08/2039) và …") is the same finding on
    // another day once its dates are blanked; the per-occurrence ref would keep every week apart.
    const dated = STAMP.test(finding.message);
    const what = dated ? finding.message.replace(DATE, "#") : finding.ref ?? finding.message.replace(/\d+/g, "#");
    const key = `${finding.code}|${finding.level}|${what}`;
    const week = /tuần\s+(\d+)/i.exec(finding.message);
    const day = dated ? /\d{2}\/\d{2}/.exec(STAMP.exec(finding.message)?.[0].slice(6) ?? "") : null;
    const group = groups.get(key) ?? { finding, count: 0, weeks: [], days: [] };
    group.count += 1;
    if (week && !group.weeks.includes(Number(week[1]))) group.weeks.push(Number(week[1]));
    if (day && !group.days.includes(day[0])) group.days.push(day[0]);
    groups.set(key, group);
  }
  return [...groups.values()].map(group => ({ ...group, weeks: [...group.weeks].sort((a, b) => a - b) }));
}

function occurrences({ count, weeks, days }: FindingGroup): string {
  if (weeks.length > 1) return `${weeks.length} tuần: ${weeks.join(", ")}`;
  if (days.length > 1) return `${count} lần: ${days.slice(0, 6).join(", ")}${days.length > 6 ? ", …" : ""}`;
  return `${count} lần`;
}

const hasBasis = (basis?: string) => !!basis && !/^[\s—–-]*$/.test(basis);

export function FindingList({ findings, title = "Kết quả kiểm theo quy chế" }: { findings: TrainingFinding[]; title?: string }) {
  if (!findings.length) return null;
  const ordered = groupFindings(findings).sort((a, b) => (a.finding.level === b.finding.level ? 0 : a.finding.level === "BLOCK" ? -1 : 1));
  return (
    <section aria-label={title} className="space-y-1">
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="space-y-1">
        {ordered.map(({ finding: f, count, weeks, days }, index) => (
          <li key={`${f.code}-${f.ref ?? ""}-${index}`} data-level={f.level} data-code={f.code}
            className={`rounded-lg border px-3 py-2 text-sm ${f.level === "BLOCK"
              ? "border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/50 dark:text-red-100"
              : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-100"}`}>
            {f.level === "BLOCK" ? <Ban size={14} aria-hidden="true" className="mr-1 inline" /> : <AlertTriangle size={14} aria-hidden="true" className="mr-1 inline" />}
            <strong>{f.level === "BLOCK" ? "Chặn" : "Cảnh báo"}</strong>: {f.message}
            {count > 1 && <span data-testid="finding-count"> ({occurrences({ finding: f, count, weeks, days })})</span>}
            {hasBasis(f.basis) && <span className="block text-xs opacity-80">Căn cứ: {f.basis}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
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
    setBusy(true); setError(null); setFindings([]);
    try {
      const preview = await action.preview();
      const found = preview.findings ?? [];
      setFindings(found);
      if (!preview.can_confirm || hasBlock(found)) {
        setError("Không thực hiện được: còn phát hiện chặn theo quy chế (xem danh sách).");
        return null;
      }
      const warnings = found.filter(f => f.level === "WARN");
      const effects = Array.isArray(preview.effects) ? preview.effects : [];
      const ok = await confirm({
        ...card,
        description: <>
          {card.description}
          {effects.length > 0 && (
            <span className="mt-2 block" data-testid="preview-effects">
              {effects.map((line, index) => <span key={index} className="block">• {line}</span>)}
            </span>
          )}
          {warnings.length > 0 && <span className="mt-2 block font-medium text-amber-800 dark:text-amber-200">Có {warnings.length} cảnh báo: {warnings.map(w => w.message).join("; ")}</span>}
        </>,
        details: card.details,
      });
      if (!ok) return null;
      const result = await action.confirm(preview.preview_id);
      setFindings([]);
      return result;
    } catch (caught) {
      setError(trainingErrorMessage(caught));
      if (caught instanceof TrainingApiError && caught.findings.length) setFindings(caught.findings);
      return null;
    } finally {
      setBusy(false);
    }
  }, [confirm]);

  const clear = useCallback(() => { setFindings([]); setError(null); }, []);
  return { run, busy, findings, error, clear };
}

/** The outcome area of a write: the error sentence and the findings. */
export function WriteOutcome({ error, findings }: { error: string | null; findings: TrainingFinding[] }) {
  return (
    <>
      {error && <p role="alert" className="campus-alert">{error}</p>}
      <FindingList findings={findings} />
    </>
  );
}

/** Holds the height of what is coming, so the page below does not jump when it arrives; `inline` for one part of a form or card. */
export function Loading({ label = "Đang tải…", inline = false }: { label?: string; inline?: boolean }) {
  return <p role="status" className={`campus-card text-sm ${inline ? "" : "min-h-[60vh]"}`}>{label}</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="campus-card text-sm text-[var(--text-secondary)]" data-testid="empty">{children}</p>;
}

export function LoadError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="campus-alert flex flex-wrap items-center gap-3">
      <span>{message}</span>
      {onRetry && <button type="button" className="fluent-btn-secondary" onClick={onRetry}>Thử lại</button>}
    </div>
  );
}

export function Forbidden({ who }: { who: string }) {
  return <p role="alert" className="campus-alert">Trang này dành cho {who}. Tài khoản của bạn không có quyền xem.</p>;
}

/** Loads once per change of `key` (null = wait); `reload()` asks again. 401/403 set `forbidden` instead of an error. */
export function useLoad<R>(key: string | null, load: () => Promise<R>) {
  const [state, setState] = useState<{ data: R | null; error: string | null; forbidden: boolean; loading: boolean }>(
    { data: null, error: null, forbidden: false, loading: key !== null });
  const [tick, setTick] = useState(0);
  const loader = React.useRef(load);
  loader.current = load;
  React.useEffect(() => {
    if (key === null) return;
    let active = true;
    setState(previous => ({ ...previous, loading: true, error: null }));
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

/** What the outbox did right after a finalization or a change: counts, or "deferred" when the background job finishes it. */
export function OutboxNote({ outbox, what }: { outbox: OutboxResult; what: string }) {
  if (outbox.deferred) {
    return <p role="status" data-testid="outbox-result" className="campus-notice text-sm">{what} đã lưu. Việc phát hành lịch và gửi thông báo chưa chạy xong ngay; hệ thống làm tiếp ở nền và tự thử lại khi lỗi.</p>;
  }
  const { materialized = 0, notified = 0, retry = 0 } = outbox;
  return (
    <p role="status" data-testid="outbox-result" className="campus-notice text-sm">
      {what} đã lưu: phát hành lịch {materialized} việc, gửi {notified} thông báo
      {retry > 0 ? `; ${retry} việc lỗi, hệ thống sẽ tự thử lại` : "; không có việc nào phải thử lại"}.
    </p>
  );
}
