import { answerQualityApi } from "@/lib/answer-quality-api";
import { staffApi } from "@/lib/campus-ops-api";
import type { MessageKey } from "@/lib/i18n";
import { trainingApi } from "@/lib/training-api";
import type { Translate } from "@/lib/vn-date";
import { loopNumbers } from "../knowledge/GapLoopSummary";

export interface Figure { label: MessageKey; n: number; late?: boolean }

/** What waits for a person who works on other people's requests: the numbers on "Hôm nay", and the sentence above them. */
export interface Desk {
  /** Roles the API answers for these numbers; anyone else would get 403, so nothing is asked. */
  roles: string[];
  feature: string;
  title: MessageKey;
  open: MessageKey;
  href: string;
  error: MessageKey;
  /** What each number counts, known before the numbers are. */
  labels: MessageKey[];
  load: () => Promise<number[]>;
  sentence: (figures: Figure[], t: Translate) => string;
}

/** The numbers of a desk under their names. */
export const loadFigures = async (desk: Desk): Promise<Figure[]> => {
  const numbers = await desk.load();
  return desk.labels.map((label, i) => ({ label, n: numbers[i], late: label === "today.queueLate" }));
};

const one = (some: MessageKey, none: MessageKey) => ([first]: Figure[], t: Translate) => (first.n ? t(some, { n: first.n }) : t(none));

/** In order: a system administrator, who may see all of them, gets the queue of cases. */
export const DESKS: Desk[] = [
  {
    roles: ["SUPPORT_OFFICER", "SYSTEM_ADMIN"], feature: "staff", href: "/staff",
    title: "today.queue", open: "today.queueOpen", error: "today.queueError",
    labels: ["today.queueNew", "today.queueActive", "today.queueInfo", "today.queueLate"],
    load: async () => {
      const { counts, overdue } = await staffApi.queue({});
      return [counts.SUBMITTED ?? 0, counts.IN_REVIEW ?? 0, counts.NEED_INFO ?? 0, overdue];
    },
    sentence: ([fresh, active, , late], t) => (fresh.n + active.n ? t("today.staff", { n: fresh.n + active.n, late: late.n }) : t("today.staffClear")),
  },
  {
    roles: ["KNOWLEDGE_ADMIN"], feature: "knowledge", href: "/knowledge/quality",
    title: "today.gaps", open: "today.gapsOpen", error: "today.gapsError",
    labels: ["today.gapsMissing", "today.gapsReported", "today.gapsClosed"],
    load: async () => {
      const [quality, reports] = await Promise.all([answerQualityApi.report(30).catch(() => null), answerQualityApi.studentReports().catch(() => null)]);
      if (!quality && !reports) throw new Error("answer quality is not available");
      const numbers = loopNumbers(quality, reports);
      return [numbers.open, numbers.reportsWeek, numbers.closedWeek];
    },
    sentence: one("today.gapsSome", "today.gapsNone"),
  },
  {
    roles: ["TRAINING_OFFICER"], feature: "training", href: "/training",
    title: "today.office", open: "today.officeOpen", error: "today.officeError",
    labels: ["today.officeWithdrawals", "today.officeDraft", "today.officeSubmitted"],
    load: async () => {
      const [withdrawals, years] = await Promise.all([trainingApi.withdrawals({ status: "PENDING" }), trainingApi.years()]);
      return [withdrawals.length, years.filter(year => year.status === "DRAFT").length, years.filter(year => year.status === "SUBMITTED").length];
    },
    sentence: one("today.officeSome", "today.officeNone"),
  },
  {
    roles: ["ACADEMIC_BOARD"], feature: "trainingApprovals", href: "/training/approvals",
    title: "today.plans", open: "today.plansOpen", error: "today.plansError",
    labels: ["today.plansWaiting", "today.plansApproved"],
    load: async () => {
      const [waiting, years] = await Promise.all([trainingApi.approvals(), trainingApi.years()]);
      return [waiting.length, years.filter(year => year.status === "APPROVED").length];
    },
    sentence: one("today.plansSome", "today.plansNone"),
  },
];
