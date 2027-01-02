"use client";

// /advising (Vietnamese only): the administrative classes a lecturer looks after ("giáo viên chủ nhiệm"), who in them needs attention, and one
// student's study record. The training office sees every class, assigns the advisors and reads the list of touched conditions.
import React, { useEffect, useRef, useState } from "react";
import Link from "@/components/shared/PageLink";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { CheckedForm, Field, SearchField } from "@/components/shared/fields";
import { progressApi, type AdvisedClass, type AdvisedStudent, type Lecturer } from "@/lib/study-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { termName } from "@/lib/training-api";
import { ProgrammeView, useConditionText } from "./ProgrammeView";
import { TranscriptView } from "./TranscriptView";
import { Code } from "@/components/shared/Code";
import { AbsencePill, Empty, Facts, Forbidden, Loading, LoadError, matches, NOTE_MIN, REASON_MAX, RecordOutcome, RecordsNote, SaveFileButton, useLoad, useNumbers, useOpenPart, useRecordWrite, KeepTyped } from "./shared";

/** UAM advising.view. */
const READERS = ["LECTURER", "TRAINING_OFFICER"];
const WHO = "cố vấn học tập và Phòng Đào tạo";
const classHref = (code: string) => `/advising?class=${encodeURIComponent(code)}`;
const studentHref = (code: string, from?: string | null) => `/advising?student=${encodeURIComponent(code)}${from ? `&class=${encodeURIComponent(from)}` : ""}`;

/** " · Kỹ thuật xây dựng": the programme without its cohort and the word "Chương trình", which the line has already; its code when it has no name. */
const programmeText = (name: string | null | undefined, code: string | null) => {
  const words = name?.replace(/\s*\(.*\)\s*$/u, "").replace(/^chương trình( đào tạo)?\s+/iu, "").replace(/[\s,]+(khóa\s*)?K?\d+$/iu, "").trim();
  return words ? ` · ${words}` : code ? ` · ngành ${code}` : "";
};

export function AdvisingHome() {
  const params = useSearchParams();
  const actor = useShellActor();
  const gate = roleGate(actor, READERS);
  if (gate === "deny") return <Forbidden who={WHO} />;
  if (gate === "wait") return <Loading />;
  const student = params.get("student"), code = params.get("class");
  return (
    <div className="tr-office rec">
      {student ? <Student key={student} code={student} from={code} /> : code ? <OneClass key={code} code={code} /> : <Classes tab={params.get("tab")} />}
      <RecordsNote />
    </div>
  );
}

function Classes({ tab }: { tab: string | null }) {
  const list = useLoad("advised", progressApi.classes);
  const [words, setWords] = useState("");
  const [bare, setBare] = useState(false);
  const [open, setOpen] = useState<string[]>([]); // a line with a form open stays, whatever is searched for: its words would go with it
  const bar = useOpenPart(tab ?? "classes", list.data);
  if (list.forbidden) return <Forbidden who={WHO} />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading label="Đang tải các lớp…" />;
  const { items, can_assign, lecturers } = list.data;
  const waiting = items.filter(item => !item.advisor || !item.advisor.active);
  const shown = items.filter(item => open.includes(item.class_code) || (!bare || waiting.includes(item)) && matches(words, item.class_code, item.advisor?.display_name));
  const parts = (
    <nav ref={bar} aria-label="Các phần của trang cố vấn" className="campus-segments tr-tabs">
      <Link href="/advising" aria-current={tab === "warnings" ? undefined : "page"} scroll={false}>Lớp</Link>
      <Link href="/advising?tab=warnings" aria-current={tab === "warnings" ? "page" : undefined} scroll={false}>Chạm điều kiện cảnh báo</Link>
    </nav>
  );
  if (tab === "warnings") return <>{parts}<Warnings /></>;
  return (
    <>
      {items.length > 0 && parts}
      <section className="campus-panel rec-panel" aria-label="Lớp hành chính">
        <h2>{can_assign ? `${items.length} lớp hành chính` : items.length ? `Bạn là cố vấn của ${items.length} lớp` : "Lớp bạn cố vấn"}</h2>
        {can_assign && waiting.length > 0 && <div className="campus-quick" role="group" aria-label="Lọc lớp">
          <button type="button" aria-pressed={!bare} onClick={() => setBare(false)}>Tất cả <small>{items.length}</small></button>
          <button type="button" aria-pressed={bare} onClick={() => setBare(true)}>Cần phân công <small>{waiting.length}</small></button>
        </div>}
        {items.length >= 8 && <SearchField label="Tìm lớp" value={words} placeholder="Mã lớp hoặc tên cố vấn" onChange={setWords} />}
        {items.length === 0 ? <Empty>Bạn chưa được phân công làm cố vấn của lớp nào. Phòng Đào tạo phân công việc này.</Empty> : shown.length === 0 ? <Empty>Không có lớp nào khớp.</Empty> : (
          <ul className="campus-entries">{shown.map(item => <ClassLine key={item.class_code} item={item} lecturers={lecturers} canAssign={can_assign} onDone={list.reload}
            onForm={on => setOpen(now => [...now.filter(code => code !== item.class_code), ...(on ? [item.class_code] : [])])} />)}</ul>
        )}
      </section>
    </>
  );
}

