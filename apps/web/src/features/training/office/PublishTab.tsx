"use client";

// Tab 9 (plan item 9): publish the term's timetable (Điều 6.3, 6.6: before registration opens and at least 4 weeks before
// the term), then finalize the class lists (action `term.finalize`). The confirm card shows the preview's effects (how many
// sections, schedule rows, people to notify), and any BLOCK finding stops before the card with the findings on screen.
// After a finalization the outbox result and the learning sync status (GET /terms/{id}/sync) are shown.
import React, { useState } from "react";
import { TERM_STATUS_LABEL, FINALIZE_READY, trainingApi, viDate, viDateTime, type OutboxResult } from "@/lib/training-api";
import type { OfficeContext } from "../TrainingOffice";
import { NeedTerm } from "../TrainingOffice";
import { Loading, LoadError, OutboxNote, useLoad, useTrainingWrite, WriteOutcome } from "../shared";
import { daysBefore } from "../overview";

const SYNC_LABEL: Record<string, string> = { MATERIALIZE: "phát hành lịch", LEARNING_SYNC: "lớp học liệu", NOTIFY: "thông báo" };

export function PublishTab({ term, year, reload }: OfficeContext) {
  const write = useTrainingWrite();
  const [outbox, setOutbox] = useState<OutboxResult | null>(null);
  const sync = useLoad(term && term.status !== "PLANNING" ? `sync:${term.id}:${term.status}` : null, () => trainingApi.sync(term!.id));
  if (!term) return <NeedTerm term={term} />;
  const due = daysBefore(term.starts_on, 28);

  const publish = async () => {
    const done = await write.run(trainingApi.publishTerm(term.id), {
      title: `Công bố thời khóa biểu ${term.name}?`, confirmLabel: "Công bố",
      description: "Sinh viên xem được thời khóa biểu; lớp nháp chuyển sang mở.",
      details: [{ label: "Học kỳ", value: term.name }, { label: "Hạn theo Điều 6.6", value: viDate(due) }],
    });
    if (done) reload();
  };
  const finalize = async () => {
    const done = await write.run(trainingApi.finalizeTerm(term.id), {
      title: `Chốt danh sách lớp ${term.name}?`, confirmLabel: "Chốt", destructive: true,
      description: "Sau khi chốt, lịch học, lịch dạy và chiếm phòng được phát hành, mỗi người nhận một thông báo; thay đổi về sau làm bằng “Điều chỉnh buổi”. Các số lượng cụ thể ghi ngay dưới đây.",
      details: [{ label: "Học kỳ", value: term.name }],
    });
    if (done) { setOutbox(done.outbox ?? { deferred: true }); sync.reload(); reload(); }
  };

  return (
    <div className="space-y-3">
      <section className="campus-card space-y-2 text-sm" aria-label="Công bố và chốt">
        <p><strong>{term.name}</strong> · {TERM_STATUS_LABEL[term.status]}{term.published_at && <> · công bố lúc {viDateTime(term.published_at)}</>}</p>
        <p>Công bố trước khi mở đăng ký và chậm nhất ngày {viDate(due)}, tức 4 tuần trước ngày học kỳ bắt đầu {viDate(term.starts_on)} (Điều 6.6).</p>
        {year?.status !== "APPROVED" && <p>Kế hoạch năm học chưa được Ban giám hiệu duyệt nên chưa công bố được.</p>}
        <WriteOutcome error={write.error} findings={write.findings} />
        <div className="flex flex-wrap gap-2">
          {term.status === "PLANNING" && (
            <button type="button" className="fluent-btn-primary" disabled={write.busy || year?.status !== "APPROVED"} onClick={publish}>Xem trước và công bố</button>
          )}
          {term.status === "PUBLISHED" && (
            <button type="button" className="fluent-btn-primary" disabled={write.busy || !FINALIZE_READY} onClick={finalize}>Xem trước và chốt danh sách lớp</button>
          )}
          {term.status === "PUBLISHED" && !FINALIZE_READY && <p>Máy chủ chưa có thao tác chốt danh sách lớp.</p>}
          {term.status === "FINALIZED" && <p>Học kỳ đã chốt; điều chỉnh từng buổi ở thẻ Thời khóa biểu (chọn ô, “Điều chỉnh buổi”).</p>}
        </div>
        {outbox && <OutboxNote outbox={outbox} what="Chốt danh sách lớp" />}
        {term.status !== "PLANNING" && (
          <div aria-label="Đồng bộ lớp học liệu" className="space-y-1">
            <h3 className="font-semibold">Đồng bộ sang học liệu</h3>
            {sync.loading ? <Loading inline label="Đang tải tình trạng đồng bộ…" /> : sync.error ? <LoadError message={sync.error} onRetry={sync.reload} /> : sync.data && (
              sync.data.total === 0 ? <p data-testid="sync-state">Không còn việc đồng bộ nào đang chờ.</p> : (
                <div data-testid="sync-state">
                  <p>Còn {sync.data.total} việc đồng bộ đang chờ: {Object.entries(sync.data.pending).map(([kind, n]) => `${SYNC_LABEL[kind] ?? kind} ${n}`).join("; ")}.</p>
                  {sync.data.errors.length > 0 && <p role="alert">Lỗi gần nhất: {sync.data.errors.join("; ")}</p>}
                </div>
              )
            )}
          </div>
        )}
      </section>
    </div>
  );
}
