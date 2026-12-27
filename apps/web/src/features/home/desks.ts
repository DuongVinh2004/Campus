import { CalendarRange, FileUser, FolderOpen, MessageCircleQuestion, type LucideIcon } from "lucide-react";
import { answerQualityApi } from "@/lib/answer-quality-api";
import { staffApi, type Ticket } from "@/lib/campus-ops-api";
import type { MessageKey } from "@/lib/i18n";
import { vnDayMonth } from "@/lib/schedule-time";
import { trainingApi } from "@/lib/training-api";
import type { Translate } from "@/lib/vn-date";
import { loopNumbers } from "../knowledge/GapLoopSummary";
import { dueText } from "../staff/due-text";

export interface Figure { label: MessageKey; n: number; late?: boolean }
/** One thing to do, named, with the address that opens it. */
export interface DeskItem { id: string; title: string; detail: string; href: string; tag?: string; late?: boolean }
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
  /** What stands there when the list is empty, if not the common sentence. */
  none?: MessageKey;
  load: () => Promise<{ numbers: number[]; items: DeskItem[] }>;
  sentence: (figures: Figure[], t: Translate) => string;
}

/** The numbers of a desk under their names, and the things to start with. */
export const loadDesk = async (desk: Desk): Promise<DeskLoad> => {
  const { numbers, items } = await desk.load();
  return { figures: desk.labels.map((label, i) => ({ label, n: numbers[i], late: label === "today.queueLate" })), items: items.slice(0, WORK_SHOWN) };
};
const WORK_SHOWN = 6;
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
    labels: ["today.officeWithdrawals", "today.officeDraft", "today.officeSubmitted"],
    work: "today.officeWork", none: "today.officeWorkNone",
    load: async () => {
      const [withdrawals, years] = await Promise.all([trainingApi.withdrawals({ status: "PENDING" }), trainingApi.years()]);
      return {
        numbers: [withdrawals.length, years.filter(year => year.status === "DRAFT").length, years.filter(year => year.status === "SUBMITTED").length],
        items: withdrawals.map(item => ({
          id: item.id, title: `${item.course_code}${item.student_code ? ` · ${item.student_code}` : ""}`, detail: item.reason, href: "/training?tab=queues",
          tag: item.created_at ? `Gửi ${vnDayMonth(item.created_at)}` : undefined,
        })),
      };
    },
    sentence: one("today.officeSome", "today.officeNone"),
  },
  {
    roles: ["ACADEMIC_BOARD"], feature: "trainingApprovals", href: "/training/approvals", icon: CalendarRange,
    title: "today.plans", open: "today.plansOpen", error: "today.plansError",
    labels: ["today.plansWaiting", "today.plansApproved"],
    work: "today.plansWork",
    load: async () => {
      const [waiting, years] = await Promise.all([trainingApi.approvals(), trainingApi.years()]);
      return {
        numbers: [waiting.length, years.filter(year => year.status === "APPROVED").length],
        items: waiting.map(year => ({
          id: year.id, title: year.name, detail: `Mã ${year.code}`, href: "/training/approvals", tag: year.submitted_at ? `Trình ${vnDayMonth(year.submitted_at)}` : undefined,
        })),
      };
    },
    sentence: one("today.plansSome", "today.plansNone"),
  },
];
