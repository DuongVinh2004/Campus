"use client";

// /exams. A student: number, room and requests to sit an exam later. A lecturer: the rooms they watch. The training office: the lists.
import React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useFeature } from "@/lib/features";
import { useT } from "@/lib/i18n";
import "@/lib/i18n/records";
import { examsApi, type OwnExam } from "@/lib/study-api";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { vnDayMonth } from "@/lib/schedule-time";
import { slotText, weekdayName } from "@/lib/vn-date";
import { ExamArranging } from "./ExamArranging";
import { ExamRequests } from "./ExamRequests";
import { ExamRoomSheet } from "./ExamRoomSheet";
import { Code } from "@/components/shared/Code";
import { Empty, Forbidden, Loading, LoadError, RecordsNote, useLoad, useOpenPart } from "./shared";

export function ExamsHome() {
  const t = useT();
  const params = useSearchParams();
  const actor = useShellActor();
  const defers = useFeature("exams.deferrals");
  const student = shellAllows(actor, ["STUDENT"]), office = shellAllows(actor, ["TRAINING_OFFICER"]), lecturer = shellAllows(actor, ["LECTURER"]);
  const tab = params.get("tab") === "requests" && defers && !lecturer ? "requests" : "exams", id = params.get("id");
  const bar = useOpenPart(tab, actor);
  if (student === undefined) return <Loading />;
  if (!student && !office && !lecturer) return <Forbidden who="sinh viên, giám thị và Phòng Đào tạo" />;
  return (
    <div className="tr-office rec">
      {defers && !id && (student || office) && (
        <nav ref={bar} aria-label={t("exm.parts")} className="campus-segments tr-tabs">
          <Link href="/exams" scroll={false} aria-current={tab === "exams" ? "page" : undefined}>{t(student ? "exm.mine" : "exm.lists")}</Link>
          <Link href="/exams?tab=requests" scroll={false} aria-current={tab === "requests" ? "page" : undefined}>{t("exm.requests")}</Link>
        </nav>
      )}
      {tab === "requests" ? <ExamRequests staff={!student} /> : student ? <MyExams /> : id ? <ExamRoomSheet key={id} id={id} /> : office ? <ExamArranging /> : <Watched />}
      <RecordsNote />
    </div>
  );
}

function MyExams() {
  const t = useT();
  const mine = useLoad("my-exams", examsApi.mine);
  if (mine.error || mine.forbidden) return <LoadError message={mine.error} denied={t("cls.notYours")} onRetry={mine.reload} />;
  if (!mine.data) return <Loading label={t("exm.loading")} />;
  const coming = mine.data.filter(exam => !exam.past), past = mine.data.filter(exam => exam.past);
  return (
    <>
      <section className="campus-panel rec-panel" aria-label={t("exm.coming")}><h2>{t("exm.coming")}</h2>{coming.length ? <ul className="campus-entries">{coming.map(exam => <Mine key={exam.exam_id} exam={exam} />)}</ul> : <Empty>{t("exm.none")}</Empty>}</section>
      {past.length > 0 && <section className="campus-panel rec-panel" aria-label={t("exm.past")}><div className="campus-folds"><details><summary><span><strong>{t("exm.past")} <small className="campus-count">{past.length}</small></strong></span><ChevronDown size={20} aria-hidden="true" /></summary><div><ul className="campus-entries">{past.map(exam => <Mine key={exam.exam_id} exam={exam} />)}</ul></div></details></div></section>}
    </>
  );
}

function Mine({ exam }: { exam: OwnExam }) {
  const t = useT();
  return (
    <li className="campus-entry rec-exam" data-muted={exam.past || exam.deferred || undefined}>
      <span className="campus-date-chip" aria-hidden="true"><small>{weekdayName(exam.starts_at, t)}</small><strong>{vnDayMonth(exam.starts_at)}</strong></span>
      <div className="campus-entry-what"><strong>{exam.course_name}</strong><span>{t(exam.kind === "FINAL" ? "cls.examFinal" : "cls.examMid")} · {slotText(exam.starts_at, exam.ends_at, t)}</span>{exam.note && <span>{exam.note}</span>}</div>
      {exam.deferred ? <span className="rec-share"><span className="campus-pill" data-tone="info">{t("exm.deferred")}</span> {!exam.past && t("exm.deferredNote")}</span> : <>
      {exam.moved && <span className="campus-warn">{t("exm.moved", { rooms: exam.rooms.join(", ") || "–" })}</span>}
      {exam.candidate_no ? <dl className="rec-seat"><div><dt>{t("exm.number")}</dt><dd>{exam.candidate_no}</dd></div>{!exam.moved && <div><dt>{t("exm.room")}</dt><dd><Code>{exam.room_code}</Code></dd></div>}</dl>
        : <span className="rec-share">{exam.published ? t("exm.notListed") : t("exm.notYet", { rooms: exam.rooms.join(", ") || "–" })}</span>}</>}
    </li>
  );
}

function Watched() {
  const t = useT();
  const list = useLoad("watched-exams", () => examsApi.list());
  if (list.error || list.forbidden) return <LoadError message={list.error} denied={t("cls.notYours")} onRetry={list.reload} />;
  if (!list.data) return <Loading label="Đang tải lịch coi thi…" />;
  const now = Date.now(), items = list.data.items;
  const coming = items.filter(exam => Date.parse(exam.ends_at) + 86_400_000 > now), past = items.filter(exam => !coming.includes(exam)).reverse();
  const lines = (rows: typeof items) => <ul className="rec-sessions">{rows.map(exam => (
    <li key={exam.exam_id}><Link className="rec-session" href={`/exams?id=${encodeURIComponent(exam.exam_id)}`}>
      <span><strong>Phòng <Code>{exam.room_code}</Code>: {exam.course_name}, lớp <Code>{exam.section_code}</Code></strong><span>{slotText(exam.starts_at, exam.ends_at, t)} · {exam.duty_label}</span>{exam.moved && <span className="campus-warn">Lịch thi đã đổi phòng ({exam.rooms?.join(", ") || "chưa có phòng"}). Chờ Phòng Đào tạo lập lại danh sách.</span>}</span>
      <span className="rec-session-do" data-quiet>Mở danh sách</span><ChevronRight size={20} aria-hidden="true" /></Link></li>
  ))}</ul>;
  return (
    <>
      <section className="campus-panel rec-panel" aria-label="Phòng thi của bạn"><h2>Phòng thi bạn coi</h2>{coming.length ? lines(coming) : <Empty>Bạn chưa có phòng thi nào sắp tới.</Empty>}</section>
      {past.length > 0 && <section className="campus-panel rec-panel" aria-label="Đã coi"><h2>Đã qua</h2>{lines(past)}</section>}
    </>
  );
}
