"use client";

// Sổ điểm of one class (Vietnamese only, a tool of the staff). The lecturer types, pastes a column or reads a file, always matched by
// student code; then hands the sheet in. The head of department or the training office answers, the training office publishes.
// Scores and letters come from the API: nothing is worked out here, a changed row shows its result after it is saved.
import React, { useEffect, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import Link from "@/components/shared/PageLink";
import { ChevronDown, PencilLine } from "lucide-react";
import { CheckedForm, Field, FilePick, SearchField } from "@/components/shared/fields";
import { gradesApi, type Appeal, type MarkRow, type MarkSheet as Sheet, type RecordProblem, type Standing } from "@/lib/records-api";
import { fullDate, whenIn } from "@/lib/vn-date";
import { useT } from "@/lib/i18n";
import { AppealsPanel } from "./Appeals";
import { ChangeForm } from "./ChangeForm";
import { SheetChanges } from "./GradeChange";
import { SheetPill } from "./SheetPill";
import { AbsencePill, Empty, Loading, LoadError, markText, matches, NOTE_MIN, REASON_MAX, RecordOutcome, SaveFileButton, useLoad, useRecordWrite, useUnsaved } from "./shared";

const MARK = /^(10([.,]0+)?|\d([.,]\d{1,20})?)$/; // an average copied from a spreadsheet has many digits: the API rounds it and says so
const OVER = 3, SEARCH_FROM = 15, NAMED = 5;
const cell = (enrolment: string, component: string) => `${enrolment}:${component}`;
const typed = (tenths: number | null | undefined) => tenths === null || tenths === undefined ? "" : markText(tenths);

export function MarkSheet({ sectionId, onChanged }: { sectionId: string; onChanged?: () => void }) {
  const sheet = useLoad(`marks:${sectionId}`, () => gradesApi.sheet(sectionId));
  // A reload that fails keeps the sheet on screen, and with it what was typed.
  const kept = useRef<Sheet | null>(null);
  const [appeal, setAppeal] = useState<Appeal | null>(null);
  if (sheet.data) kept.current = sheet.data;
  const data = sheet.data ?? (kept.current?.section.id === sectionId ? kept.current : null);
  if (sheet.forbidden || (sheet.error && !data)) return <LoadError message={sheet.error ?? "Bạn không có quyền xem bảng điểm của lớp này."} onRetry={sheet.reload} />;
  if (!data) return <Loading label="Đang tải bảng điểm…" />;
  const done = () => { sheet.reload(); onChanged?.(); };
  const row = appeal && data.items.find(item => item.enrolment_id === appeal.enrolment_id);
  return (
    <>
      {sheet.error && <LoadError message={sheet.error} onRetry={sheet.reload} />}
      <Progress sheet={data} onDone={done} />
      {data.can.propose_change && <AppealsPanel sectionId={sectionId} onPropose={setAppeal} />}
      {appeal && row && <ChangeForm sheet={data} row={row} ticket={appeal.ticket_code} onClose={() => setAppeal(null)} onDone={() => { setAppeal(null); done(); }} />}
      {!data.scheme ? null : !data.marks_visible ? <Waiting sheet={data} onDone={done} /> : <Marks key={sectionId} sheet={data} onDone={done} onReload={sheet.reload} />}
      <SheetChanges changes={data.changes} onDone={done} />
    </>
  );
}

const STEP: Record<Sheet["status"], (s: Sheet, when: (iso: string | null) => string) => string> = {
  DRAFT: s => `Giảng viên nhập điểm rồi gửi ${s.approver === "HEAD" ? "trưởng bộ môn" : "Phòng Đào tạo"} duyệt. Sinh viên chỉ thấy điểm sau khi Phòng Đào tạo công bố.`,
  RETURNED: () => "Bảng điểm được trả lại để sửa. Sửa xong thì gửi duyệt lần nữa.",
  SUBMITTED: (s, when) => `Đã gửi ${when(s.submitted_at)}, đang chờ ${s.approver === "HEAD" ? "trưởng bộ môn" : "Phòng Đào tạo"} duyệt.`,
  APPROVED: (s, when) => `Đã duyệt ${when(s.approved_at)}, đang chờ Phòng Đào tạo công bố.`,
  PUBLISHED: s => `Đã công bố ngày ${fullDate(s.published_at ?? "")}. Muốn sửa thì gửi đề nghị sửa điểm.`,
};

function Progress({ sheet, onDone }: { sheet: Sheet; onDone: () => void }) {
  const t = useT();
  const { can, scheme, section } = sheet;
  return (
    <section className="campus-panel rec-panel" aria-label="Tình trạng bảng điểm">
      <div className="campus-panel-head"><h2>Bảng điểm</h2><SheetPill status={sheet.status} /></div>
      <p className="campus-note">{STEP[sheet.status](sheet, iso => iso ? whenIn(iso, t) : "")}</p>
      {sheet.status === "RETURNED" && sheet.note && <div className="campus-alert" data-tone="warning"><p><strong>Lý do trả lại:</strong> {sheet.note}</p></div>}
      {!scheme ? (
        <Empty>Học phần chưa có cơ cấu điểm nên chưa nhập điểm được. {can.set_scheme
          ? <Link href={`/grades/approvals?tab=schemes&course=${encodeURIComponent(section.course_code)}`}>Đặt cơ cấu điểm</Link> : "Trưởng bộ môn hoặc Phòng Đào tạo đặt cơ cấu này."}</Empty>
      ) : (
        <p className="rec-weights">{scheme.components.map(c => <span key={c.key}>{c.label} <strong>{c.weight_pct}%</strong></span>)}
          {scheme.grading === "PASS" && <span>Chỉ tính đạt hoặc không đạt</span>}
          {can.set_scheme && <Link href={`/grades/approvals?tab=schemes&course=${encodeURIComponent(section.course_code)}`}>Xem cơ cấu điểm</Link>}</p>
      )}
      <Decision sheet={sheet} onDone={onDone} />
    </section>
  );
}

/** Approving, publishing and sending back, for the ones the API lets do it. */
export function Decision({ sheet, onDone }: { sheet: Sheet; onDone: () => void }) {
  const write = useRecordWrite();
  const [refusing, setRefusing] = useState(false);
  const { can, section } = sheet;
  if (!can.decide && !can.publish && !can.send_back) return null;
  const facts = [{ label: "Lớp", value: `${section.section_code}, ${section.course_name}` }, { label: "Sinh viên", value: String(sheet.total) }];
  const approve = async () => { if (await write.run(gradesApi.approve(section.id), { title: "Duyệt bảng điểm?", confirmLabel: "Duyệt bảng điểm", details: facts })) onDone(); };
  const publish = async () => { if (await write.run(gradesApi.publish(section.id), { title: "Công bố điểm cho sinh viên?", confirmLabel: "Công bố điểm", details: facts })) onDone(); };
  const back = async (reason: string) => {
    if (await write.run(gradesApi.sendBack(section.id, reason), { title: "Trả lại bảng điểm?", confirmLabel: "Trả lại", destructive: true, details: [...facts, { label: "Lý do", value: reason }] })) { setRefusing(false); onDone(); }
  };
  return (
    <>
      {refusing ? (
        <CheckedForm label="Trả lại bảng điểm" submit="Trả lại bảng điểm" danger busy={write.busy} onClose={() => setRefusing(false)} onSubmit={data => void back(String(data.get("reason")).trim())}>
          <Field wide label={`Lý do trả lại (ít nhất ${NOTE_MIN} ký tự)`} hint="Giảng viên đọc được lý do này."><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do trả lại" /></Field>
        </CheckedForm>
      ) : (
        <div className="rec-actions">
          {can.decide && <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void approve()}>Duyệt bảng điểm</button>}
          {can.publish && <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void publish()}>Công bố điểm</button>}
          {(can.decide || can.send_back) && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => setRefusing(true)}>Trả lại để sửa</button>}
        </div>
      )}
      <RecordOutcome write={write} />
    </>
  );
}

