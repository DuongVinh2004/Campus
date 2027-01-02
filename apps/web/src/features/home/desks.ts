import { CalendarClock, CalendarRange, CalendarX2, ClipboardCheck, FileCheck2, FileUser, FolderOpen, MessageCircleQuestion, MessageSquareWarning, type LucideIcon } from "lucide-react";
import { answerQualityApi } from "@/lib/answer-quality-api";
import { staffApi, type Ticket } from "@/lib/campus-ops-api";
import type { MessageKey } from "@/lib/i18n";
import { vnDayMonth } from "@/lib/schedule-time";
import { appealWaits, classesApi, gradesApi, type SheetLine, type WaitingItem, type WaitingKind } from "@/lib/records-api";
import { examsApi, overviewApi, teachingApi } from "@/lib/study-api";
import { trainingApi } from "@/lib/training-api";
import type { Translate } from "@/lib/vn-date";
import { loopNumbers } from "../knowledge/GapLoopSummary";
import { dueText } from "../staff/due-text";

export interface Figure { label: MessageKey; n: number; late?: boolean; /** Where this number is dealt with, when that is not the page of the desk. */ href?: string }
/** One thing to do, named, with the address that opens it. */
export interface DeskItem { id: string; title: string; detail: string; href: string; tag?: string; late?: boolean; /** Where the things on a desk are not all of one kind. */ icon?: LucideIcon }
export interface DeskLoad { figures: Figure[]; items: DeskItem[] }

/** What waits for a person who works on other people's requests: the numbers on "Hôm nay", and the sentence above them. */
export interface Desk {
  /** Roles the API answers for these numbers; anyone else would get 403, so nothing is asked. */
  roles: string[];
  feature: string;
  title: MessageKey;
  open: MessageKey;
  href: string;
  icon: LucideIcon;
  error: MessageKey;
  /** What each number counts, known before the numbers are. */
  labels: MessageKey[];
  /** Heading of the list of what comes first. */
  work: MessageKey;
  /** The blue card already says that nothing waits: no list, rather than a list with nothing in it. */
  quiet?: boolean;
  /** `numbers` in the order of `labels`, or `figures` where what is counted depends on what waits. `open`: which other pages are switched on. */
  load: (open: OpenPages) => Promise<{ numbers?: number[]; figures?: Figure[]; items: DeskItem[] }>;
  sentence: (figures: Figure[], t: Translate) => string;
}

export interface OpenPages { classes: boolean; overview: boolean }

/** The numbers of a desk under their names, and the things to start with. */
export const loadDesk = async (desk: Desk, open: OpenPages): Promise<DeskLoad> => {
  const { numbers = [], figures, items } = await desk.load(open);
  return { figures: figures ?? desk.labels.map((label, i) => ({ label, n: numbers[i], late: label === "today.queueLate" })), items: items.slice(0, WORK_SHOWN) };
};
const WORK_SHOWN = 6;
/** What waits for the office beside the requests to withdraw, each where it is answered. */
const OFFICE_WORK: { kinds: WaitingKind[]; label: MessageKey; href: string }[] = [
  { kinds: ["TO_APPROVE", "TO_PUBLISH"], label: "today.officeSheets", href: "/grades/approvals" },
  { kinds: ["TO_CORRECT"], label: "today.officeChanges", href: "/grades/approvals" },
  { kinds: ["APPEALS_OFFICE", "APPEALS_ASSIGN"], label: "today.officeAppeals", href: "/grades/approvals" },
  { kinds: ["DEFERRALS"], label: "today.officeDeferrals", href: "/exams?tab=requests" },
  { kinds: ["TEACHING_REQUESTS"], label: "today.officeTeaching", href: "/teaching" },
];
/** At most this many of one kind, so that ten mark sheets do not hide the one student who asks to sit an exam later. */
const OF_A_KIND = 3;
/** The things behind those numbers, each by its name. Only a kind that has something waiting is asked for, and one that cannot be read
 *  leaves the others and the numbers as they are. */
