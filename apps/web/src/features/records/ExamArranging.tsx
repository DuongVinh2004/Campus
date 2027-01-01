"use client";

// The training office's side of /exams: every exam of a term, making the lists for several at once and publishing them.
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Field, SearchField } from "@/components/shared/fields";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { examsApi, type ExamLine } from "@/lib/study-api";
import { slotText } from "@/lib/vn-date";
import { Code } from "@/components/shared/Code";
import { Empty, Forbidden, Loading, LoadError, matches, RecordOutcome, TermSelect, useLoad, useRecordWrite } from "./shared";

const TOGETHER = 40; // the API takes this many in one go
type Filter = "all" | "none" | "draft" | "stale" | "lacking";

/** The view stays while an exam is opened and closed again, until the page is loaded anew. */
const last: { past: boolean; filter: Filter } = { past: false, filter: "all" };

export function ExamArranging() {
  const t = useT();
  const [termId, setTermId] = useState("");
  const list = useLoad(`exams:${termId}`, () => examsApi.list(termId || undefined));
  if (list.forbidden) return <Forbidden who="Phòng Đào tạo" />;
  if (list.error) return <LoadError message={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading label={t("exm.loading")} />;
  return <Lists key={list.data.term_id} data={list.data} onTerm={setTermId} onDone={list.reload} />;
}

function Lists({ data, onTerm, onDone }: { data: Awaited<ReturnType<typeof examsApi.list>>; onTerm: (id: string) => void; onDone: () => void }) {
  const t = useT();
  const write = useRecordWrite();
  const now = Date.now();
  const [filter, setFilter] = useState<Filter>(last.filter);
  const [past, setPast] = useState(last.past);
  useEffect(() => { Object.assign(last, { past, filter }); }, [past, filter]);
  const [words, setWords] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState("NAME");
  const coming = data.items.filter(x => Date.parse(x.starts_at) > now);
  const rows = past ? data.items.filter(x => Date.parse(x.starts_at) <= now) : coming;
  const is: Record<Filter, (x: ExamLine) => boolean> = { all: () => true, none: x => !x.status, draft: x => x.status === "DRAFT", stale: x => x.stale!.length > 0, lacking: x => !!x.status && x.proctors_lacking! > 0 };
  const shown = rows.filter(x => is[filter](x) && matches(words, x.section_code, x.course_name));
  const chosen = coming.filter(x => picked.has(x.exam_id));
  const toBuild = chosen.filter(x => !x.status || (x.status === "DRAFT" && x.stale!.length > 0)), toPublish = chosen.filter(x => x.status === "DRAFT" && !x.stale!.length);
  const flip = (id: string) => { write.clear(); setPicked(old => { const next = new Set(old); if (!next.delete(id)) next.add(id); return next; }); };
  const sent = () => { setPicked(now => new Set([...now].filter(id => !picked.has(id)))); onDone(); }; // what was ticked meanwhile stays
  const build = async () => { if (await write.run(examsApi.build({ exam_ids: toBuild.map(x => x.exam_id), sort }), { title: `Lập danh sách cho ${toBuild.length} kỳ thi?`, confirmLabel: "Lập danh sách" })) sent(); };
  const publish = async () => { if (await write.run(examsApi.publish(toPublish.map(x => x.exam_id)), { title: `Công bố ${toPublish.length} danh sách?`, confirmLabel: "Công bố" })) sent(); };
  const chip = (key: Filter, label: string) => { const n = rows.filter(is[key]).length; return (n > 0 || key === "all" || key === filter) && <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label} <small>{n}</small></button>; };
  return (
    <section className="campus-panel rec-panel" aria-label="Danh sách dự thi">
      <h2>{coming.filter(x => x.status === "PUBLISHED").length}/{coming.length} kỳ thi sắp tới đã công bố danh sách</h2>
      <div className="tr-filters"><TermSelect terms={data.terms} value={data.term_id ?? ""} onChange={onTerm} />{data.items.length >= 8 && <SearchField label="Tìm lớp" value={words} placeholder="Mã lớp hoặc học phần" onChange={setWords} />}</div>
      <div className="campus-quick" role="group" aria-label="Lọc kỳ thi"><button type="button" aria-pressed={!past && filter === "all"} onClick={() => { setPast(false); setFilter("all"); }}>Sắp thi <small>{coming.length}</small></button>{!past && <>{chip("none", "Chưa lập")}{chip("draft", "Chưa công bố")}{chip("stale", "Cần lập lại")}{chip("lacking", "Thiếu giám thị")}</>}<button type="button" aria-pressed={past} onClick={() => { setPast(true); setFilter("all"); }}>Đã thi <small>{data.items.length - coming.length}</small></button></div>
      {shown.length === 0 && <Empty>Không có kỳ thi nào.</Empty>}
      <div className="contents" data-one-save>
      {shown.length > 0 && (
        <ul className="campus-entries">{shown.slice(0, 80).map(x => (
          <li key={x.exam_id} className="campus-entry rec-exam-line">
            {!past && <label className="rec-tick"><input type="checkbox" aria-label={`Chọn ${x.course_name}, lớp ${x.section_code}`} checked={picked.has(x.exam_id)} disabled={x.status === "PUBLISHED" || (!picked.has(x.exam_id) && picked.size >= TOGETHER)} onChange={() => flip(x.exam_id)} /></label>}
            <div className="campus-entry-what">
              <strong><Link href={`/exams?id=${encodeURIComponent(x.exam_id)}`}>{x.course_name}, lớp <Code>{x.section_code}</Code></Link></strong>
              <span>{x.kind_label} · {slotText(x.starts_at, x.ends_at, t)} · {x.rooms!.join(", ") || "chưa có phòng"}</span>
              <span>{x.students} sinh viên, {x.seats} chỗ{x.proctors_lacking! > 0 && ` · thiếu ${x.proctors_lacking} giám thị`}{past && x.recorded && ` · ${x.absent} vắng thi`}</span>
              {x.stale!.map(line => <small key={line} className="campus-warn">{line}</small>)}
            </div>
            <span className="campus-pill" data-tone={x.stale!.length ? "warning" : x.status === "PUBLISHED" ? "success" : x.status === "DRAFT" ? "info" : undefined}>{x.stale!.length ? "Cần lập lại" : x.status_label}</span>
          </li>
        ))}</ul>
      )}
      {shown.length > 80 && <p className="campus-note">Còn {shown.length - 80} kỳ thi. Lọc hoặc tìm để thấy.</p>}
      {!past && !chosen.length && shown.length > 0 && <p className="campus-note">Chọn các kỳ thi để lập hoặc công bố danh sách cùng lúc.</p>}
      {!past && chosen.length > 0 && (
        <div className="reg-bar rec-bar" role="group" aria-label="Lập và công bố">
          <p>Đã chọn {chosen.length} kỳ thi.</p>
          {toBuild.length > 0 && <Field label="Xếp theo"><select value={sort} onChange={event => setSort(event.target.value)}>{Object.entries(data.sorts ?? {}).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>}
          {toBuild.length > 0 && <button type="button" className={toPublish.length ? "fluent-btn-secondary" : "fluent-btn-primary"} disabled={write.busy} onClick={() => void build()}>Lập {toBuild.length} danh sách</button>}
          {toPublish.length > 0 && <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={() => void publish()}>Công bố {toPublish.length} danh sách</button>}
        </div>
      )}
      </div>
      <RecordOutcome write={write} />
    </section>
  );
}