/** What the office and the head of department see before the sheet is handed in: how far it is, not the marks. */
function Waiting({ sheet, onDone }: { sheet: Sheet; onDone: () => void }) {
  return (
    <section className="campus-panel rec-panel" aria-label="Tiến độ nhập điểm">
      <h2>{sheet.complete}/{sheet.total} sinh viên đã đủ điểm</h2>
      <p className="campus-note">Giảng viên {sheet.section.lecturer_name ?? ""} đang nhập điểm. Điểm hiện ở đây sau khi bảng điểm được gửi duyệt.</p>
      {sheet.can.recognise && <Recognise sheet={sheet} onDone={onDone} />}
    </section>
  );
}

function Recognise({ sheet, onDone }: { sheet: Sheet; onDone: () => void }) {
  const write = useRecordWrite();
  const send = async (data: FormData) => {
    const on = data.get("recognised") === "yes", row = sheet.items.find(item => item.enrolment_id === data.get("student"));
    if (await write.run(gradesApi.recognise({ section_id: sheet.section.id, enrolment_id: String(data.get("student")), recognised: on, reason: String(data.get("reason")).trim() }),
      { title: on ? "Ghi công nhận tín chỉ?" : "Bỏ công nhận tín chỉ?", confirmLabel: on ? "Ghi công nhận" : "Bỏ công nhận", details: row ? [{ label: "Sinh viên", value: `${row.student_code} ${row.display_name ?? ""}` }] : undefined })) onDone();
  };
  return (
    <div className="campus-folds"><details>
      <summary><span><strong>Công nhận tín chỉ</strong><small>Sinh viên được miễn học phần này theo quyết định công nhận</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
      <div>
        <CheckedForm label="Công nhận tín chỉ" submit="Ghi lại" busy={write.busy} onEdit={write.clear} onSubmit={data => void send(data)}>
          <Field label="Sinh viên"><select name="student" required defaultValue=""><option value="" disabled>Chọn sinh viên</option>{sheet.items.map(row => <option key={row.enrolment_id} value={row.enrolment_id}>{row.student_code} {row.display_name}</option>)}</select></Field>
          <Field label="Việc cần ghi"><select name="recognised" defaultValue="yes"><option value="yes">Công nhận tín chỉ (điểm R)</option><option value="no">Bỏ công nhận đã ghi</option></select></Field>
          <Field wide label={`Căn cứ (ít nhất ${NOTE_MIN} ký tự)`}><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="căn cứ" placeholder="Ví dụ: Quyết định công nhận số…" /></Field>
        </CheckedForm>
        <RecordOutcome write={write} />
      </div>
    </details></div>
  );
}

