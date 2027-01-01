"use client";

// One session's attendance, made for a phone held in one hand in front of a class: everybody starts as present (or excused, with an
// approved request), so the lecturer touches only the ones who are not there, then saves.
import React, { useRef, useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ChevronDown, MessageSquarePlus } from "lucide-react";
import { Field, SearchField } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import { classesApi, type ClassDetail, type AttendanceSheet, type AttendanceState, type AttendanceValue, type SheetRow } from "@/lib/records-api";
import { whenIn } from "@/lib/vn-date";
import { Code } from "@/components/shared/Code";
import { AbsencePill, Empty, Loading, LoadError, matches, NOTE_MIN, REASON_MAX, RecordOutcome, sessionDay, sessionTime, STATES, useLoad, useRecordWrite, useUnsaved } from "./shared";

interface Draft { state: AttendanceState; minutes: string; note: string }
const BUTTON: Record<AttendanceState, string> = { PRESENT: "Có mặt", LATE: "Muộn", EXCUSED: "Có phép", UNEXCUSED: "Vắng" };
const SEARCH_FROM = 15;
const asWords = (v: AttendanceValue) => `${BUTTON[v.state].toLowerCase()}${v.minutes_missed ? ` ${v.minutes_missed} phút` : ""}${v.note ? ` (${v.note})` : ""}`;
const draftOf = (row: SheetRow): Draft => ({ state: row.state ?? "PRESENT", minutes: row.minutes_missed ? String(row.minutes_missed) : "", note: row.note });
const valueOf = (d: Draft): AttendanceValue => ({ state: d.state, minutes_missed: d.state === "LATE" ? Number(d.minutes) : 0, note: d.note.trim() });
const same = (a: Draft, b: Draft) => a.state === b.state && a.note.trim() === b.note.trim() && valueOf(a).minutes_missed === valueOf(b).minutes_missed;
const NAMED = 5;

export function RecordAttendance({ section, meetingKey, onSaved }: { section: Pick<ClassDetail, "id" | "course_name" | "section_code">; meetingKey: string; onSaved: () => void }) {
  const sectionId = section.id;
  const sheet = useLoad(`sheet:${sectionId}:${meetingKey}`, () => classesApi.sheet(sectionId, meetingKey));
  const back = `/classes?id=${encodeURIComponent(sectionId)}&tab=attendance`;
  const leave = <Link href={back} className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />Các buổi học</Link>;
  // A reload that fails keeps the list on screen, and with it what was chosen.
  const kept = useRef<AttendanceSheet | null>(null);
  if (sheet.data) kept.current = sheet.data;
  const data = sheet.data ?? (kept.current?.session.key === meetingKey ? kept.current : null);
  if (sheet.forbidden || (sheet.error && !data)) return <>{leave}<LoadError message={sheet.error} denied={"Bạn không có quyền xem buổi học này."} onRetry={sheet.reload} /></>;
  if (!data) return <>{leave}<Loading label="Đang tải danh sách lớp…" /></>;
  return <>{leave}{sheet.error && <LoadError message={sheet.error} onRetry={sheet.reload} />}<Sheet key={`${sectionId}:${meetingKey}`} data={data} sectionId={sectionId} name={`${section.course_name}, lớp ${section.section_code}`} back={back} onSaved={onSaved} onStale={sheet.reload} /></>;
}

