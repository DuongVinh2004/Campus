"use client";

// Phòng QLĐT workspace (plan section 7, "/training", items 1-9): one year and one term at a time, nine tabs.
import React, { useEffect, useState } from "react";
import { trainingApi, TERM_STATUS_LABEL, YEAR_STATUS_LABEL, type TrainingTerm, type TrainingYear } from "@/lib/training-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { Forbidden, Loading, LoadError, SimulatedNote, useLoad } from "./shared";
import { OverviewTab } from "./office/OverviewTab";
import { YearTab } from "./office/YearTab";
import { CatalogTab } from "./office/CatalogTab";
import { SectionsTab } from "./office/SectionsTab";
import { TimetableTab } from "./office/TimetableTab";
import { ExamsTab } from "./office/ExamsTab";
import { RoundsTab } from "./office/RoundsTab";
import { QueuesTab } from "./office/QueuesTab";
import { PublishTab } from "./office/PublishTab";

export const OFFICE_TABS = [
  { key: "overview", label: "Tổng quan" },
  { key: "year", label: "Năm học" },
  { key: "catalog", label: "Học phần, bộ môn, chương trình" },
  { key: "sections", label: "Lớp học phần" },
  { key: "timetable", label: "Thời khóa biểu" },
  { key: "exams", label: "Lịch thi" },
  { key: "rounds", label: "Các đợt" },
  { key: "queues", label: "Rút bớt, nguyện vọng" },
  { key: "publish", label: "Công bố, chốt" },
] as const;
export type OfficeTab = (typeof OFFICE_TABS)[number]["key"];

export interface OfficeContext {
  year: TrainingYear | null; terms: TrainingTerm[]; term: TrainingTerm | null; reload: () => void;
  /** After a school year was created: reload the list and select it. */
  onYearCreated?: (yearId: string) => void;
}

/** Same roles as the menu entry. Every account may read the published plan, so the API answering is no sign that this workspace is theirs. */
const OFFICE_ROLES = ["TRAINING_OFFICER", "SYSTEM_ADMIN"];

/** Value of the year select that opens the empty "create a school year" form. */
export const NEW_YEAR = "__new__";

export function TrainingOffice({ initialTab = "overview" }: { initialTab?: OfficeTab }) {
  const [tab, setTab] = useState<OfficeTab>(initialTab);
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
    if (!yearId && yearList.length) setYearId([...yearList].sort((a, b) => b.code.localeCompare(a.code))[0].id);
  }, [yearId, yearList]);
  useEffect(() => {
    if (termList.length && !termList.some(t => t.id === termId)) setTermId((termList.find(t => t.status !== "FINALIZED") ?? termList[0]).id);
  }, [termId, termList]);

  if (gate === "deny" || years.forbidden) return <Forbidden who="Phòng Quản lý đào tạo" />;
  const starting = years.data === null && !years.error;
  const reload = () => { years.reload(); terms.reload(); };
  const onYearCreated = (id: string) => { years.reload(); setYearId(id); setTermId(""); };
  const context: OfficeContext = { year, terms: termList, term, reload, onYearCreated };

  return (
    <div className="space-y-4">
      <SimulatedNote />
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">Năm học{" "}
          <select value={yearId} onChange={event => {
            setYearId(event.target.value); setTermId("");
            if (event.target.value === NEW_YEAR) setTab("year");
          }} disabled={!yearList.length && !creating}>
            {!yearList.length && !creating && <option value="">Chưa có năm học</option>}
            {yearList.map(y => <option key={y.id} value={y.id}>{y.code} · {YEAR_STATUS_LABEL[y.status]}</option>)}
            {creating && <option value={NEW_YEAR}>Năm học mới (chưa lưu)</option>}
            {!creating && !!yearList.length && <option value={NEW_YEAR}>+ Tạo năm học mới…</option>}
          </select>
        </label>
        <label className="text-sm">Học kỳ{" "}
          <select value={termId} onChange={event => setTermId(event.target.value)} disabled={!termList.length}>
            {!termList.length && <option value="">Chưa có học kỳ</option>}
            {termList.map(t => <option key={t.id} value={t.id}>{t.name || t.code} · {TERM_STATUS_LABEL[t.status]}</option>)}
          </select>
        </label>
      </div>
      {years.error && <LoadError message={years.error} onRetry={years.reload} />}
      <div role="tablist" aria-label="Việc của Phòng Đào tạo" className="flex flex-wrap gap-2">
        {OFFICE_TABS.map(item => (
          <button key={item.key} type="button" role="tab" id={`office-tab-${item.key}`} aria-controls="office-panel"
            aria-selected={tab === item.key} className={tab === item.key ? "fluent-btn-primary" : "fluent-btn-secondary"}
            onClick={() => setTab(item.key)}>{item.label}</button>
        ))}
      </div>
      <div role="tabpanel" id="office-panel" aria-labelledby={`office-tab-${tab}`}>
        {starting ? <Loading label="Đang tải kế hoạch năm học…" /> : <>
          {tab === "overview" && <OverviewTab {...context} />}
          {tab === "year" && <YearTab {...context} />}
          {tab === "catalog" && <CatalogTab />}
          {tab === "sections" && <SectionsTab {...context} />}
          {tab === "timetable" && <TimetableTab {...context} />}
          {tab === "exams" && <ExamsTab {...context} />}
          {tab === "rounds" && <RoundsTab {...context} />}
          {tab === "queues" && <QueuesTab {...context} />}
          {tab === "publish" && <PublishTab {...context} />}
        </>}
      </div>
    </div>
  );
}

export function NeedTerm({ term }: { term: TrainingTerm | null }) {
  return term ? null : <p className="campus-card text-sm" data-testid="empty">Chọn hoặc tạo một học kỳ ở thẻ Năm học trước.</p>;
}