interface Stand { standing: Standing; waiver: string }

function Marks({ sheet, onDone, onReload }: { sheet: Sheet; onDone: () => void; onReload: () => void }) {
  const write = useRecordWrite();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [stands, setStands] = useState<Record<string, Stand>>({});
  // What the server had when a cell was first changed here: it tells a save made elsewhere from our own change.
  const [bases, setBases] = useState<Record<string, string>>({});
  const [standBases, setStandBases] = useState<Record<string, Stand>>({});
  // The sheet a save was made from: the typed values stay until the new one has arrived.
  const [sent, setSent] = useState<Sheet | null>(null);
  const waiting = sent !== null, still = waiting || write.busy; // while it is saved the sheet takes nothing: all of it is read again after that
  const forget = () => { setDrafts({}); setStands({}); setBases({}); setStandBases({}); setSent(null); };
  useEffect(() => { if (sent && sheet !== sent) forget(); }, [sheet, sent]);
  const [words, setWords] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [said, setSaid] = useState("");
  const [changing, setChanging] = useState<MarkRow | null>(null);
  const table = useRef<HTMLTableElement>(null);
  const components = useMemo(() => sheet.scheme?.components ?? [], [sheet.scheme]);
  const { can, section, standings } = sheet;

  // Only what differs from the sheet on the server is sent, so a colleague's cell is never overwritten by an old one of ours.
  const changes = useMemo(() => {
    const marks = sheet.items.flatMap(row => components.flatMap(c => {
      const value = drafts[cell(row.enrolment_id, c.key)];
      return value === undefined || value.trim().replace(".", ",") === typed(row.marks?.[c.key]) ? [] : [{ enrolment_id: row.enrolment_id, component_key: c.key, value: value.trim() }];
    }));
    const held = sheet.items.flatMap(row => {
      const now = stands[row.enrolment_id];
      return !now || (now.standing === row.standing && now.waiver.trim() === (row.waiver ?? "")) ? [] : [{ enrolment_id: row.enrolment_id, standing: now.standing, waiver: now.waiver.trim() }];
    });
    return { marks, held, count: marks.length + held.length, rows: new Set([...marks, ...held].map(x => x.enrolment_id)) };
  }, [sheet.items, components, drafts, stands]);
  useUnsaved(changes.count > 0 && !waiting);
  const stoodAs = (standing: Standing, waiver: string) => `${standings[standing]}${waiver ? ` (${waiver})` : ""}`;
  const over = waiting ? [] : [
    ...changes.marks.flatMap(m => {
      const row = sheet.items.find(item => item.enrolment_id === m.enrolment_id)!, key = cell(m.enrolment_id, m.component_key), now = typed(row.marks?.[m.component_key]);
      return bases[key] === undefined || bases[key] === now ? [] : [{ key, now: now || "trống", text: `${row.student_code}, ${components.find(c => c.key === m.component_key)!.label}: ${now || "trống"} → ${m.value || "trống"}` }];
    }),
    ...changes.held.flatMap(h => {
      const row = sheet.items.find(item => item.enrolment_id === h.enrolment_id)!, base = standBases[h.enrolment_id];
      const standing = row.standing ?? "NORMAL", waiver = row.waiver ?? "";
      return !base || (base.standing === standing && base.waiver === waiver) ? [] : [{ key: h.enrolment_id, now: stoodAs(standing, waiver), text: `${row.student_code}, tình trạng: ${stoodAs(standing, waiver)} → ${stoodAs(h.standing, h.waiver)}` }];
    }),
  ];
  const overText = over.slice(0, NAMED).map(o => o.text).join("; ") + (over.length > NAMED ? ` và ${over.length - NAMED} ô khác` : "");
  const keepBases = (found: Record<string, string>) => setBases(now => ({ ...found, ...now }));
  const told = useMemo(() => write.problems.reduce<Record<string, RecordProblem[]>>((all, p) => p.ref ? { ...all, [p.ref]: [...(all[p.ref] ?? []), p] } : all, {}), [write.problems]);

  const rows = sheet.items.filter(row => matches(words, row.student_code, row.display_name));
  const inputs = (column: string) => Array.from(table.current?.querySelectorAll<HTMLInputElement>(`input[data-column="${column}"]`) ?? []);
  const move = (event: KeyboardEvent<HTMLInputElement>) => {
    const step = event.key === "ArrowUp" || (event.key === "Enter" && event.shiftKey) ? -1 : event.key === "ArrowDown" || event.key === "Enter" ? 1 : 0;
    if (!step) return;
    event.preventDefault();
    const column = inputs(event.currentTarget.dataset.column!);
    const next = column[column.indexOf(event.currentTarget) + step];
    next?.focus(); next?.select();
  };
  /** A column (or block) copied from a spreadsheet fills the cells downwards from the one it is pasted into. */
  const paste = (event: ClipboardEvent<HTMLInputElement>, row: MarkRow, key: string) => {
    const block = event.clipboardData.getData("text").replace(/\r/g, "").replace(/\n$/, "").split("\n").map(line => line.split("\t"));
    if (block.length === 1 && block[0].length === 1) return;
    event.preventDefault();
    if (still) return;
    const from = rows.indexOf(row), column = components.findIndex(c => c.key === key), filled: Record<string, string> = {}, had: Record<string, string> = {};
    block.forEach((line, down) => line.forEach((value, right) => {
      const target = rows[from + down], component = components[column + right];
      if (target && component && target.standing !== "RECOGNISED") {
        const to = cell(target.enrolment_id, component.key);
        filled[to] = value.trim();
        had[to] = typed(target.marks?.[component.key]);
      }
    }));
    keepBases(had);
    setDrafts(now => ({ ...now, ...filled }));
    const lost = block.reduce((n, line) => n + line.length, 0) - Object.keys(filled).length;
    setSaid(`Đã dán ${Object.keys(filled).length} điểm từ dòng ${row.no}${lost > 0 ? `; ${lost} ô nằm ngoài bảng nên bỏ qua` : ""}. Hãy đối chiếu trước khi lưu.`);
  };

  const wrong = changes.marks.filter(m => m.value && !MARK.test(m.value));
  const save = async () => {
    if (wrong.length) { inputs(wrong[0].component_key).find(input => input.dataset.row === wrong[0].enrolment_id)?.focus(); setSaid(`${wrong.length} ô chưa đúng: điểm từ 0 đến 10, ví dụ 8,5.`); return; }
    if (await write.run(gradesApi.save({ section_id: section.id, revision: sheet.revision, marks: changes.marks, standings: changes.held }),
      { title: "Lưu điểm?", confirmLabel: "Lưu điểm", ...(over.length ? { details: [{ label: "Ghi đè", value: overText }] } : {}) })) {
      setSent(sheet); setSaid(""); onDone();
    }
  };
  const read = async () => {
    if (file && await write.run(gradesApi.fromFile(section.id, sheet.revision, file), { title: "Nhập điểm từ tệp?", confirmLabel: "Nhập điểm" })) { setFile(null); forget(); onDone(); }
  };
  const share = async () => { if (await write.run(gradesApi.share(section.id), { title: "Cho sinh viên xem điểm quá trình?", confirmLabel: "Cho xem" })) onDone(); };
  const submit = async () => { if (await write.run(gradesApi.submit(section.id), { title: "Gửi duyệt bảng điểm?", confirmLabel: "Gửi duyệt", details: [{ label: "Lớp", value: `${section.section_code}, ${section.course_name}` }] })) onDone(); };

  return (
    <>
      <section className="campus-panel rec-panel" aria-label="Điểm của lớp">
        <div className="campus-panel-head"><h2>{can.edit ? `${sheet.complete}/${sheet.total} sinh viên đã đủ điểm` : `Điểm của ${sheet.total} sinh viên`}</h2>
          <SaveFileButton path={gradesApi.exportPath(section.id)} plain>{can.edit ? "Tải bảng để nhập trong Excel" : "Tải bảng điểm"}</SaveFileButton></div>
        {can.edit && <p className="campus-note">Phím Enter hoặc mũi tên xuống để sang sinh viên tiếp theo. Có thể dán cả một cột điểm chép từ Excel.</p>}
        {sheet.items.length >= SEARCH_FROM && <SearchField label="Tìm sinh viên" value={words} placeholder="Mã sinh viên hoặc họ tên" onChange={setWords} />}
        {sheet.items.length === 0 ? <Empty>Lớp chưa có sinh viên.</Empty> : rows.length === 0 ? <Empty>Không có sinh viên nào khớp.</Empty> : (
          <table ref={table} className="campus-table campus-rows rec-marks">
            <thead><tr><th scope="col">STT</th><th scope="col">Mã sinh viên</th><th scope="col">Họ và tên</th>
              {components.map(c => <th key={c.key} scope="col" data-num>{c.label}<small>{c.weight_pct}%</small></th>)}
              <th scope="col">Tình trạng</th><th scope="col" data-num>Điểm HP</th><th scope="col">Điểm chữ</th>{can.propose_change && <th scope="col"><span className="sr-only">Sửa điểm</span></th>}</tr></thead>
            <tbody>{rows.map(row => {
              const stand = stands[row.enrolment_id] ?? { standing: row.standing ?? "NORMAL", waiver: row.waiver ?? "" };
              const fixed = row.standing === "RECOGNISED", name = `${row.student_code} ${row.display_name ?? ""}`;
              const asks = row.absence?.level === OVER && stand.standing !== "ABSENCE_F" && !fixed;
              const problems = told[row.enrolment_id] ?? [], dirty = changes.rows.has(row.enrolment_id);
              const set = (part: Partial<Stand>) => {
                setStandBases(now => ({ [row.enrolment_id]: { standing: row.standing ?? "NORMAL", waiver: row.waiver ?? "" }, ...now }));
                setStands(now => ({ ...now, [row.enrolment_id]: { ...stand, ...part } }));
              };
              const heldElsewhere = over.find(o => o.key === row.enrolment_id);
              return (
                <tr key={row.enrolment_id} data-problem={problems.length > 0 || undefined}>
                  <td className="rec-no">{row.no}</td><td className="rec-code">{row.student_code}</td>
                  <th scope="row">{row.display_name ?? "Chưa có tên"}{row.class_code && <small>{row.class_code}</small>}
                    {problems.map((p, index) => <small key={index} className="campus-field-error">{p.message}</small>)}</th>
                  {components.map(c => {
                    const key = cell(row.enrolment_id, c.key), value = drafts[key] ?? typed(row.marks?.[c.key]);
                    const bad = (value.trim() !== "" && !MARK.test(value.trim())) || problems.some(p => p.component_key === c.key);
                    const elsewhere = over.find(o => o.key === key);
                    return <td key={c.key} data-label={`${c.label} (${c.weight_pct}%)`} data-num>{can.edit && !fixed
                      ? <input inputMode="decimal" autoComplete="off" maxLength={24} value={value} readOnly={still} aria-label={`${c.label}, ${name}`} aria-invalid={bad || undefined} data-column={c.key} data-row={row.enrolment_id}
                          onChange={event => { setSaid(""); keepBases({ [key]: typed(row.marks?.[c.key]) }); setDrafts(now => ({ ...now, [key]: event.target.value })); }} onKeyDown={move} onPaste={event => paste(event, row, c.key)} onFocus={event => event.currentTarget.select()} />
                      : markText(row.marks?.[c.key])}{elsewhere && <small className="campus-warn">đang lưu {elsewhere.now}</small>}</td>;
                  })}
                  <td data-label="Tình trạng" className="rec-stand">{can.edit && !fixed
                    ? <select aria-label={`Tình trạng điểm, ${name}`} disabled={still} value={stand.standing} onChange={event => set({ standing: event.target.value as Standing })}>
                        {(Object.keys(standings) as Standing[]).filter(key => key !== "RECOGNISED" && (key !== "ABSENCE_F" || !row.absence || row.absence.level === OVER || row.standing === "ABSENCE_F")).map(key => <option key={key} value={key}>{standings[key]}</option>)}</select>
                    : <span>{row.standing === "NORMAL" ? "Tính theo điểm" : standings[row.standing!]}</span>}
                    {heldElsewhere && <small className="campus-warn">đang lưu {heldElsewhere.now}</small>}
                    <AbsencePill absence={row.absence} />
                    {row.exam_room === "ABSENT" && <span className="campus-pill" data-tone="warning">Phòng thi ghi vắng</span>}
                    {row.exam_later && <span className="campus-pill" data-tone="info">Được hoãn thi</span>}
                    {asks && (can.edit
                      ? <Field label="Vắng quá mức cho phép: chọn điểm F, hoặc ghi lý do không áp dụng"><input value={stand.waiver} readOnly={still} maxLength={REASON_MAX} onChange={event => set({ waiver: event.target.value })} /></Field>
                      : row.waiver && <small>Không áp dụng điểm F: {row.waiver}</small>)}</td>
                  <td data-label="Điểm học phần" data-num>{dirty ? <small>{waiting ? "đang tải lại" : "chưa lưu"}</small> : <strong>{markText(row.score_x10)}</strong>}</td>
                  <td data-label="Điểm chữ">{dirty ? "" : <strong>{row.letter ?? "–"}</strong>}{(row.version ?? 1) > 1 && <small> đã sửa</small>}</td>
                  {can.propose_change && <td className="rec-row-do"><button type="button" className="campus-text-button" onClick={() => setChanging(row)}><PencilLine size={16} aria-hidden="true" />Đề nghị sửa<span className="sr-only"> điểm của {name}</span></button></td>}
                </tr>
              );
            })}</tbody>
          </table>
        )}
        {can.recognise && <Recognise sheet={sheet} onDone={onDone} />}
      </section>
      {can.edit && sheet.items.length > 0 && (
        <>
          <section className="campus-panel rec-panel" aria-label="Nhập điểm từ tệp">
            <div className="campus-folds"><details>
              <summary><span><strong>Nhập điểm từ tệp Excel</strong><small>Tải bảng ở trên về, điền điểm rồi chọn lại tệp. Điểm ghép theo mã sinh viên.</small></span><ChevronDown size={20} aria-hidden="true" /></summary>
              <div>
                <FilePick label="Tệp bảng điểm" name="file" accept=".xlsx,.csv" hint="Tệp .xlsx hoặc .csv, tối đa 1 MB, có cột “Mã sinh viên”." file={file} onFile={chosen => { setFile(chosen); write.clear(); }} />
                {changes.count > 0 && <p className="campus-note">Lưu {changes.count} chỗ đang sửa trong bảng trước, rồi mới nhập từ tệp.</p>}
                <button type="button" className="fluent-btn-secondary" disabled={!file || write.busy || changes.count > 0} onClick={() => void read()}>Đọc tệp</button>
              </div>
            </details></div>
          </section>
          <RecordOutcome write={write} />
          {write.error && !write.problems.length && <button type="button" className="campus-text-button" onClick={() => { write.clear(); onReload(); }}>Tải lại bảng điểm, giữ chỗ đang sửa</button>}
          {over.length > 0 && <div role="alert" className="campus-alert" data-tone="warning"><p><strong>Nơi khác vừa lưu, lưu tiếp sẽ ghi đè.</strong> {overText}.</p></div>}
          <div className="reg-bar rec-bar" role="group" aria-label="Lưu và gửi bảng điểm">
            <p aria-live="polite"><strong>{waiting ? "Đang tải lại…" : changes.count ? `${changes.count} chỗ chưa lưu` : "Đã lưu mọi điểm"}</strong><span className={said ? "rec-said" : undefined}>{said || (sheet.shared_at ? `Sinh viên xem được điểm quá trình từ ngày ${fullDate(sheet.shared_at)}` : `${sheet.complete}/${sheet.total} sinh viên đã đủ điểm`)}</span></p>
            {changes.count > 0 ? <button type="button" className="fluent-btn-primary" disabled={write.busy || waiting} onClick={() => void save()}>{write.busy ? "Đang lưu…" : "Lưu điểm"}</button> : <>
              {can.share && !sheet.shared_at && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => void share()}>Cho sinh viên xem điểm quá trình</button>}
              <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void submit()}>Gửi duyệt</button></>}
          </div>
        </>
      )}
      {changing && <ChangeForm sheet={sheet} row={changing} onClose={() => setChanging(null)} onDone={() => { setChanging(null); onDone(); }} />}
    </>
  );
}