function ClassLine({ item, lecturers, canAssign, onDone, onForm }: { item: AdvisedClass; lecturers: Lecturer[]; canAssign: boolean; onDone: () => void; onForm: (open: boolean) => void }) {
  const write = useRecordWrite();
  const [form, setForm] = useState<"assign" | "end" | null>(null);
  const told = useRef(onForm); told.current = onForm;
  useEffect(() => { if (!form) return; told.current(true); return () => told.current(false); }, [form]); // also when another tab takes the list away
  const { advisor, class_code } = item;
  const assign = async (data: FormData) => {
    const who = lecturers.find(x => x.subject_id === data.get("who"));
    if (await write.run(progressApi.assign({ class_code, subject_id: String(data.get("who")), ...(advisor ? { reason: String(data.get("reason")).trim() } : {}) }),
      { title: `Phân công cố vấn lớp ${class_code}?`, confirmLabel: "Phân công", details: [{ label: "Cố vấn", value: who?.display_name ?? "" }] })) { setForm(null); onDone(); }
  };
  const end = async (data: FormData) => {
    if (await write.run(progressApi.end(class_code, String(data.get("reason")).trim()), { title: `Thôi phân công cố vấn lớp ${class_code}?`, confirmLabel: "Thôi phân công", destructive: true })) { setForm(null); onDone(); }
  };
  return (
    <li className="campus-entry rec-leave">
      <div className="campus-entry-what">
        <strong><Link href={classHref(class_code)}>Lớp <Code>{class_code}</Code></Link></strong>
        <span>{item.students} sinh viên{item.cohort && ` · khóa ${item.cohort}`}{programmeText(item.program_name, item.program_code)}</span>
        {canAssign && <span>{advisor ? `Cố vấn: ${advisor.display_name ?? "không rõ tên"}` : "Chưa có cố vấn"}</span>}
      </div>
      {advisor && !advisor.active && <span className="campus-pill" data-tone="warning">Tài khoản đang khóa, cần phân công lại</span>}
      {canAssign && !form && (
        <span className="rec-actions">
          <button type="button" className="fluent-btn-secondary" onClick={() => setForm("assign")}>{advisor ? "Đổi cố vấn" : "Phân công"}<span className="sr-only"> lớp {class_code}</span></button>
          {advisor && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setForm("end")}>Thôi phân công<span className="sr-only"> lớp {class_code}</span></button>}
        </span>
      )}
      {form && (
        <div className="campus-entry-form">
          <CheckedForm key={form} label={form === "assign" ? "Phân công cố vấn" : "Thôi phân công"} submit={form === "assign" ? "Phân công" : "Thôi phân công"} danger={form === "end"} busy={write.busy}
            onEdit={write.clear} onClose={() => { setForm(null); write.clear(); }} onSubmit={data => void (form === "assign" ? assign(data) : end(data))}>
            {form === "assign" && <Field wide label="Giảng viên"><select name="who" required defaultValue="" data-need="giảng viên"><option value="" disabled>Chọn giảng viên</option>
              {lecturers.filter(x => x.subject_id !== advisor?.subject_id).map(x => <option key={x.subject_id} value={x.subject_id}>{x.display_name}{x.department_name ?? x.department_code ? ` (${x.department_name ?? x.department_code})` : ""}{x.classes?.length ? `, đang phụ trách ${x.classes.join(", ")}` : ""}</option>)}</select></Field>}
            {(form === "end" || advisor) && <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field>}
          <KeepTyped /></CheckedForm>
        </div>
      )}
      <RecordOutcome write={write} />
    </li>
  );
}

const back = (href: string, text: string) => <Link href={href} className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />{text}</Link>;

