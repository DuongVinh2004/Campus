"use client";

// Requests for a new marking (phúc khảo): beside the mark sheet of the class (to read), among the classes of whoever marks a paper again,
// and in the queue of the head of department and the training office. The API says what this person may do with each.
import React, { useState } from "react";
import Link from "@/components/shared/PageLink";
import { ChevronDown } from "lucide-react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useFeature } from "@/lib/features";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { appealWaits, gradesApi, type Appeal } from "@/lib/records-api";
import { whenIn } from "@/lib/vn-date";
import { Code } from "@/components/shared/Code";
import { KeepTyped, LoadError, markText, NOTE_MIN, REASON_MAX, RecordOutcome, useLoad, useRecordWrite } from "./shared";


/** Nothing is drawn while there is none. `sectionId`: only those of one class; `mine`: only the papers this person marks again. */
export function AppealsPanel(only: { sectionId?: string; mine?: boolean }) {
  const list = useAppeals();
  return list && <AppealsList list={list} {...only} />;
}

/** The open requests for a new marking; null while the feature is off. `ask`: this part of the page shows them. */
export function useAppeals(ask = true) {
  const on = useFeature("grades.appeals") && ask;
  const list = useLoad(on ? "appeals" : null, gradesApi.appeals);
  return on ? list : null;
}

export function AppealsList({ list, sectionId, mine }: { list: NonNullable<ReturnType<typeof useAppeals>>; sectionId?: string; mine?: boolean }) {
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  const items = (list.data?.items ?? []).filter(x => (!sectionId || x.section_id === sectionId) && (!mine || x.examines));
  if (!items.length) return null;
  // What this person can answer comes first; a request whose course nobody can tell is not theirs to answer and stays folded.
  const known = items.filter(x => x.section_id).sort((a, b) => Number(appealWaits(b)) - Number(appealWaits(a))), lost = items.filter(x => !x.section_id);
  // The same number as on the first page, beside how many there are.
  const own = known.filter(appealWaits).length, said = own && own < known.length ? `${known.length} hồ sơ phúc khảo, ${own} hồ sơ chờ bạn` : `${known.length} hồ sơ phúc khảo đang chờ`;
  const lines = (rows: Appeal[]) => <ul className="campus-entries">{rows.map(item => <Case key={`${item.ticket_code}${item.step}${item.answer?.id ?? ""}${item.examiner_name ?? ""}`} item={item} inClass={!!sectionId} mine={!!mine} onDone={list.reload} />)}</ul>;
  return (
    <section className="campus-panel rec-panel" aria-label={mine ? "Bài phúc khảo bạn chấm lại" : "Phúc khảo đang chờ"}>
      <h2>{mine ? `${known.length} bài phúc khảo bạn chấm lại` : said}</h2>
      {known.length > 0 && lines(known)}
      {lost.length > 0 && <div className="campus-folds"><details><summary><span><strong>{lost.length} hồ sơ chưa rõ học phần</strong><small>Cán bộ hỗ trợ hỏi lại sinh viên ở trang xử lý hồ sơ</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
        <div><p className="campus-note">Tên học phần sinh viên ghi không khớp kết quả nào đã công bố của họ, nên chưa biết bài thi của lớp nào.</p>{lines(lost)}</div></details></div>}
    </section>
  );
}

type Form = "assign" | "change" | "keep" | "back";
const TITLE: Record<Form, string> = { assign: "Phân công người chấm", change: "Sửa điểm", keep: "Giữ nguyên điểm", back: "Trả lại" };
const REASON: Record<Form, { label: string; hint: string }> = {
  assign: { label: "Vì sao đổi người chấm", hint: "Ghi vào nhật ký." },
  change: { label: "Vì sao sửa", hint: "Người duyệt đọc được." },
  keep: { label: "Vì sao giữ nguyên", hint: "Sinh viên đọc được khi Phòng Đào tạo xác nhận." },
  back: { label: "Lý do trả lại", hint: "Người chấm phúc khảo đọc được." },
};

