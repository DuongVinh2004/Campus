"use client";

// Requests for a new marking (phúc khảo), beside the mark sheet of the class and in the training office's queue.
import React, { useState } from "react";
import Link from "@/components/shared/PageLink";
import { ChevronDown } from "lucide-react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useFeature } from "@/lib/features";
import { useT } from "@/lib/i18n";
import { gradesApi, type Appeal } from "@/lib/records-api";
import { whenIn } from "@/lib/vn-date";
import { KeepTyped, LoadError, markText, NOTE_MIN, REASON_MAX, RecordOutcome, useLoad, useRecordWrite } from "./shared";

/** Nothing is drawn while there is none. `sectionId`: only those of one class; `onPropose` opens the correction with the case filled in. */
export function AppealsPanel({ sectionId, onPropose }: { sectionId?: string; onPropose?: (appeal: Appeal) => void }) {
  const on = useFeature("grades.appeals");
  const list = useLoad(on ? "appeals" : null, gradesApi.appeals);
  if (!on) return null;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const items = (list.data?.items ?? []).filter(x => !sectionId || x.section_id === sectionId);
  if (!items.length) return null;
  // What this person can answer comes first; a request whose course nobody can tell is not theirs to answer and stays folded.
  const known = items.filter(x => x.section_id).sort((a, b) => Number(b.can_confirm || b.can_answer) - Number(a.can_confirm || a.can_answer)), lost = items.filter(x => !x.section_id);
  const lines = (rows: Appeal[]) => <ul className="campus-entries">{rows.map(item => <Case key={`${item.ticket_code}${item.step}${item.answer?.id ?? ""}`} item={item} inClass={!!sectionId} onPropose={onPropose} onDone={list.reload} />)}</ul>;
  return (
    <section className="campus-panel rec-panel" aria-label="Phúc khảo đang chờ">
      <h2>{known.length} hồ sơ phúc khảo đang chờ</h2>
      {known.length > 0 && lines(known)}
      {lost.length > 0 && <div className="campus-folds"><details><summary><span><strong>{lost.length} hồ sơ chưa rõ học phần</strong><small>Cán bộ hỗ trợ hỏi lại sinh viên ở trang xử lý hồ sơ</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
        <div><p className="campus-note">Tên học phần sinh viên ghi không khớp kết quả nào đã công bố của họ, nên chưa biết giảng viên nào trả lời.</p>{lines(lost)}</div></details></div>}
    </section>
  );
}

function Case({ item, inClass, onPropose, onDone }: { item: Appeal; inClass: boolean; onPropose?: (appeal: Appeal) => void; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [form, setForm] = useState<"keep" | "back" | null>(null);
  const who = `${item.student_code} ${item.display_name ?? ""}`;
  const facts = [{ label: "Sinh viên", value: who }, { label: "Điểm đang công bố", value: `${markText(item.score_x10)} (${item.letter ?? "–"})` }];
  const keep = async (data: FormData) => { if (await write.run(gradesApi.keepMark(item.ticket_code, String(data.get("reason")).trim()), { title: "Đề nghị giữ nguyên điểm?", confirmLabel: "Gửi đề nghị", details: facts })) onDone(); };
  const answer = async (approve: boolean, note = "") => { if (await write.run(gradesApi.answerKeep(item.answer!.id, approve, note), approve ? { title: "Xác nhận giữ nguyên điểm?", confirmLabel: "Xác nhận", details: facts } : { title: "Trả lại cho giảng viên?", confirmLabel: "Trả lại", details: [{ label: "Lý do", value: note }] })) onDone(); };
  const step = item.step === "CHANGE" ? "Đang có đề nghị sửa điểm" : item.step === "KEEP" ? "Chờ xác nhận giữ nguyên điểm" : item.section_id ? "Chờ giảng viên" : "Chưa rõ học phần";
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{who}</strong>
        <span>Hồ sơ {item.ticket_code}{item.section_id ? <> · {!inClass && <><Link plain href={`/classes?id=${encodeURIComponent(item.section_id)}&tab=grades`}>{item.course_name}, lớp {item.section_code}</Link> · </>}điểm {markText(item.score_x10)} ({item.letter})</> : ` · sinh viên ghi: “${item.written || "không ghi học phần"}”`}</span>
        {!inClass && item.lecturer_name && <span>Giảng viên: {item.lecturer_name}</span>}
        {item.answer && item.step !== "CHANGE" && <span>{item.answer.status === "RETURNED" ? `Phòng Đào tạo trả lại: ${item.answer.note}` : `Lý do giữ nguyên: ${item.answer.reason}`}</span>}
        <small>{t("lv.sent", { when: whenIn(item.created_at, t) })}</small>
      </div>
      <span className="campus-pill" data-tone={item.step === "OPEN" ? "warning" : "info"}>{step}</span>
      {!form && (item.can_answer || item.can_confirm) && <span className="rec-actions">
        {item.can_answer && onPropose && <button type="button" className="fluent-btn-secondary" onClick={() => onPropose(item)}>Đề nghị sửa điểm<span className="sr-only"> của {item.display_name}</span></button>}
        {item.can_answer && <button type="button" className="campus-text-button" onClick={() => setForm("keep")}>Giữ nguyên điểm<span className="sr-only"> của {item.display_name}</span></button>}
        {item.can_confirm && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void answer(true)}>Xác nhận<span className="sr-only"> giữ điểm của {item.display_name}</span></button>}
        {item.can_confirm && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => setForm("back")}>Trả lại<span className="sr-only"> hồ sơ của {item.display_name}</span></button>}
      </span>}
      {form && <div className="campus-entry-form"><CheckedForm key={form} label={form === "keep" ? "Giữ nguyên điểm" : "Trả lại"} submit={form === "keep" ? "Gửi đề nghị" : "Trả lại"} busy={write.busy} onEdit={write.clear} onClose={() => setForm(null)}
        onSubmit={data => void (form === "keep" ? keep(data) : answer(false, String(data.get("reason")).trim()))}>
        <Field wide label={`${form === "keep" ? "Vì sao giữ nguyên" : "Lý do trả lại"} (ít nhất ${NOTE_MIN} ký tự)`} hint={form === "keep" ? "Sinh viên đọc được khi Phòng Đào tạo xác nhận." : "Giảng viên đọc được."}><textarea name="reason" rows={3} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field><KeepTyped /></CheckedForm></div>}
      <RecordOutcome write={write} />
    </li>
  );
}