async function officeItems(waiting: WaitingItem[]): Promise<DeskItem[]> {
  const read = <T,>(kinds: WaitingKind[], list: () => Promise<T>) => (waiting.some(item => kinds.includes(item.kind) && item.count) ? list().catch(() => null) : null);
  const [queue, appeals, later, teaching] = await Promise.all([
    read(["TO_APPROVE", "TO_PUBLISH", "TO_CORRECT"], gradesApi.queue), read(["APPEALS_OFFICE", "APPEALS_ASSIGN"], gradesApi.appeals), read(["DEFERRALS"], examsApi.requests), read(["TEACHING_REQUESTS"], teachingApi.all)]);
  const on = (day: string | null | undefined, word: string) => (day ? `${word} ${vnDayMonth(day)}` : undefined);
  const sheet = (what: string) => (row: SheetLine): DeskItem => ({
    id: row.id, icon: FileCheck2, title: row.course_name, detail: `${what} · ${row.section_code}`, href: `/classes?id=${encodeURIComponent(row.id)}&tab=grades`,
    tag: row.overdue ? "Quá hạn" : row.due_on ? on(`${row.due_on}T00:00:00+07:00`, "Hạn") : undefined, late: row.overdue });
  return [
    (later?.can_decide ? later.items : []).filter(item => item.status === "PENDING").map((item): DeskItem => ({
      id: item.id, icon: CalendarX2, title: item.display_name ?? item.student_code, detail: `Xin hoãn thi · ${item.course_name}`, href: "/exams?tab=requests", tag: on(item.starts_at, "Thi") })),
    [...(queue?.to_approve ?? []).map(sheet("Bảng điểm chờ duyệt")), ...(queue?.can_publish ? queue.to_publish : []).map(sheet("Bảng điểm chờ công bố"))],
    (queue?.changes ?? []).filter(item => item.can_decide || item.can_apply).map((item): DeskItem => ({
      id: item.id, icon: ClipboardCheck, title: item.display_name ?? item.student_code, detail: `Đề nghị sửa điểm · ${item.course_name}`, href: "/grades/approvals", tag: on(item.created_at, "Gửi") })),
    (appeals?.items ?? []).filter(item => item.section_id && appealWaits(item)).map((item): DeskItem => ({
      id: item.ticket_code, icon: MessageSquareWarning, title: item.display_name ?? item.student_code, detail: `Phúc khảo · ${item.course_name}`, href: "/grades/approvals", tag: on(item.created_at, "Gửi") })),
    (teaching?.can_decide ? teaching.items : []).filter(item => item.status === "PENDING").map((item): DeskItem => ({
      id: item.id, icon: CalendarClock, title: item.course_name, detail: `Xin nghỉ dạy · ${item.lecturer_name ?? item.section_code}`, href: "/teaching", tag: on(item.planned.starts_at, "Buổi") })),
  ].flatMap(rows => rows.slice(0, OF_A_KIND));
}
// Waiting for the student is not work for the officer, so those cases are not in the list.
const forOfficer = (item: Ticket) => item.status === "SUBMITTED" || item.status === "IN_REVIEW";
const bySoonest = (a: Ticket, b: Ticket) => (a.due_at ?? "9999").localeCompare(b.due_at ?? "9999");

const one = (some: MessageKey, none: MessageKey) => ([first]: Figure[], t: Translate) => (first.n ? t(some, { n: first.n }) : t(none));

