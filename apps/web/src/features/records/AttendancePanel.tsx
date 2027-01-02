"use client";

// Điểm danh of a class, for the lecturer and the training office (Vietnamese only, like the other tools of the staff): the
// sessions that still have to be recorded first, then the table of the whole term. `?session=` opens one session.
import React, { useState } from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useT } from "@/lib/i18n";
import { classesApi, type AttendanceState, type ClassDetail, type SessionState, type StaffSession } from "@/lib/records-api";
import { dayMonth } from "@/lib/vn-date";
import { RecordAttendance } from "./RecordAttendance";
import { AbsencePill, Empty, Loading, LoadError, SaveFileButton, sessionDay, sessionTime, useLoad } from "./shared";

type Show = "todo" | "done" | "all";
const WRITABLE: SessionState[] = ["FREE", "REASON", "OFFICE"];
const SHORT: Record<AttendanceState, string> = { PRESENT: "có mặt", LATE: "muộn", EXCUSED: "có phép", UNEXCUSED: "không phép" };
const sheetHref = (id: string, key: string) => `/classes?id=${encodeURIComponent(id)}&tab=attendance&session=${encodeURIComponent(key)}`;

export function AttendancePanel({ section, session, onChanged }: { section: ClassDetail; session: string | null; onChanged: () => void }) {
  if (session) return <RecordAttendance key={session} section={section} meetingKey={session} onSaved={onChanged} />;
  return <Sessions section={section} />;
}

function Sessions({ section }: { section: ClassDetail }) {
  const t = useT();
  const [show, setShow] = useState<Show | null>(null);
  const list = useLoad(`attendance-sessions:${section.id}`, () => classesApi.sessions(section.id));
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={"Bạn không có quyền xem điểm danh của lớp này."} onRetry={list.reload} />;
  if (!list.data) return <Loading label="Đang tải các buổi học…" />;
  const items = list.data.items;
  const done = items.filter(item => item.taken);
  const todo = items.filter(item => !item.taken && WRITABLE.includes(item.state as SessionState));
  const open = show ?? (todo.length ? "todo" : done.length ? "done" : "all");
  const rows = open === "todo" ? todo : open === "done" ? [...done].reverse() : items;
  return (
    <>
      <section className="campus-panel rec-panel" aria-label="Các buổi học">
        <div className="campus-panel-head"><h2>{todo.length ? `${todo.length} buổi chưa điểm danh` : done.length ? "Mọi buổi đã dạy đều đã điểm danh" : "Lớp chưa có buổi học nào diễn ra"}</h2></div>
        <div className="campus-quick" role="group" aria-label="Chọn buổi học">
          {([["todo", "Chưa điểm danh", todo.length], ["done", "Đã điểm danh", done.length], ["all", "Tất cả", items.length]] as const).map(([key, label, n]) =>
            <button key={key} type="button" aria-pressed={open === key} onClick={() => setShow(key)}>{label} <small>{n}</small></button>)}
        </div>
        {rows.length === 0 ? <Empty>{open === "todo" ? "Không còn buổi nào chờ điểm danh." : "Chưa có buổi nào."}</Empty> : (
          <ol className="rec-sessions">{rows.map(item => <li key={item.key}><SessionLine section={section} item={item} canRecord={list.data!.can_record} t={t} /></li>)}</ol>
        )}
      </section>
      {done.length > 0 && <TermTable sectionId={section.id} file={section.can.export} />}
    </>
  );
}

