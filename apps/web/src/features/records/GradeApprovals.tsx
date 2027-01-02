"use client";

// /grades/approvals (Vietnamese only): what waits for a decision, how far every class of the term is, and the marking schemes.
// The head of department sees the department, the training office everything. `?tab=` says which part is open.
import React, { useEffect, useRef, useState, type MutableRefObject } from "react";
import Link from "@/components/shared/PageLink";
import { useSearchParams } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { CheckedForm, Field, SearchField } from "@/components/shared/fields";
import { DateInput } from "@/components/shared/DateInput";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { gradesApi, type GradeChange, type GradeQueue, type SheetLine, type SheetStatus } from "@/lib/records-api";
import { roleGate, shellAllows, useShellActor } from "@/lib/shell-actor";
import { fullDate, whenIn } from "@/lib/vn-date";
import { AppealsList, useAppeals } from "./Appeals";
import { ChangeWhat, changeSide } from "./GradeChange";
import { SchemePanel } from "./SchemePanel";
import { SheetPill } from "./SheetPill";
import { Code } from "@/components/shared/Code";
import { Empty, Forbidden, Loading, LoadError, matches, NOTE_MIN, REASON_MAX, RecordOutcome, RecordsNote, TermSelect, useLoad, useOpenPart, useRecordWrite } from "./shared";

/** UAM grades.approve and grades.publish. */
const DECIDERS = ["DEPARTMENT_HEAD", "TRAINING_OFFICER"];
const TABS = [["todo", "Cần xử lý"], ["progress", "Tiến độ nhập điểm"], ["schemes", "Cơ cấu điểm"]] as const;
const WHO = "trưởng bộ môn và Phòng Đào tạo";

export function GradeApprovals() {
  const params = useSearchParams();
  const actor = useShellActor();
  const bar = useOpenPart(params.get("tab") ?? "todo", actor);
  const gate = roleGate(actor, DECIDERS);
  if (gate === "deny") return <Forbidden who={WHO} />;
  if (gate === "wait") return <Loading />;
  const tab = TABS.find(([key]) => key === params.get("tab"))?.[0] ?? "todo";
  return (
    <div className="tr-office rec">
      <nav ref={bar} aria-label="Các phần của trang duyệt điểm" className="campus-segments tr-tabs">
        {TABS.map(([key, label]) => <Link key={key} href={key === "todo" ? "/grades/approvals" : `/grades/approvals?tab=${key}`} scroll={false} aria-current={key === tab ? "page" : undefined}>{label}</Link>)}
      </nav>
      {tab === "schemes" ? <SchemePanel course={params.get("course")} office={shellAllows(actor, ["TRAINING_OFFICER"]) !== false} /> : <Queue tab={tab} />}
      <RecordsNote />
    </div>
  );
}

function Queue({ tab }: { tab: "todo" | "progress" }) {
  const [termId, setTermId] = useState("");
  const chosen = useRef(false); // the term was just changed: the part is rebuilt while it loads, so its select takes focus again
  const queue = useLoad(`grade-queue:${termId}`, () => gradesApi.queue(termId || undefined));
  const appeals = useAppeals(tab === "todo");
  if (queue.forbidden) return <Forbidden who={WHO} />;
  if (queue.error) return <LoadError message={queue.error} onRetry={queue.reload} />;
  // The appeals stand above the sheets: shown one after the other they would push the sheets down.
  if (!queue.data || (appeals?.loading && !appeals.data)) return <Loading label="Đang tải các bảng điểm…" />;
  return tab === "todo" ? <Todo data={queue.data} appeals={appeals && <AppealsList list={appeals} />} onDone={queue.reload} /> : <TermProgress key={queue.data.term_id} data={queue.data} chosen={chosen} onTerm={id => { chosen.current = true; setTermId(id); }} onDone={queue.reload} />;
}

