"use client";

// Tab 9 (plan item 9): publish the term's timetable (Điều 6.3, 6.6: before registration opens and at least 4 weeks before
// the term), then finalize the class lists (action `term.finalize`). The confirm card shows the preview's effects (how many
// sections, schedule rows, people to notify), and any BLOCK finding stops before the card with the findings on screen.
// After a finalization the outbox result and the learning sync status (GET /terms/{id}/sync) are shown.
import React, { useState, type ReactNode } from "react";
import { Check } from "lucide-react";
import { FINALIZE_READY, trainingApi, viDate, viDateTime, type OutboxResult } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "./NeedTerm";
import { Loading, LoadError, OutboxNote, shortTerm, syncText, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { daysBefore } from "../overview";

export function PublishTab({ term, year, reload, onOpenTab }: OfficeContext) {
  const write = useTrainingWrite();
  const [outbox, setOutbox] = useState<OutboxResult | null>(null);
  const sync = useLoad(term && (term.status === "FINALIZED" || outbox) ? `sync:${term.id}:${term.status}` : null, () => trainingApi.sync(term!.id));
  const opened = useLoad(term?.status === "PLANNING" ? `opened:${term.id}` : null, () => trainingApi.sections(term!.id));
  if (!term) return <NeedTerm year={year} onOpenTab={onOpenTab} />;
  const due = daysBefore(term.starts_on, 28);
  const approved = year?.status === "APPROVED";
  const empty = opened.data?.length === 0;

  const publish = async () => {
    const done = await write.run(trainingApi.publishTerm(term.id), {
      title: `Công bố thời khóa biểu ${shortTerm(term.name)}?`, confirmLabel: "Công bố",
    });
    if (done) reload();
  };
  const finalize = async () => {
    const done = await write.run(trainingApi.finalizeTerm(term.id), {
      title: `Chốt danh sách lớp ${shortTerm(term.name)}?`, confirmLabel: "Chốt danh sách", destructive: true,
    });
    if (done) { setOutbox(done.outbox ?? { deferred: true }); sync.reload(); reload(); }
  };

  const outcome = <WriteOutcome error={write.error} findings={write.findings} />;
  const planning = term.status === "PLANNING";
  const finalized = term.status === "FINALIZED";
  return (
    <section className="campus-panel tr-narrow" aria-label="Công bố và chốt">
      <h2>Công bố và chốt {shortTerm(term.name)}</h2>
      <ol className="tr-stages">
        <Stage no={1} title="Công bố thời khóa biểu" done={!planning}>
          {planning ? (
            <>
              <p>Sinh viên xem được thời khóa biểu và lớp nháp chuyển sang mở. Hạn chậm nhất {viDate(due)}, 4 tuần trước khi học kỳ bắt đầu ngày {viDate(term.starts_on)} (Điều 6.6).</p>
              {outcome}
              {approved && empty ? <p className="campus-warn">Học kỳ này chưa mở lớp học phần nào nên chưa có gì để công bố. <button type="button" className="campus-text-button" onClick={() => onOpenTab("sections")}>Mở lớp học phần</button></p>
                : approved ? <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={publish}>Công bố thời khóa biểu</button>
                : <p className="campus-warn">Kế hoạch năm học chưa được Ban Giám hiệu duyệt nên chưa công bố được. <button type="button" className="campus-text-button" onClick={() => onOpenTab("year")}>Xem kế hoạch</button></p>}
            </>
          ) : <p>{term.published_at ? `Đã công bố lúc ${viDateTime(term.published_at)}.` : "Đã công bố."}</p>}
        </Stage>
        <Stage no={2} title="Chốt danh sách lớp" done={finalized}>
          {finalized ? <p>Đã chốt. Muốn đổi phòng, đổi giờ hay hủy một buổi, mở <button type="button" className="campus-text-button" onClick={() => onOpenTab("timetable")}>Thời khóa biểu</button> và chọn buổi đó.</p>
            : <p>Làm sau khi đóng đợt đăng ký. Sinh viên và giảng viên có lịch cá nhân, phòng học được giữ chỗ, lớp học liệu được tạo.</p>}
          {term.status === "PUBLISHED" && (
            <>
              {outcome}
              {FINALIZE_READY ? <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={finalize}>Chốt danh sách lớp</button>
                : <p className="campus-warn">Máy chủ chưa có thao tác chốt danh sách lớp.</p>}
            </>
          )}
          {outbox && <OutboxNote outbox={outbox} what="Đã chốt danh sách lớp" />}
          {(finalized || outbox) && (sync.loading ? <Loading label="Đang kiểm tra lịch đã gửi…" /> : sync.error ? <LoadError message={sync.error} onRetry={sync.reload} /> : sync.data && (
            <div data-testid="sync-state">
              <p>{syncText(sync.data)}</p>
              {sync.data.errors.length > 0 && <p role="alert" className="campus-field-error">Lỗi gần nhất: {sync.data.errors.join("; ")}</p>}
            </div>
          ))}
        </Stage>
      </ol>
    </section>
  );
}

function Stage({ no, title, done, children }: { no: number; title: string; done: boolean; children: ReactNode }) {
  return (
    <li data-done={done || undefined}>
      <span className="tr-stage-mark" aria-hidden="true">{done ? <Check size={18} strokeWidth={3} /> : no}</span>
      <div><h3>{title}{done && <span className="sr-only"> (đã xong)</span>}</h3>{children}</div>
    </li>
  );
}