function OneClass({ code }: { code: string }) {
  const { average } = useNumbers();
  const found = useLoad(`advised:${code}`, () => progressApi.one(code));
  const [only, setOnly] = useState(false);
  const [words, setWords] = useState("");
  const top = back("/advising", "Tất cả lớp");
  if (found.forbidden) return <>{top}<Forbidden who={WHO} /></>;
  if (found.error) return <>{top}<LoadError missing={found.missing} message={found.error} onRetry={found.reload} /></>;
  if (!found.data) return <>{top}<Loading label="Đang tải lớp…" /></>;
  const { items, advisor, can_edit_contact } = found.data;
  const noted = items.filter(item => item.attention > 0);
  const rows = (only ? noted : items).filter(item => matches(words, item.student_code, item.display_name));
  return (
    <>
      {top}
      <section className="campus-panel rec-panel" aria-label={`Lớp ${code}`}>
        <h2>Lớp {code}, {items.length} sinh viên</h2>
        {advisor && <p>Cố vấn: <strong>{advisor.display_name}</strong>{advisor.contact && `. Liên hệ: ${advisor.contact}`}</p>}
        {can_edit_contact && <Contact code={code} value={advisor?.contact ?? ""} onDone={found.reload} />}
        <div className="campus-quick" role="group" aria-label="Lọc sinh viên">
          <button type="button" aria-pressed={!only} onClick={() => setOnly(false)}>Cả lớp <small>{items.length}</small></button>
          <button type="button" aria-pressed={only} onClick={() => setOnly(true)}>Cần chú ý <small>{noted.length}</small></button>
        </div>
        {items.length >= 12 && <SearchField label="Tìm sinh viên" value={words} placeholder="Mã sinh viên hoặc họ tên" onChange={setWords} />}
        {rows.length === 0 ? <Empty>{words ? "Không có sinh viên nào khớp." : "Không có sinh viên nào cần chú ý."}</Empty> : (
          <table className="campus-table campus-rows rec-students">
            <thead><tr><th scope="col">Mã sinh viên</th><th scope="col">Họ và tên</th><th scope="col" data-num>TB tích lũy</th><th scope="col" data-num>Tín chỉ</th><th scope="col">Tình hình</th></tr></thead>
            <tbody>{rows.map(row => (
              <tr key={row.student_code}>
                <td className="rec-code">{row.student_code}</td>
                <th scope="row"><Link href={studentHref(row.student_code, code)}>{row.display_name ?? "Chưa có tên"}</Link></th>
                <td data-label="TB tích lũy" data-num>{average(row.average_x100)}</td>
                <td data-label="Tín chỉ" data-num>{row.earned_credits}{row.total_credits ? `/${row.total_credits}` : ""}</td>
                <td data-label="Tình hình"><Standing row={row} /></td>
              </tr>
            ))}</tbody>
          </table>
        )}
        <p className="campus-note">Mỗi lần mở danh sách hoặc hồ sơ đều được ghi nhật ký. “Chạm điều kiện” là theo số liệu ở đây và {found.data.basis}, không phải quyết định cảnh báo.</p>
      </section>
    </>
  );
}

function Standing({ row }: { row: AdvisedStudent }) {
  const notes = [row.absent_over > 0 && `vắng quá mức cho phép ở ${row.absent_over} lớp`, row.failed > 0 && `${row.failed} học phần chưa đạt`, row.behind > 0 && `${row.behind} học phần chậm`].filter(Boolean).join(", ");
  // "Không chạm" only when the figures were compared and none is touched; anything else says what is missing.
  const said = row.warning === "CLEAR" ? "Không chạm điều kiện" : row.warning === "OPEN" ? "Chưa đủ kết quả để xét" : row.warning === "UNKNOWN" ? "Chưa xét được" : "Chưa có kết quả học kỳ nào";
  return <>{row.warning === "TOUCHED" && <span className="campus-pill" data-tone="danger">Chạm điều kiện cảnh báo</span>} {notes && <span>{notes[0].toUpperCase() + notes.slice(1)}</span>} {row.warning !== "TOUCHED" && (!notes || row.warning !== "CLEAR") && <span className="rec-share">{said}</span>}</>;
}

function Contact({ code, value, onDone }: { code: string; value: string; onDone: () => void }) {
  const write = useRecordWrite();
  const [open, setOpen] = useState(false);
  if (!open) return <button type="button" className="fluent-btn-secondary rec-ask" onClick={() => setOpen(true)}>{value ? "Sửa cách liên hệ" : "Ghi cách sinh viên liên hệ với bạn"}</button>;
  const save = async (data: FormData) => {
    if (await write.run(progressApi.contact(code, String(data.get("contact")).trim()), { title: "Lưu cách liên hệ?", confirmLabel: "Lưu" })) { setOpen(false); onDone(); }
  };
  return (
    <>
      <CheckedForm label="Cách liên hệ" submit="Lưu" busy={write.busy} onEdit={write.clear} onClose={() => setOpen(false)} onSubmit={data => void save(data)}>
        <Field wide label="Cách liên hệ" hint="Cả lớp đọc được. Ví dụ: thứ Tư 14:00, phòng A1-301. Để trống nếu muốn bỏ."><input name="contact" maxLength={200} defaultValue={value} /></Field>
      <KeepTyped /></CheckedForm>
      <RecordOutcome write={write} />
    </>
  );
}