function Todo({ data, appeals, onDone }: { data: GradeQueue; appeals: React.ReactNode; onDone: () => void }) {
  const { to_approve, to_publish, changes } = data;
  if (!to_approve.length && !to_publish.length && !changes.length) return <>{appeals}<Empty>Không có bảng điểm hay đề nghị sửa điểm nào đang chờ bạn.</Empty></>;
  return (
    <>
      {appeals}
      {to_approve.length > 0 && <Lines title={`${to_approve.length} bảng điểm chờ duyệt`} rows={to_approve} />}
      {to_publish.length > 0 && (data.can_publish ? <ToPublish key={to_publish.map(row => row.id).join()} rows={to_publish} onDone={onDone} />
        : <Lines title={`${to_publish.length} bảng điểm chờ Phòng Đào tạo công bố`} rows={to_publish} />)}
      {changes.length > 0 && (
        <section className="campus-panel rec-panel" aria-label="Đề nghị sửa điểm">
          <h2>{changes.length} đề nghị sửa điểm</h2>
          <ul className="campus-entries">{changes.map(change => <Change key={change.id} change={change} onDone={onDone} />)}</ul>
        </section>
      )}
    </>
  );
}

const sheetHref = (id: string) => `/classes?id=${encodeURIComponent(id)}&tab=grades`;

const TOGETHER = 40; // the API publishes this many classes in one go

/** Approved sheets: several are published with one confirmation, all of them or none. */
function ToPublish({ rows, onDone }: { rows: SheetLine[]; onDone: () => void }) {
  const write = useRecordWrite();
  const may = rows.filter(row => !row.second_person).slice(0, TOGETHER);
  const [picked, setPicked] = useState(() => new Set(may.map(row => row.id)));
  const title = `${rows.length} bảng điểm chờ công bố`;
  const flip = (id: string) => { write.clear(); setPicked(now => { const next = new Set(now); if (!next.delete(id)) next.add(id); return next; }); };
  const publish = async () => {
    if (await write.run(gradesApi.publishMany([...picked]), { title: `Công bố điểm của ${picked.size} lớp?`, confirmLabel: "Công bố điểm" })) onDone();
  };
  if (may.length < 2) return <Lines title={title} rows={rows} />;
  return (
    <Lines title={title} rows={rows} pick={row => <label className="rec-tick"><input type="checkbox" checked={picked.has(row.id)} disabled={row.second_person || (!picked.has(row.id) && picked.size >= TOGETHER)}
      aria-label={`Chọn lớp ${row.section_code}`} onChange={() => flip(row.id)} /></label>}>
      <div className="rec-actions"><button type="button" className="fluent-btn-primary" disabled={write.busy || !picked.size} onClick={() => void publish()}>Công bố {picked.size} lớp đã chọn</button></div>
      <RecordOutcome write={write} />
    </Lines>
  );
}

function Lines({ title, rows, pick, children }: { title: string; rows: SheetLine[]; pick?: (row: SheetLine) => React.ReactNode; children?: React.ReactNode }) {
  const t = useT();
  return (
    <section className="campus-panel rec-panel" data-one-save={pick && ""} aria-label={title}>
      <h2>{title}</h2>
      <ul className="rec-sessions">{rows.map(row => (
        <li key={row.id} className={pick && "rec-pick"}>{pick?.(row)}<Link plain href={sheetHref(row.id)} className="rec-session">
          <span><strong>{row.course_name}, lớp <Code>{row.section_code}</Code></strong><span>{row.lecturer_name ?? "Chưa có giảng viên"} · {row.student_count} sinh viên{row.approved_at ? ` · duyệt ${whenIn(row.approved_at, t)}` : row.submitted_at ? ` · gửi ${whenIn(row.submitted_at, t)}` : ""}{row.second_person && " · bạn đã nhập, gửi hoặc duyệt nên người khác công bố"}</span></span>
          <span className="rec-session-do" data-quiet>Mở bảng điểm</span><ChevronRight size={20} aria-hidden="true" /></Link></li>
      ))}</ul>
      {children}
    </section>
  );
}