function Sheet({ data, sectionId, name, back, onSaved, onStale }: { data: AttendanceSheet; sectionId: string; name: string; back: string; onSaved: () => void; onStale: () => void }) {
  const t = useT();
  const router = useRouter();
  const write = useRecordWrite();
  // Only what the person changed, with what the server had then: the other rows always follow the server, also after a reload.
  const [mine, setMine] = useState<Record<string, { draft: Draft; base: Draft }>>({});
  const [sent, setSent] = useState(false);
  const [leaving, leave] = useTransition();
  const still = write.busy || leaving; // from "Lưu" until the list of sessions is there: a change made now would go nowhere
  const drafts = Object.fromEntries(data.items.filter(row => row.joined).map(row => [row.enrolment_id, mine[row.enrolment_id]?.draft ?? draftOf(row)]));
  const [noting, setNoting] = useState<Record<string, boolean>>({});
  const [words, setWords] = useState("");
  const [reason, setReason] = useState("");

  const [needReason, setNeedReason] = useState(false);
  const counts = Object.values(drafts).reduce((sum, d) => ({ ...sum, [d.state]: sum[d.state] + 1 }), { PRESENT: 0, LATE: 0, EXCUSED: 0, UNEXCUSED: 0 } as Record<AttendanceState, number>);
  const reasonBox = useRef<HTMLTextAreaElement>(null);
  useUnsaved(!sent && Object.keys(mine).length > 0);

  const change = (id: string, part: Partial<Draft>) => {
    if (still) return;
    const server = draftOf(data.items.find(row => row.enrolment_id === id)!);
    setSent(false);
    setMine(all => {
      const draft = { ...(all[id]?.draft ?? server), ...part }, next = { ...all };
      if (same(draft, server)) delete next[id]; else next[id] = { draft, base: all[id]?.base ?? server };
      return next;
    });
  };
  // Saved elsewhere since the change was made here, to something else again: saving would write over it.
  const over = sent ? [] : data.items.flatMap(row => {
    const held = mine[row.enrolment_id], now = draftOf(row);
    return !held || same(now, held.base) || same(now, held.draft) ? [] : [`${row.student_code} ${row.display_name ?? "Chưa có tên"}: đang lưu ${asWords(valueOf(now))}, sẽ ghi ${asWords(valueOf(held.draft))}`];
  });
  const overText = over.slice(0, NAMED).join("; ") + (over.length > NAMED ? ` và ${over.length - NAMED} sinh viên khác` : "");
  const save = async () => {
    if (data.reason_needed && reason.trim().length < NOTE_MIN) { setNeedReason(true); reasonBox.current?.focus(); return; }
    const done = await write.run(classesApi.saveAttendance({
      section_id: sectionId, meeting_key: data.session.key, revision: data.revision, ...(data.reason_needed ? { reason: reason.trim() } : {}),
      marks: Object.entries(drafts).map(([enrolment_id, d]) => ({ enrolment_id, state: d.state, ...(d.state === "LATE" && d.minutes ? { minutes_missed: Number(d.minutes) } : {}), ...(d.note.trim() ? { note: d.note.trim() } : {}) })),
    }), { title: data.revision ? "Lưu thay đổi điểm danh?" : "Lưu điểm danh?", confirmLabel: "Lưu điểm danh", ...(over.length ? { details: [{ label: "Ghi đè", value: overText }] } : {}) });
    if (!done) return;
    setSent(true);
    onSaved();
    leave(() => router.push(back));
  };

  const rows = data.items.filter(row => matches(words, row.student_code, row.display_name));
  const closed = data.state === "UPCOMING" ? "Buổi học chưa bắt đầu nên chưa điểm danh được." : data.state === "CANCELLED" ? "Buổi học đã hủy nên không điểm danh."
    : data.state === "OFFICE" ? "Bảng điểm của lớp đã gửi duyệt. Chỉ Phòng Đào tạo sửa được điểm danh." : "Bạn xem được điểm danh, chỉ giảng viên của lớp ghi được.";
  const history = data.changes.length > 0 && (
    <section className="campus-panel rec-panel" aria-label="Lịch sử sửa điểm danh"><div className="campus-folds"><details>
      <summary><span><strong>Lịch sử sửa điểm danh</strong><small>{data.changes.length} lần sửa sau khi đã lưu</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
      <ul className="campus-entries">{data.changes.map(c => (
        <li key={c.id} className="campus-entry"><div className="campus-entry-what"><strong>{c.student_code} {c.display_name}</strong>
          <span>Từ {asWords(c.before)} thành {asWords(c.after)}</span>{c.reason && <span>Lý do: {c.reason}</span>}<small>{whenIn(c.at, t)}{c.by && `, ${c.by}`}</small></div></li>
      ))}</ul>
    </details></div></section>
  );
  return (
    <>
      <section className="campus-panel rec-panel" aria-label="Buổi học">
        <p className="rec-roll-class">{name}</p>
        <h2>{sessionDay(data.session, t)}, {sessionTime(data.session)}</h2>
        <p className="campus-note">Tuần {data.session.week}{data.session.room && `, phòng ${data.session.room}`}. {data.taken_at ? `Đã lưu ${whenIn(data.taken_at, t)}.` : data.can_save ? "Mọi sinh viên đang để có mặt; chạm để đổi những bạn vắng hoặc đi muộn." : "Chưa điểm danh."}</p>
        {!data.can_save && <div className="campus-alert" data-tone="info"><p>{closed}</p></div>}
      </section>
      <section className="campus-panel rec-panel" aria-label="Danh sách điểm danh">
        {data.items.length >= SEARCH_FROM && <SearchField label="Tìm sinh viên" value={words} placeholder="Mã sinh viên hoặc họ tên" onChange={setWords} />}
        {data.items.length === 0 ? <Empty>Lớp chưa có sinh viên.</Empty> : rows.length === 0 ? <Empty>Không có sinh viên nào khớp.</Empty> : (
          <ul className="rec-roll">{rows.map(row => {
            const d = drafts[row.enrolment_id];
            const who = row.display_name ?? "Chưa có tên";
            return (
              <li key={row.enrolment_id} data-state={d?.state}>
                <p className="rec-roll-who"><span>{row.student_code}</span><strong>{who}</strong>
                  <small><Code>{row.class_code}</Code>{row.on_leave && <span className="campus-pill" data-tone="info">Có đơn đã duyệt</span>}<AbsencePill absence={row.absence} /></small></p>
                {!d ? <p className="campus-note">Chưa vào lớp ở buổi này.</p> : !data.can_save ? <p className="rec-roll-state">{row.saved ? BUTTON[d.state] : "Chưa ghi"}{row.saved && d.note && `: ${d.note}`}</p> : (
                  <>
                    <fieldset className="rec-states"><legend className="sr-only">{row.student_code} {who}</legend>
                      {STATES.map(state => <label key={state} data-state={state}><input type="radio" name={`state-${row.enrolment_id}`} checked={d.state === state} onChange={() => change(row.enrolment_id, { state })} /><span>{BUTTON[state]}</span></label>)}
                    </fieldset>
                    {(d.state === "LATE" || noting[row.enrolment_id] || d.note) ? (
                      <div className="rec-roll-more">
                        {d.state === "LATE" && <Field label="Số phút muộn" hint="Để trống thì không tính vào tỉ lệ vắng."><input inputMode="numeric" maxLength={3} value={d.minutes} onChange={event => change(row.enrolment_id, { minutes: event.target.value.replace(/\D/g, "") })} /></Field>}
                        <Field label="Ghi chú (không bắt buộc)"><input maxLength={200} value={d.note} onChange={event => change(row.enrolment_id, { note: event.target.value })} /></Field>
                      </div>
                    ) : d.state !== "PRESENT" && <button type="button" className="campus-text-button" onClick={() => setNoting(all => ({ ...all, [row.enrolment_id]: true }))}><MessageSquarePlus size={18} aria-hidden="true" />Ghi chú<span className="sr-only"> cho {who}</span></button>}
                  </>
                )}
              </li>
            );
          })}</ul>
        )}
      </section>
      {data.can_save && data.items.length > 0 && (
        <>
          {data.reason_needed && (
            <section className="campus-panel rec-panel" aria-label="Lý do">
              <Field label={`Lý do ghi hoặc sửa (ít nhất ${NOTE_MIN} ký tự)`} hint="Buổi học đã qua hơn 7 ngày, hoặc bạn sửa thay giảng viên. Lý do được giữ cùng lịch sử điểm danh.">
                <textarea ref={reasonBox} rows={2} maxLength={REASON_MAX} value={reason} readOnly={still} aria-invalid={needReason || undefined} onChange={event => { setReason(event.target.value); setNeedReason(false); }} />
              </Field>
              {needReason && <p role="alert" className="campus-field-error">Ghi lý do, ít nhất {NOTE_MIN} ký tự.</p>}
            </section>
          )}
          {history}
          <RecordOutcome write={write} />
          {write.error && <button type="button" className="campus-text-button" onClick={() => { write.clear(); onStale(); }}>Tải lại danh sách</button>}
          {over.length > 0 && <div role="alert" className="campus-alert" data-tone="warning"><p><strong>Nơi khác vừa lưu, lưu tiếp sẽ ghi đè.</strong> {overText}.</p></div>}
          <div className="reg-bar rec-bar" role="group" aria-label="Lưu điểm danh">
            <p aria-live="polite"><strong>{counts.PRESENT} có mặt</strong><span>{[counts.UNEXCUSED && `${counts.UNEXCUSED} vắng`, counts.EXCUSED && `${counts.EXCUSED} có phép`, counts.LATE && `${counts.LATE} muộn`].filter(Boolean).join(", ") || "Không ai vắng"}</span></p>
            <button type="button" className="fluent-btn-primary" disabled={still} onClick={() => void save()}>{write.busy ? "Đang lưu…" : "Lưu điểm danh"}</button>
          </div>
        </>
      )}
      {!(data.can_save && data.items.length > 0) && history}
    </>
  );
}
