"use client";

// One exam: its rooms with everybody's number. A proctor sees their own room and writes who did not come; the training office also moves
// people between rooms and names the proctors.
import React, { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import Link from "next/link";
import { ArrowLeft, Printer } from "lucide-react";
import { CheckedForm, Field } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import { examsApi, type Candidate, type ExamList, type ExamRoom } from "@/lib/study-api";
import { termName } from "@/lib/training-api";
import { fullDate, slotText, whenIn } from "@/lib/vn-date";
import { Code } from "@/components/shared/Code";
import { Empty, KeepTyped, Loading, LoadError, NOTE_MIN, REASON_MAX, RecordOutcome, SaveFileButton, useLoad, useRecordWrite, useUnsaved } from "./shared";

export function ExamRoomSheet({ id }: { id: string }) {
  const t = useT();
  const found = useLoad(`exam:${id}`, () => examsApi.one(id));
  const [part, setPart] = useState<"proctors" | null>(null);
  // What the browser prints by itself is the copy for the door: only what a candidate needs to find the seat.
  const [forProctors, setForProctors] = useState(false);
  const printForProctors = () => {
    window.addEventListener("afterprint", () => setForProctors(false), { once: true });
    flushSync(() => setForProctors(true));
    window.print();
  };
  const top = <Link href="/exams" className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />Tất cả kỳ thi</Link>;
  if (found.error || found.forbidden) return <>{top}<LoadError missing={found.missing} message={found.error} denied={"Bạn không có quyền xem danh sách này."} onRetry={found.reload} /></>;
  if (!found.data) return <>{top}<Loading label="Đang tải danh sách…" /></>;
  const data = found.data;
  const people = data.rooms.flatMap(room => room.items);
  return (
    <>
      {top}
      <div className="rec-print-head" data-copy={forProctors ? "proctors" : "door"}><p><strong>DANH SÁCH DỰ THI</strong>{forProctors && " (bản của giám thị, không dán ở nơi công cộng)"}</p></div>
      <section className="campus-panel rec-panel" aria-label="Kỳ thi">
        <div className="campus-panel-head"><h2>{data.course_name}, lớp <Code>{data.section_code}</Code></h2><span className="campus-pill" data-tone={data.status === "PUBLISHED" ? "success" : undefined}>{data.status_label}</span></div>
        <p>{data.kind_label} · {slotText(data.starts_at, data.ends_at, t).replace(",", `/${fullDate(data.starts_at).slice(-4)},`)} · {termName({ name: data.term_name, year_code: data.year_code })}{data.note && `. ${data.note}`}</p>
        {data.stale.length > 0 && <div className="campus-alert" data-tone="warning"><div><strong>{data.can.arrange ? "Danh sách cần lập lại" : "Lịch thi đã đổi"}</strong><ul>{data.stale.map(line => <li key={line}>{line}</li>)}</ul></div></div>}
        {people.some(p => p.over_limit) && <p className="campus-note rec-not-on-door">Người vắng quá {data.limit_pct}% giờ học được đánh dấu để biết. Việc có được dự thi hay không do trường quyết định.</p>}
        {data.status && <div className="rec-actions">
          <button type="button" className="fluent-btn-secondary" onClick={() => window.print()}><Printer size={18} aria-hidden="true" />In bản dán cửa phòng</button>
          <button type="button" className="fluent-btn-secondary" onClick={printForProctors}><Printer size={18} aria-hidden="true" />In bản cho giám thị</button>
          <SaveFileButton path={examsApi.exportPath(id)}>Tải Excel</SaveFileButton>
          {data.can.arrange && part !== "proctors" && Date.parse(data.ends_at) > Date.now() && <button type="button" className="fluent-btn-secondary" onClick={() => setPart("proctors")}>Phân công giám thị</button>}
        </div>}
        {data.can.arrange && data.status && Date.parse(data.starts_at) > Date.now() && <Rebuild key={data.revision} data={data} onDone={found.reload} />}
        {part === "proctors" && <Proctors data={data} onClose={() => setPart(null)} onDone={() => { setPart(null); found.reload(); }} />}
      </section>
      {!data.status && <Empty>{Date.parse(data.starts_at) > Date.now() ? "Kỳ thi này chưa có danh sách. Chọn kỳ thi ở trang trước rồi bấm “Lập danh sách”." : "Kỳ thi đã diễn ra mà không lập danh sách ở đây nên không có số báo danh và người vắng thi."}</Empty>}
      {data.rooms.filter(room => room.items.length > 0).map(room => <Room key={`${room.room_code}:${room.revision}`} data={data} room={room} onDone={found.reload} />)}
    </>
  );
}

function Rebuild({ data, onDone }: { data: ExamList; onDone: () => void }) {
  const write = useRecordWrite();
  const [open, setOpen] = useState(false);
  const [renumber, setRenumber] = useState(false);
  if (!open) return <button type="button" className="campus-text-button rec-back" onClick={() => setOpen(true)}>Lập lại danh sách</button>;
  const send = async (form: FormData) => {
    const reason = String(form.get("reason") ?? "").trim();
    if (await write.run(examsApi.build({ exam_ids: [data.exam_id], renumber, ...(renumber ? { sort: String(form.get("sort")), prefix: String(form.get("prefix")).trim() } : {}), ...(reason ? { reason } : {}) }),
      { title: "Lập lại danh sách dự thi?", confirmLabel: "Lập lại" })) onDone();
  };
  return (
    <>
      <CheckedForm label="Lập lại danh sách" submit="Lập lại" busy={write.busy} onEdit={write.clear} onClose={() => setOpen(false)} onSubmit={form => void send(form)}>
        <fieldset className="campus-field" data-wide><legend>Số báo danh</legend><div className="rec-checks">
          <label><input type="radio" name="how" checked={!renumber} onChange={() => setRenumber(false)} /> Giữ số cũ, chỉ thêm và bớt người</label>
          <label><input type="radio" name="how" checked={renumber} onChange={() => setRenumber(true)} /> Đánh lại từ đầu</label></div></fieldset>
        {renumber && <Field label="Xếp theo"><select name="sort" defaultValue={data.sort}>{Object.entries(data.sorts).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>}
        {renumber && <Field label="Tiền tố số báo danh" hint="Chữ không dấu, số, gạch ngang. Có thể để trống."><input name="prefix" maxLength={10} pattern="[A-Za-z0-9\-]*" data-hint="chữ không dấu, số và gạch ngang" defaultValue={data.prefix} /></Field>}
        {data.status === "PUBLISHED" && <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field>}
        <KeepTyped />
      </CheckedForm>
      <RecordOutcome write={write} />
    </>
  );
}

function Room({ data, room, onDone }: { data: ExamList; room: ExamRoom; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const recorded = room.items.some(p => p.presence);
  const before = Object.fromEntries(room.items.filter(p => p.presence === "ABSENT").map(p => [p.student_code, p.note]));
  const [writing, setWriting] = useState(false);
  const [absent, setAbsent] = useState<Record<string, string>>(before);
  const table = useRef<HTMLTableElement>(null);
  useEffect(() => { if (writing) table.current?.querySelector<HTMLElement>("input")?.focus(); }, [writing]);
  const [moving, setMoving] = useState<Candidate | null>(null);
  const dirty = JSON.stringify(absent) !== JSON.stringify(before);
  useUnsaved(writing && dirty);
  const count = Object.keys(absent).length;
  const flip = (code: string) => { write.clear(); setAbsent(now => { const next = { ...now }; if (code in next) delete next[code]; else next[code] = ""; return next; }); };
  const save = async (form: FormData) => {
    const reason = String(form.get("reason") ?? "").trim();
    if (await write.run(examsApi.presence({ exam_id: data.exam_id, room_code: room.room_code, revision: room.revision, absent: Object.entries(absent).map(([student_code, note]) => ({ student_code, note })), ...(reason ? { reason } : {}) }),
      { title: `Lưu phòng ${room.room_code}: ${room.items.length - count} có mặt, ${count} vắng?`, confirmLabel: "Lưu" })) { setWriting(false); onDone(); }
  };
  const others = data.rooms.filter(r => r.room_code !== room.room_code && r.seats > r.items.length);
  const mayMove = data.can.arrange && Date.parse(data.starts_at) > Date.now() && others.length > 0;
  return (
    <section className="campus-panel rec-panel rec-exam-room" aria-label={`Phòng ${room.room_code}`}>
      <div className="campus-panel-head"><h2>Phòng <Code>{room.room_code}</Code></h2><span>{room.items.length} thí sinh{room.seats > 0 && `, ${room.seats} chỗ`}</span></div>
      <p className="rec-not-on-door">{room.proctors.length ? room.proctors.map(p => `${p.duty_label}: ${p.display_name ?? "tài khoản không còn"}`).join("; ") : "Chưa có giám thị"}{room.recorded_at && `. Đã ghi vắng thi ${whenIn(room.recorded_at, t)}`}</p>
      <CheckedForm label={`Vắng thi phòng ${room.room_code}`} submit="Lưu vắng thi" busy={write.busy} className={writing ? "" : "rec-plain-form"} onEdit={write.clear} onSubmit={form => void save(form)}>
        <div className="campus-field" data-wide>
          <table ref={table} className="campus-table campus-rows rec-candidates">
            <thead><tr><th scope="col">Số báo danh</th><th scope="col" className="rec-not-on-door">Mã sinh viên</th><th scope="col">Họ và tên</th><th scope="col">Lớp</th><th scope="col" className="rec-not-on-door">{writing ? "Vắng thi" : "Dự thi"}</th><th scope="col" className="rec-sign">Ký tên</th></tr></thead>
            <tbody>{room.items.map(p => (
              <tr key={p.student_code}>
                <td className="rec-code">{p.candidate_no}</td><td className="rec-code rec-not-on-door" data-label="Mã sinh viên">{p.student_code}</td>
                <th scope="row">{p.display_name ?? "Chưa có tên"}{p.deferred && <small className="campus-warn rec-not-on-door">Được hoãn thi</small>}{p.over_limit && <small className="campus-warn rec-not-on-door">Vắng quá {data.limit_pct}% giờ học</small>}</th>
                <td data-label="Lớp" data-empty={!p.class_code || undefined}><Code>{p.class_code}</Code></td>
                <td className="rec-not-on-door" data-label={writing ? "Vắng thi" : "Dự thi"}>{writing ? (
                  <span className="rec-absent"><label><input type="checkbox" checked={p.student_code in absent} onChange={() => flip(p.student_code)} /> Vắng<span className="sr-only"> thi, {p.display_name}</span></label>
                    {p.student_code in absent && <input aria-label={`Ghi chú về ${p.display_name}`} placeholder="Ghi chú" maxLength={200} value={absent[p.student_code]} onChange={event => setAbsent(now => ({ ...now, [p.student_code]: event.target.value }))} />}</span>
                ) : p.presence ? <span className="campus-pill" data-tone={p.presence === "ABSENT" ? "danger" : "success"}>{p.presence === "ABSENT" ? "Vắng" : "Có mặt"}</span> : mayMove ? <button type="button" className="campus-text-button" onClick={() => setMoving(p)}>Chuyển phòng<span className="sr-only"> cho {p.display_name}</span></button> : <span className="rec-share rec-not-yet">Chưa ghi</span>}
                  {!writing && p.note && <small>{p.note}</small>}</td>
                <td className="rec-sign" />
              </tr>
            ))}</tbody>
          </table>
        </div>
        {writing && data.can.arrange && recorded && <Field wide label={`Lý do sửa (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do sửa" /></Field>}
      </CheckedForm>
      {data.can.record && !writing && <button type="button" className="fluent-btn-primary rec-ask" onClick={() => setWriting(true)}>{recorded ? "Sửa người vắng thi" : "Ghi người vắng thi"}</button>}
      {writing && <button type="button" className="campus-text-button rec-ask" disabled={write.busy} onClick={() => { setAbsent(before); setWriting(false); write.clear(); }}>Thôi, không ghi</button>}
      {!data.can.record && data.status === "PUBLISHED" && data.why_not && <p className="campus-note rec-noprint">Ghi vắng thi: {data.why_not}</p>}
      <RecordOutcome write={write} />
      {moving && <Move data={data} person={moving} rooms={others} onClose={() => setMoving(null)} onDone={onDone} />}
    </section>
  );
}

function Move({ data, person, rooms, onClose, onDone }: { data: ExamList; person: Candidate; rooms: ExamRoom[]; onClose: () => void; onDone: () => void }) {
  const write = useRecordWrite();
  const send = async (form: FormData) => {
    const reason = String(form.get("reason") ?? "").trim();
    if (await write.run(examsApi.move({ exam_id: data.exam_id, student_code: person.student_code, room_code: String(form.get("room")), ...(reason ? { reason } : {}) }), { title: "Chuyển phòng thi?", confirmLabel: "Chuyển phòng" })) onDone();
  };
  return (
    <>
      <CheckedForm label="Chuyển phòng thi" title={`Chuyển ${person.student_code} ${person.display_name ?? ""}`} submit="Chuyển phòng" busy={write.busy} onClose={onClose} onSubmit={form => void send(form)}>
        <Field label="Sang phòng"><select name="room">{rooms.map(r => <option key={r.room_code} value={r.room_code}>{r.room_code}, còn {r.seats - r.items.length} chỗ</option>)}</select></Field>
        {data.status === "PUBLISHED" && <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field>}
      </CheckedForm>
      <RecordOutcome write={write} />
    </>
  );
}

function Proctors({ data, onClose, onDone }: { data: ExamList; onClose: () => void; onDone: () => void }) {
  const write = useRecordWrite();
  const rooms = data.rooms.filter(room => room.items.length > 0);
  const [chosen, setChosen] = useState<Record<string, string>>(() => Object.fromEntries(rooms.flatMap(room => room.proctors.map(p => [`${room.room_code}|${p.duty}`, p.subject_id]))));
  const save = async () => {
    const proctors = Object.entries(chosen).filter(([, who]) => who).map(([place, subject_id]) => { const at = place.lastIndexOf("|"); return { subject_id, room_code: place.slice(0, at), duty: place.slice(at + 1) }; });
    if (await write.run(examsApi.proctors(data.exam_id, data.revision, proctors), { title: "Lưu phân công giám thị?", confirmLabel: "Lưu phân công" })) onDone();
  };
  return (
    <>
      <CheckedForm label="Phân công giám thị" title="Phân công giám thị" note={`Nên có ${data.proctors_wanted} người mỗi phòng. Một người chỉ coi một phòng trong cùng giờ.`} submit="Lưu phân công" busy={write.busy} onEdit={write.clear} onClose={onClose} onSubmit={() => void save()}>
        {rooms.flatMap(room => Object.entries(data.duties).map(([duty, label]) => {
          const key = `${room.room_code}|${duty}`;
          return <Field key={key} label={`Phòng ${room.room_code}, ${label.toLowerCase()}`}><select value={chosen[key] ?? ""} onChange={event => setChosen(now => ({ ...now, [key]: event.target.value }))}>
            <option value="">Chưa phân công</option>{data.lecturers.map(p => <option key={p.subject_id} value={p.subject_id} disabled={Object.entries(chosen).some(([k, who]) => k !== key && who === p.subject_id)}>{p.display_name}{p.department_name ?? p.department_code ? ` (${p.department_name ?? p.department_code})` : ""}</option>)}</select></Field>;
        }))}
      </CheckedForm>
      <RecordOutcome write={write} />
    </>
  );
}