/** In order: a system administrator, who may see all of them, gets the queue of cases. */
export const DESKS: Desk[] = [
  {
    roles: ["SUPPORT_OFFICER", "SYSTEM_ADMIN"], feature: "staff", href: "/staff", icon: FolderOpen,
    title: "today.queue", open: "today.queueOpen", error: "today.queueError",
    labels: ["today.queueNew", "today.queueActive", "today.queueInfo", "today.queueLate"],
    work: "today.queueWork",
    load: async () => {
      const { items, counts, overdue } = await staffApi.queue({});
      return {
        numbers: [counts.SUBMITTED ?? 0, counts.IN_REVIEW ?? 0, counts.NEED_INFO ?? 0, overdue],
        items: items.filter(forOfficer).sort(bySoonest).map(item => {
          const due = item.due_at ? dueText(item.due_at) : undefined;
          return { id: item.id, title: item.title, detail: `${item.owner_display} · ${item.code}`, href: `/staff?id=${encodeURIComponent(item.id)}`, tag: due?.text, late: due?.late };
        }),
      };
    },
    sentence: ([fresh, active, , late], t) => (fresh.n + active.n ? t(late.n ? "today.staff" : "today.staffOnTime", { n: fresh.n + active.n, late: late.n }) : t("today.staffClear")),
  },
  {
    roles: ["KNOWLEDGE_ADMIN"], feature: "knowledge", href: "/knowledge/quality", icon: MessageCircleQuestion,
    title: "today.gaps", open: "today.gapsOpen", error: "today.gapsError",
    labels: ["today.gapsMissing", "today.gapsReported", "today.gapsClosed"],
    work: "today.gaps",
    load: async () => {
      const [quality, reports] = await Promise.all([answerQualityApi.report(30).catch(() => null), answerQualityApi.studentReports().catch(() => null)]);
      if (!quality && !reports) throw new Error("answer quality is not available");
      const numbers = loopNumbers(quality, reports);
      const asked = (reports?.groups ?? []).filter(group => group.open !== false).sort((a, b) => b.count - a.count);
      return {
        numbers: [numbers.open, numbers.reportsWeek, numbers.closedWeek],
        items: asked.map(group => ({ id: group.question, title: group.question, detail: `${group.count} lần báo, gần nhất ${vnDayMonth(group.last_at)}`, href: "/knowledge/quality" })),
      };
    },
    sentence: one("today.gapsSome", "today.gapsNone"),
  },
  {
    roles: ["TRAINING_OFFICER"], feature: "training", href: "/training", icon: FileUser,
    title: "today.office", open: "today.officeOpen", error: "today.officeError",
    labels: ["today.officeSheets", "today.officeAppeals", "today.officeWithdrawals"],
    work: "today.officeWork", quiet: true,
    load: async ({ classes }) => {
      const [withdrawals, waiting] = await Promise.all([trainingApi.withdrawals({ status: "PENDING" }), classes ? classesApi.waiting() : []]); // one that fails fails the whole card: it must not say that nothing waits
      const all: Figure[] = [
        ...OFFICE_WORK.map(({ kinds, label, href }) => ({ label, href, n: waiting.reduce((sum, item) => sum + (kinds.includes(item.kind) ? item.count ?? 0 : 0), 0) })),
        { label: "today.officeWithdrawals", href: "/training?tab=queues", n: withdrawals.length },
      ];
      const some = all.filter(figure => figure.n > 0);
      return {
        figures: some.length ? some : all.filter(figure => (["today.officeSheets", "today.officeAppeals", "today.officeWithdrawals"] as MessageKey[]).includes(figure.label)),
        items: [...await officeItems(waiting), ...withdrawals.map(item => ({
          id: item.id, title: `${item.course_code}${item.student_code ? ` · ${item.student_code}` : ""}`, detail: `Xin rút bớt học phần: ${item.reason}`, href: "/training?tab=queues",
          tag: item.created_at ? `Gửi ${vnDayMonth(item.created_at)}` : undefined,
        }))],
      };
    },
    sentence: (figures, t) => { const n = figures.reduce((sum, figure) => sum + figure.n, 0); return n ? t("today.officeSome", { n }) : t("today.officeNone"); },
  },
  {
    roles: ["ACADEMIC_BOARD"], feature: "trainingApprovals", href: "/training/approvals", icon: CalendarRange,
    title: "today.plans", open: "today.plansOpen", error: "today.plansError",
    labels: ["today.plansWaiting", "today.weekCases", "today.weekSheets", "today.weekMakeup"],
    work: "today.plansWork", quiet: true,
    load: async ({ overview }) => {
      const [waiting, week] = await Promise.all([trainingApi.approvals(), overview ? overviewApi.week().catch(() => null) : null]);
      const href = "/overview";
      return {
        figures: [
          { label: "today.plansWaiting", n: waiting.length },
          ...(week?.cases ? [{ label: "today.weekCases" as const, n: week.cases.overdue, late: true, href }] : []),
          ...(week?.grades ? [{ label: "today.weekSheets" as const, n: week.totals.overdue, late: true, href }] : []),
          ...(week ? [{ label: "today.weekMakeup" as const, n: week.to_make_up, href }] : []),
        ],
        items: waiting.map(year => ({
          id: year.id, title: year.name, detail: `Mã ${year.code}`, href: "/training/approvals", tag: year.submitted_at ? `Trình ${vnDayMonth(year.submitted_at)}` : undefined,
        })),
      };
    },
    // No plan waits but the week has something late: the sentence says that, not that there is nothing.
    sentence: (figures, t) => {
      const late = figures.find(figure => figure.label === "today.weekCases")?.n;
      return !figures[0].n && late ? t("today.plansNoneLate", { n: late }) : one("today.plansSome", "today.plansNone")(figures, t);
    },
  },
];
