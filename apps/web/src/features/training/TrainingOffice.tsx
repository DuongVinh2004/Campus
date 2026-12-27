"use client";

// Phòng QLĐT workspace (plan section 7, "/training", items 1-9): one year and one term at a time, nine tabs. The open tab
// is in the address (`?tab=`), so a reload or a shared link comes back to it.
import React, { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { trainingApi, TERM_STATUS_LABEL, YEAR_STATUS_LABEL, yearText, type TrainingTerm, type TrainingYear } from "@/lib/training-api";
import { Forbidden, Loading, LoadError, shortTerm, SimulatedNote, useLoad } from "./shared";
import { OverviewTab } from "./office/OverviewTab";
import { YearTab } from "./office/YearTab";
import { CatalogTab } from "./office/CatalogTab";
import { SectionsTab } from "./office/SectionsTab";
import { TimetableTab } from "./office/TimetableTab";
import { ExamsTab } from "./office/ExamsTab";
import { RoundsTab } from "./office/RoundsTab";
import { QueuesTab } from "./office/QueuesTab";
import { PublishTab } from "./office/PublishTab";
import { Field } from "@/components/shared/fields";
import { leaveBy } from "@/components/shared/unsaved";
import { OFFICE_TABS } from "@/lib/inner-pages";

export type OfficeTab = (typeof OFFICE_TABS)[number]["key"];

export interface OfficeContext {
  year: TrainingYear | null; terms: TrainingTerm[]; term: TrainingTerm | null; reload: () => void;
  /** After a school year was created: reload the list and select it. */
  onYearCreated?: (yearId: string) => void;
  /** After a draft year was taken away: reload the list and select the newest one left. */
  onYearDeleted?: (yearId: string) => void;
  onOpenTab: (tab: OfficeTab) => void;
}

/** Value of the year select that opens the empty "create a school year" form. */
export const NEW_YEAR = "__new__";

/** Same roles as the menu entry. Every account may read the published plan, so the API answering is no sign that this workspace is theirs. */
const OFFICE_ROLES = ["TRAINING_OFFICER", "SYSTEM_ADMIN"];

export function TrainingOffice({ initialTab = "overview" }: { initialTab?: OfficeTab }) {
  const [tab, setTab] = useState<OfficeTab>(initialTab);
  const bar = useRef<HTMLDivElement>(null);
  const askedYear = useRef("");
  const gate = roleGate(useShellActor(), OFFICE_ROLES);
  const years = useLoad(gate === "call" ? "years" : null, () => trainingApi.years());
  const [yearId, setYearId] = useState<string>("");
  const [termId, setTermId] = useState<string>("");
  const yearList = years.data ?? [];
  const creating = yearId === NEW_YEAR;
  const year = yearList.find(y => y.id === yearId) ?? null;
  const terms = useLoad(year ? `terms:${year.id}` : null, () => trainingApi.terms(year!.id));
  const termList = year ? terms.data ?? year.terms ?? [] : [];
  const term = termList.find(t => t.id === termId) ?? null;

  useEffect(() => {
    // A notification names the year and the term its request belongs to: the term in progress is not the one planned next.
    const asked = new URLSearchParams(window.location.search);
    const known = OFFICE_TABS.find(item => item.key === asked.get("tab"));
    if (known) setTab(known.key);
    askedYear.current = asked.get("year") ?? "";
    setYearId(askedYear.current);
    setTermId(asked.get("term") ?? "");
  }, []);
  useEffect(() => {
    const missing = !yearId || (yearId === askedYear.current && !yearList.some(y => y.id === yearId));
    if (missing && yearList.length) setYearId([...yearList].sort((a, b) => b.code.localeCompare(a.code))[0].id);
  }, [yearId, yearList]);
  useEffect(() => {
    if (termList.length && !termList.some(t => t.id === termId)) setTermId((termList.find(t => t.status !== "FINALIZED") ?? termList[0]).id);
  }, [termId, termList]);
  // On a phone the row of tabs scrolls sideways: the open one is brought into view.
  useEffect(() => {
    const open = bar.current?.querySelector<HTMLElement>("[aria-selected=true]");
    if (open && bar.current) bar.current.scrollLeft = open.offsetLeft - bar.current.clientWidth / 2 + open.offsetWidth / 2;
  }, [tab]);

  if (gate === "deny" || years.forbidden) return <Forbidden who="Phòng Đào tạo" />;
  const show = (next: OfficeTab) => {
    setTab(next);
    window.history.replaceState(null, "", next === "overview" ? window.location.pathname : `?tab=${next}`);
  };
  const openTab = (next: OfficeTab) => next === tab ? show(next) : void leaveBy(() => show(next)); // the panel goes, and with it a reason half written
  const onTabKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = OFFICE_TABS.findIndex(item => item.key === tab);
    const last = OFFICE_TABS.length - 1;
    const next = { ArrowRight: index === last ? 0 : index + 1, ArrowLeft: index === 0 ? last : index - 1, Home: 0, End: last }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    openTab(OFFICE_TABS[next].key);
    bar.current?.querySelectorAll<HTMLElement>("[role=tab]")[next]?.focus();
  };
  const reload = () => { years.reload(); terms.reload(); };
  const onYearCreated = (id: string) => { years.reload(); setYearId(id); setTermId(""); };
  const onYearDeleted = (id: string) => { askedYear.current = id; years.reload(); setTermId(""); };
  const context: OfficeContext = { year, terms: termList, term, reload, onYearCreated, onYearDeleted, onOpenTab: openTab };

  return (
    <div className="tr-office">
      <SimulatedNote />
      {(years.data || !years.error) && <div className="tr-context">
        <Field label="Năm học">
          <select value={yearId} onChange={event => {
            const id = event.target.value;
            void leaveBy(() => { setYearId(id); setTermId(""); if (id === NEW_YEAR) show("year"); });
          }}>
            {!yearList.length && !creating && <option value="">{years.data ? "Chưa có năm học" : "Đang tải…"}</option>}
            {yearList.map(y => <option key={y.id} value={y.id}>{yearText(y.code)} · {YEAR_STATUS_LABEL[y.status]}</option>)}
            <option value={NEW_YEAR}>{creating ? "Năm học mới, chưa lưu" : "Tạo năm học mới…"}</option>
          </select>
        </Field>
        {!creating && termList.length > 0 && (
          <Field label="Học kỳ">
            <select value={termId} onChange={event => { const id = event.target.value; if (tab === "year" || tab === "catalog") setTermId(id); else void leaveBy(() => setTermId(id)); }}>
              {termList.map(t => <option key={t.id} value={t.id}>{shortTerm(t.name || t.code)} · {TERM_STATUS_LABEL[t.status]}</option>)}
            </select>
          </Field>
        )}
      </div>}
      <div ref={bar} role="tablist" aria-label="Việc của Phòng Đào tạo" className="campus-segments tr-tabs" onKeyDown={onTabKey}>
        {OFFICE_TABS.map(item => (
          <button key={item.key} type="button" role="tab" id={`office-tab-${item.key}`} aria-controls="office-panel"
            aria-selected={tab === item.key} tabIndex={tab === item.key ? 0 : -1} onClick={() => openTab(item.key)}>{item.label}</button>
        ))}
      </div>
      <div role="tabpanel" id="office-panel" aria-labelledby={`office-tab-${tab}`} className="tr-panel">
        {!years.data && !years.error ? <Loading label="Đang tải kế hoạch năm học…" /> : years.error ? <LoadError message={years.error} onRetry={years.reload} /> : (
          <>
            {tab === "overview" && <OverviewTab {...context} />}
            {tab === "year" && <YearTab key={creating ? NEW_YEAR : yearId} {...context} />}
            {tab === "catalog" && <CatalogTab />}
            {tab === "sections" && <SectionsTab {...context} />}
            {tab === "timetable" && <TimetableTab {...context} />}
            {tab === "exams" && <ExamsTab {...context} />}
            {/* A term of its own each time: a round being corrected, or what became of a term made final, says nothing about the next one. */}
            {tab === "rounds" && <RoundsTab key={term?.id} {...context} />}
            {tab === "queues" && <QueuesTab key={term?.id} {...context} />}
            {tab === "publish" && <PublishTab key={term?.id} {...context} />}
          </>
        )}
      </div>
    </div>
  );
}