function Case({ item, inClass, mine, onDone }: { item: Appeal; inClass: boolean; mine: boolean; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const [form, setForm] = useState<Form | null>(null);
  const who = [item.display_name, item.student_code].filter(Boolean).join(" · "); // people know a name; the code tells two of them apart
  const facts = [{ label: "Sinh viên", value: who }, { label: "Điểm đang công bố", value: `${markText(item.score_x10)}\u00a0(${item.letter ?? "–"})` }];
  const run = async (...asked: Parameters<typeof write.run>) => { if (await write.run(...asked)) onDone(); };
  const confirmKept = () => run(gradesApi.answerKeep(item.answer!.id, true, ""), { title: "Xác nhận giữ nguyên điểm?", confirmLabel: "Xác nhận", details: facts });
  const takeBack = () => run(gradesApi.withdrawChange(item.change_id!), { title: "Rút đề nghị sửa điểm?", confirmLabel: "Rút đề nghị", destructive: true, details: facts });
  const send = (data: FormData) => {
    const reason = String(data.get("reason") ?? "").trim();
    if (form === "assign") {
      const examiner = item.candidates.find(p => p.subject_id === data.get("examiner"));
      return run(gradesApi.assignExaminer(item.ticket_code, String(data.get("examiner")), reason), { title: "Phân công người chấm phúc khảo?", confirmLabel: "Phân công", details: [...facts, { label: "Người chấm", value: examiner?.display_name ?? "–" }] });
    }
    if (form === "change") {
      const marks = item.exam.map(part => ({ component_key: part.key, value: String(data.get(`mark-${part.key}`) ?? "").trim() })).filter(({ value }, n) => value.replace(".", ",") !== markText(item.exam[n].score_x10));
      return run(gradesApi.changeAppealed(item.ticket_code, marks, reason), { title: "Gửi đề nghị sửa điểm?", confirmLabel: "Gửi đề nghị", details: facts });
    }
    return form === "keep" ? run(gradesApi.keepMark(item.ticket_code, reason), { title: "Đề nghị giữ nguyên điểm?", confirmLabel: "Gửi đề nghị", details: facts })
      : run(gradesApi.answerKeep(item.answer!.id, false, reason), { title: "Trả lại cho người chấm?", confirmLabel: "Trả lại", details: [{ label: "Lý do", value: reason }] });
  };
  const step = item.step === "CHANGE" ? "Đang có đề nghị sửa điểm" : item.step === "KEEP" ? "Chờ xác nhận giữ nguyên điểm" : !item.section_id ? "Chưa rõ học phần" : item.step === "OPEN" ? (item.can_assign ? "Chờ phân công người chấm" : "Chờ trưởng bộ môn phân công") : item.examines ? "Chờ bạn chấm lại" : "Đang chấm lại";
  const course = `${item.course_name}, lớp ${item.section_code}`;
  const named = <span className="sr-only"> của {item.display_name}</span>;
  const again = item.step === "ASSIGNED";
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong>{who}</strong>
        <span>Hồ sơ <Code>{item.ticket_code}</Code>{item.section_id ? <> · {!inClass && <>{mine ? course : <Link plain href={`/classes?id=${encodeURIComponent(item.section_id)}&tab=grades`}>{course}</Link>} · </>}điểm {markText(item.score_x10)}&nbsp;({item.letter})</> : ` · sinh viên ghi: “${item.written || "không ghi học phần"}”`}</span>
        {!inClass && !mine && item.lecturer_name && <span>Giảng viên của lớp: {item.lecturer_name}</span>}
        {!mine && item.examiner_name && <span>Người chấm phúc khảo: {item.examiner_name}</span>}
        {inClass && item.section_id && <span>Bài thi do một giảng viên khác chấm lại, trưởng bộ môn phân công.</span>}
        {item.answer && item.step !== "CHANGE" && <span>{item.answer.status === "RETURNED" ? `Phòng Đào tạo trả lại: ${item.answer.note}` : `Lý do giữ nguyên: ${item.answer.reason}`}</span>}
        <small>{t("lv.sent", { when: whenIn(item.created_at, t) })}</small>
      </div>
      <span className="campus-pill" data-tone={item.step === "OPEN" || item.can_answer ? "warning" : "info"}>{step}</span>
      {item.can_return && !item.can_confirm && <p className="campus-note">Đề nghị này không phải của người được phân công chấm phúc khảo nên không xác nhận được. Trả lại, rồi phân công người chấm.</p>}
      {!form && (item.can_assign || item.can_answer || item.can_return || item.change_id) && <span className="rec-actions">
        {item.can_answer && <button type="button" className="fluent-btn-secondary" onClick={() => setForm("change")}>Đề nghị sửa điểm{named}</button>}
        {item.can_answer && <button type="button" className="campus-text-button" onClick={() => setForm("keep")}>Giữ nguyên điểm{named}</button>}
        {item.can_assign && item.candidates.length > 0 && <button type="button" className={again ? "campus-text-button" : "fluent-btn-secondary"} onClick={() => setForm("assign")}>{again ? "Đổi người chấm" : "Phân công người chấm"}<span className="sr-only"> cho bài của {item.display_name}</span></button>}
        {item.can_assign && !item.candidates.length && <small>Chưa có giảng viên nào khác người đã chấm để phân công.</small>}
        {item.can_confirm && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void confirmKept()}>Xác nhận<span className="sr-only"> giữ điểm của {item.display_name}</span></button>}
        {item.can_return && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => setForm("back")}>Trả lại<span className="sr-only"> hồ sơ của {item.display_name}</span></button>}
        {item.change_id && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void takeBack()}>Rút đề nghị{named}</button>}
      </span>}
      {form && <div className="campus-entry-form"><CheckedForm key={form} label={TITLE[form]} submit={form === "assign" ? "Phân công" : form === "back" ? "Trả lại" : "Gửi đề nghị"} busy={write.busy} onEdit={write.clear} onClose={() => setForm(null)} onSubmit={data => void send(data)}>
        {form === "assign" && <Field wide label="Người chấm phúc khảo" hint="Không dạy lớp này và chưa nhập hay gửi điểm của lớp."><select name="examiner" required defaultValue="" data-need="người chấm phúc khảo"><option value="" disabled>Chọn giảng viên</option>{item.candidates.map(p => <option key={p.subject_id} value={p.subject_id}>{p.display_name}{p.department_name ?? p.department_code ? ` (${p.department_name ?? p.department_code})` : ""}</option>)}</select></Field>}
        {form === "change" && item.exam.map(part => <Field key={part.key} label={`${part.label} (đang là ${markText(part.score_x10)})`}><input name={`mark-${part.key}`} inputMode="decimal" maxLength={24} pattern="(10([.,]0+)?|[0-9]([.,][0-9]{1,20})?)" data-hint="từ 0 đến 10" defaultValue={markText(part.score_x10)} /></Field>)}
        {(form !== "assign" || again) && <Field wide label={`${REASON[form].label} (ít nhất ${NOTE_MIN} ký tự)`} hint={REASON[form].hint}><textarea name="reason" rows={3} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field>}
        <KeepTyped /></CheckedForm></div>}
      <RecordOutcome write={write} />
    </li>
  );
}
