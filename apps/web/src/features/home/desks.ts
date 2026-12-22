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
  load: () => Promise<Figure[]>;
  sentence: (figures: Figure[], t: Translate) => string;
}

const one = (some: MessageKey, none: MessageKey) => ([first]: Figure[], t: Translate) => (first.n ? t(some, { n: first.n }) : t(none));

/** In order: a system administrator, who may see all of them, gets the queue of cases. */
export const DESKS: Desk[] = [
  {
    roles: ["SUPPORT_OFFICER", "SYSTEM_ADMIN"], feature: "staff", href: "/staff",
    title: "today.queue", open: "today.queueOpen", error: "today.queueError",
    load: async () => {
      const { counts, overdue } = await staffApi.queue({});
      return [
        { label: "today.queueNew", n: counts.SUBMITTED ?? 0 },
        { label: "today.queueActive", n: counts.IN_REVIEW ?? 0 },
        { label: "today.queueInfo", n: counts.NEED_INFO ?? 0 },
        { label: "today.queueLate", n: overdue, late: true },
      ];
    },
    sentence: ([fresh, active, , late], t) => (fresh.n + active.n ? t("today.staff", { n: fresh.n + active.n, late: late.n }) : t("today.staffClear")),
  },
  {
    roles: ["KNOWLEDGE_ADMIN"], feature: "knowledge", href: "/knowledge/quality",
    title: "today.gaps", open: "today.gapsOpen", error: "today.gapsError",
    load: async () => {
      const [quality, reports] = await Promise.all([answerQualityApi.report(30).catch(() => null), answerQualityApi.studentReports().catch(() => null)]);
      if (!quality && !reports) throw new Error("answer quality is not available");
      const numbers = loopNumbers(quality, reports);
      return [{ label: "today.gapsMissing", n: numbers.open }, { label: "today.gapsReported", n: numbers.reportsWeek }, { label: "today.gapsClosed", n: numbers.closedWeek }];
    },
    sentence: one("today.gapsSome", "today.gapsNone"),
  },
  {
    roles: ["TRAINING_OFFICER"], feature: "training", href: "/training",
    title: "today.office", open: "today.officeOpen", error: "today.officeError",
    load: async () => {
      const [withdrawals, years] = await Promise.all([trainingApi.withdrawals({ status: "PENDING" }), trainingApi.years()]);
      return [
        { label: "today.officeWithdrawals", n: withdrawals.length },
        { label: "today.officeDraft", n: years.filter(year => year.status === "DRAFT").length },
        { label: "today.officeSubmitted", n: years.filter(year => year.status === "SUBMITTED").length },
      ];
    },
    sentence: one("today.officeSome", "today.officeNone"),
  },
  {
    roles: ["ACADEMIC_BOARD"], feature: "trainingApprovals", href: "/training/approvals",
    title: "today.plans", open: "today.plansOpen", error: "today.plansError",
    load: async () => {
      const [waiting, years] = await Promise.all([trainingApi.approvals(), trainingApi.years()]);
      return [{ label: "today.plansWaiting", n: waiting.length }, { label: "today.plansApproved", n: years.filter(year => year.status === "APPROVED").length }];
    },
    sentence: one("today.plansSome", "today.plansNone"),
  },
];
