import React from "react";
import { AlertCircle, Ban, CheckCircle2, Clock, Send, XCircle } from "lucide-react";
import type { TicketStatus } from "@/lib/campus-ops-api";
import { useT, type MessageKey } from "@/lib/i18n";
import { TICKET_TONE } from "@/lib/ticket-labels";

const STATUS: Record<TicketStatus, { label: MessageKey; icon: typeof Clock }> = {
  SUBMITTED: { label: "ticket.status.SUBMITTED", icon: Send },
  IN_REVIEW: { label: "ticket.status.IN_REVIEW", icon: Clock },
  NEED_INFO: { label: "ticket.status.NEED_INFO", icon: AlertCircle },
  RESOLVED: { label: "ticket.status.RESOLVED", icon: CheckCircle2 },
  REJECTED: { label: "ticket.status.REJECTED", icon: XCircle },
  CANCELLED: { label: "ticket.status.CANCELLED", icon: Ban },
};

/** The words of the office for the same two states: on the queue and its filters, the case, the figures and the choice under a reply. */
export const DESK_NEW = "Chờ tiếp nhận";
export const DESK_WAITING = "Chờ sinh viên bổ sung";

export const isOpenStatus = (status: TicketStatus): boolean => status === "SUBMITTED" || status === "IN_REVIEW" || status === "NEED_INFO";

/** Where a case stands, in the same words and colour on every page. `desk`: the office waits for the student, not the other way round.
 *  `plain`: in a long list, where only what is late may carry a coloured label. */
export function CaseStatus({ status, desk = false, plain = false }: { status: TicketStatus; desk?: boolean; plain?: boolean }) {
  const t = useT();
  const known = STATUS[status];
  const Icon = known?.icon ?? Clock;
  return (
    <span className="campus-pill" data-tone={TICKET_TONE[status] ?? "neutral"} data-plain={plain || undefined}>
      <Icon size={14} aria-hidden="true" />
      <span>{desk && status === "NEED_INFO" ? DESK_WAITING : desk && status === "SUBMITTED" ? DESK_NEW : known ? t(known.label) : status}</span>
    </span>
  );
}

/** Sent → in progress → outcome, so the student sees how far a case is without reading its history. */
export function CaseProgress({ status, taken = true }: { status: TicketStatus; /** False: withdrawn before anybody at the office took it up. */ taken?: boolean }) {
  const t = useT();
  const open = isOpenStatus(status);
  const steps = [
    t("case.sent"),
    ...(taken ? [status === "NEED_INFO" ? t("case.waitingYou") : t("ticket.status.IN_REVIEW")] : []),
    open ? t("case.outcome") : t(STATUS[status].label),
  ];
  const at = status === "SUBMITTED" ? 0 : open ? 1 : steps.length - 1;
  return (
    <ol className="case-progress" data-status={status} aria-label={t("case.progress")}>
      {steps.map((label, index) => (
        <li key={index} data-state={index < at || (index === at && !open) ? "done" : index === at ? "now" : "next"} aria-current={index === at ? "step" : undefined}><span>{label}</span></li>
      ))}
    </ol>
  );
}