function Student({ code, from }: { code: string; from: string | null }) {
  const found = useLoad(`advised-student:${code}`, () => progressApi.student(code));
  const top = from ? back(classHref(from), `Lớp ${from}`) : back("/advising?tab=warnings", "Danh sách chạm điều kiện");
  if (found.forbidden) return <>{top}<Forbidden who={WHO} /></>;
  if (found.error) return <>{top}<LoadError missing={found.missing} message={found.error} onRetry={found.reload} /></>;
  if (!found.data) return <>{top}<Loading label="Đang mở hồ sơ học tập…" /></>;
  const { person, contact, programme, transcript, classes } = found.data;
  return (
    <>
      {top}
      <section className="campus-panel rec-panel" aria-label="Sinh viên">
        <h2>{person.display_name ?? "Chưa có tên"}</h2>
        <Facts items={[{ label: "Mã sinh viên", value: person.student_code }, { label: "Lớp", value: person.class_code || "Chưa có" }, { label: "Ngành, khóa", value: [person.program_code, person.cohort].filter(Boolean).join(", ") || "Chưa có" },
          { label: "Điện thoại", value: contact.phone || "Chưa có" }, { label: "Email cá nhân", value: contact.personal_email || "Chưa có" }]} />
        <p className="campus-note">Điện thoại và email do sinh viên tự khai, chưa được đối chiếu.</p>
      </section>
      {classes.length > 0 && (
        <section className="campus-panel rec-panel" aria-label="Lớp đang học">
          <h2>Lớp đang học</h2>
          <ul className="campus-lines">{classes.map(item => <li key={item.id}><strong>{item.course_name}</strong><span><Code>{item.section_code}</Code> · {item.credits} tín chỉ · {item.lecturer_name ?? "Chưa có giảng viên"}</span><AbsencePill absence={item.absence} /></li>)}</ul>
        </section>
      )}
      <ProgrammeView data={programme} />
      <h2 className="rec-part">Kết quả học tập</h2>
      <TranscriptView data={transcript} who={{ name: person.display_name, code: person.student_code, group: person.class_code }} />
    </>
  );
}

function Warnings() {
  const text = useConditionText();
  const list = useLoad("study-warnings", progressApi.warnings);
  const [words, setWords] = useState("");
  if (list.forbidden) return <Forbidden who={WHO} />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading label="Đang đối chiếu kết quả…" />;
  const { items, judged, waiting, unknown, basis } = list.data;
  const rows = items.filter(item => matches(words, item.student_code, item.display_name, item.class_code));
  return (
    <section className="campus-panel rec-panel" aria-label="Sinh viên chạm điều kiện cảnh báo">
      <div className="campus-panel-head"><h2>{items.length} sinh viên chạm điều kiện cảnh báo</h2>{items.length > 0 && <SaveFileButton path={progressApi.warningsPath} plain>Tải Excel</SaveFileButton>}</div>
      <p className="campus-note">Theo {basis}, học kỳ chính gần nhất đã có kết quả. Đã xét đủ {judged} sinh viên; {waiting} sinh viên còn học phần chưa công bố điểm{unknown > 0 && `; ${unknown} sinh viên chưa đối chiếu được với quy chế`}. Danh sách này để xem xét, hệ thống không ra quyết định và không báo cho sinh viên.</p>
      {items.length >= 8 && <SearchField label="Tìm sinh viên" value={words} placeholder="Mã, họ tên hoặc lớp" onChange={setWords} />}
      {rows.length === 0 ? <Empty>{items.length ? "Không có sinh viên nào khớp." : "Chưa có sinh viên nào chạm điều kiện."}</Empty> : (
        <ul className="rec-sessions">{rows.slice(0, 200).map(row => (
          <li key={row.student_code}><Link className="rec-session" href={studentHref(row.student_code)}>
            <span><strong>{row.student_code} {row.display_name}</strong><span>Lớp <Code>{row.class_code}</Code> · {termName({ name: row.term_name, year_code: row.year_code })}: {row.conditions.map(c => { const said = text(c); return `${said.name.toLowerCase()} ${said.value}`; }).join("; ")}{!row.complete && " (chưa đủ kết quả nhưng đã chắc chắn)"}</span></span>
            <span className="rec-session-do" data-quiet>Mở hồ sơ</span><ChevronRight size={20} aria-hidden="true" /></Link></li>
        ))}</ul>
      )}
      {rows.length > 200 && <p className="campus-note">Còn {rows.length - 200} sinh viên. Tìm để thu hẹp, hoặc tải Excel.</p>}
    </section>
  );
}