function Change({ change, onDone }: { change: GradeChange; onDone: () => void }) {
  const write = useRecordWrite();
  const [refusing, setRefusing] = useState(false);
  const facts = [{ label: "Sinh viên", value: `${change.student_code} ${change.display_name ?? ""}` }, { label: "Điểm", value: `${changeSide(change.before)} thành ${changeSide(change.after)}` }];
  const decide = async (approve: boolean, note = "") => {
    if (await write.run(gradesApi.decideChange(change.id, approve, note), approve
      ? { title: "Duyệt đề nghị sửa điểm?", confirmLabel: "Duyệt đề nghị", details: facts }
      : { title: "Không duyệt đề nghị sửa điểm?", confirmLabel: "Không duyệt", destructive: true, details: [...facts, { label: "Lý do", value: note }] })) { setRefusing(false); onDone(); }
  };
  const apply = async () => { if (await write.run(gradesApi.applyChange(change.id), { title: "Áp dụng điểm đã sửa?", confirmLabel: "Áp dụng", details: facts })) onDone(); };
  return (
    <li className="campus-entry rec-leave">
      <ChangeWhat change={change} course={`${change.course_name}, lớp ${change.section_code}`} />
      {!refusing && (change.can_decide || change.can_apply) && (
        <span className="rec-actions">
          {change.can_decide && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void decide(true)}>Duyệt<span className="sr-only"> đề nghị của {change.display_name}</span></button>}
          {change.can_apply && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void apply()}>Áp dụng<span className="sr-only"> điểm của {change.display_name}</span></button>}
          {change.can_decide && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => setRefusing(true)}>Không duyệt<span className="sr-only"> đề nghị của {change.display_name}</span></button>}
        </span>
      )}
      {refusing && (
        <div className="campus-entry-form">
          <CheckedForm label="Không duyệt đề nghị sửa điểm" submit="Không duyệt" danger busy={write.busy} onClose={() => setRefusing(false)} onSubmit={form => void decide(false, String(form.get("note")).trim())}>
            <Field wide label={`Lý do không duyệt (ít nhất ${NOTE_MIN} ký tự)`} hint="Giảng viên đọc được lý do này."><textarea name="note" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do không duyệt" /></Field>
          </CheckedForm>
        </div>
      )}
      <RecordOutcome write={write} />
    </li>
  );
}

const STATUSES: SheetStatus[] = ["DRAFT", "RETURNED", "SUBMITTED", "APPROVED", "PUBLISHED"];
const SHOWN = 60, SEARCH_FROM = 8;