function SessionLine({ section, item, canRecord, t }: { section: ClassDetail; item: StaffSession; canRecord: boolean; t: ReturnType<typeof useT> }) {
  const counts = item.counts;
  const away = counts ? (["UNEXCUSED", "EXCUSED", "LATE"] as const).filter(key => counts[key] > 0).map(key => `${counts[key]} ${SHORT[key]}`) : [];
  const text = <>
    <span><strong>{sessionDay(item, t)}, {sessionTime(item)}</strong>
      <span>Tuần {item.week}{item.room && ` · ${item.room}`}{counts && ` · ${counts.PRESENT} có mặt${away.length ? `, ${away.join(", ")}` : ""}`}</span></span>
  </>;
  if (item.state === "CANCELLED" || item.state === "UPCOMING" || !item.state) {
    return <div className="rec-session" data-muted>{text}<span className="campus-pill">{item.state === "CANCELLED" ? "Đã hủy" : "Chưa đến"}</span></div>;
  }
  const may = canRecord && (item.state !== "OFFICE" || section.relation === "OFFICE");
  return (
    <Link href={sheetHref(section.id, item.key)} className="rec-session">{text}
      <span className="rec-session-do">{item.taken ? "Xem" : may ? "Điểm danh" : "Xem"}{!item.taken && item.state === "REASON" && may && <small>cần ghi lý do</small>}</span>
      <ChevronRight size={20} aria-hidden="true" /></Link>
  );
}

const CELL: Record<AttendanceState, [string, string]> = { PRESENT: ["✓", "Có mặt"], LATE: ["M", "Đi muộn"], EXCUSED: ["P", "Vắng có phép"], UNEXCUSED: ["K", "Vắng không phép"] };

/** Every session against every student. It scrolls inside itself; the page does not. */
function TermTable({ sectionId, file }: { sectionId: string; file: boolean }) {
  const [open, setOpen] = useState(false);
  const grid = useLoad(open ? `attendance-grid:${sectionId}` : null, () => classesApi.grid(sectionId));
  const taken = grid.data?.sessions.filter(s => s.taken) ?? [];
  return (
    <section className="campus-panel rec-panel" aria-label="Bảng điểm danh cả học kỳ">
      <div className="campus-folds">
        <details onToggle={event => setOpen(event.currentTarget.open)}>
          <summary><span><strong>Bảng điểm danh cả học kỳ</strong><small>Từng sinh viên qua các buổi đã điểm danh</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
          {grid.error || grid.forbidden ? <LoadError message={grid.error} denied={"Bạn không có quyền xem bảng này."} onRetry={grid.reload} /> : !grid.data ? <Loading label="Đang tải bảng điểm danh…" /> : (
            <div>
              <p className="campus-note">✓ có mặt, M đi muộn, P vắng có phép, K vắng không phép. Tỉ lệ vắng chỉ tính vắng không phép và số phút đi muộn đã ghi, trên {grid.data.by_timetable ? "tổng thời lượng theo thời khóa biểu" : "số giờ thiết kế của học phần"}; quá {grid.data.limit_pct}% là vi phạm ({grid.data.basis}).</p>
              {file && <p className="rec-file"><SaveFileButton path={classesApi.gridPath(sectionId)} plain>Tải bảng điểm danh (Excel)</SaveFileButton></p>}
              <div className="rec-grid" role="region" aria-label="Bảng điểm danh, cuộn ngang để xem thêm" tabIndex={0}>
                <table>
                  <thead><tr><th scope="col">Sinh viên</th><th scope="col">Vắng</th>{taken.map(s => <th key={s.key} scope="col">{dayMonth(s.starts_at)}</th>)}</tr></thead>
                  <tbody>{grid.data.items.map(row => (
                    <tr key={row.enrolment_id}>
                      <th scope="row"><span>{row.student_code}</span> {row.display_name}</th>
                      <td><AbsencePill absence={row.absence} />{row.absence.missed_minutes === 0 && "0%"}</td>
                      {taken.map(s => { const state = row.marks[s.key]; return (
                        <td key={s.key} data-state={state}>{state ? <abbr title={CELL[state][1]}>{CELL[state][0]}</abbr> : row.not_yet.includes(s.key) ? <abbr title="Chưa vào lớp">–</abbr> : ""}</td>); })}
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            </div>
          )}
        </details>
      </div>
    </section>
  );
}