function TermProgress({ data, chosen, onTerm, onDone }: { data: GradeQueue; chosen: MutableRefObject<boolean>; onTerm: (id: string) => void; onDone: () => void }) {
  const t = useT();
  useEffect(() => { chosen.current = false; }, [chosen]);
  const [status, setStatus] = useState<SheetStatus | "LATE" | "">("");
  const [words, setWords] = useState("");
  const rows = data.progress;
  const late = rows.filter(row => row.overdue).length;
  const shown = rows.filter(row => (!status || (status === "LATE" ? row.overdue : row.status === status)) && matches(words, row.section_code, row.course_name, row.lecturer_name));
  const label: Record<SheetStatus, string> = { DRAFT: t("grd.stDraft"), RETURNED: t("grd.stReturned"), SUBMITTED: t("grd.stSubmitted"), APPROVED: t("grd.stApproved"), PUBLISHED: t("grd.stPublished") };
  return (
    <section className="campus-panel rec-panel" aria-label="Tiến độ nhập điểm">
      <h2>{rows.filter(row => row.status === "PUBLISHED").length}/{rows.length} lớp đã công bố điểm{late > 0 && `, ${late} lớp quá hạn`}</h2>
      <div className="tr-filters">
        <TermSelect terms={data.terms} value={data.term_id ?? ""} onChange={onTerm} autoFocus={chosen.current} />
        {rows.length >= SEARCH_FROM && <SearchField label="Tìm lớp" value={words} placeholder="Mã lớp, học phần hoặc giảng viên" onChange={setWords} />}
      </div>
      <DueDate data={data} onDone={onDone} />
      <div className="campus-quick" role="group" aria-label="Lọc theo tình trạng">
        <button type="button" aria-pressed={!status} onClick={() => setStatus("")}>Tất cả <small>{rows.length}</small></button>
        {late > 0 && <button type="button" aria-pressed={status === "LATE"} onClick={() => setStatus("LATE")}>Quá hạn <small>{late}</small></button>}
        {STATUSES.map(key => { const n = rows.filter(row => row.status === key).length; return n > 0 && <button key={key} type="button" aria-pressed={status === key} onClick={() => setStatus(key)}>{label[key]} <small>{n}</small></button>; })}
      </div>
      {shown.length === 0 ? <Empty>{rows.length ? "Không có lớp nào khớp." : "Học kỳ này chưa có lớp nào."}</Empty> : (
        <table className="campus-table campus-rows">
          <thead><tr><th scope="col">Lớp</th><th scope="col">Giảng viên</th><th scope="col">Hạn gửi điểm</th><th scope="col">Tình trạng</th></tr></thead>
          <tbody>{shown.slice(0, SHOWN).map(row => (
            <tr key={row.id}><th scope="row"><Link plain href={sheetHref(row.id)}>{row.course_name}</Link><small><Code>{row.section_code}</Code> · {row.student_count} sinh viên</small></th>
              <td data-label="Giảng viên">{row.lecturer_name ?? "Chưa có"}</td>
              <td data-label="Hạn gửi điểm">{row.due_on ? fullDate(row.due_on) : "Chưa có lịch thi"}{row.overdue && <small className="campus-warn">Quá hạn</small>}</td>
              <td data-label="Tình trạng"><SheetPill status={row.status} /></td></tr>
          ))}</tbody>
        </table>
      )}
      {shown.length > SHOWN && <p className="campus-note">Còn {shown.length - SHOWN} lớp. Lọc hoặc tìm để thấy.</p>}
    </section>
  );
}

/** The deadline only reminds: a sheet can still be handed in after it. */
function DueDate({ data, onDone }: { data: GradeQueue; onDone: () => void }) {
  const write = useRecordWrite();
  const [open, setOpen] = useState(false);
  const [day, setDay] = useState(data.due_on ?? "");
  const save = async (value: string) => {
    if (await write.run(gradesApi.setDue(data.term_id!, value), { title: value ? "Đặt hạn gửi điểm?" : "Bỏ hạn chung?", confirmLabel: value ? "Đặt hạn" : "Bỏ hạn chung" })) { setOpen(false); onDone(); }
  };
  return (
    <div className="rec-due">
      <p className="campus-note">{data.due_on ? `Hạn chung của học kỳ: ${fullDate(data.due_on)}.` : `Chưa đặt hạn chung: ứng dụng nhắc sau ${data.due_days} ngày làm việc kể từ ngày thi kết thúc học phần.`} Quá hạn chỉ nhắc, giảng viên vẫn gửi được.
        {data.can_publish && data.term_id && !open && <> <button type="button" className="campus-text-button" onClick={() => setOpen(true)}>{data.due_on ? "Đổi hạn chung" : "Đặt một hạn chung"}</button></>}</p>
      {open && (
        <CheckedForm label="Hạn gửi điểm" submit="Đặt hạn" busy={write.busy} onClose={() => setOpen(false)} onSubmit={() => void save(day)}>
          <Field label="Hạn gửi điểm của cả học kỳ"><DateInput required value={day} onChange={event => setDay(event.target.value)} /></Field>
        </CheckedForm>
      )}
      {open && data.due_on && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => void save("")}>Bỏ hạn chung, tính theo ngày thi</button>}
      <RecordOutcome write={write} />
    </div>
  );
}
