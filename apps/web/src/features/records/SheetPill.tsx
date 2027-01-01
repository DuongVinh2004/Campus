import React from "react";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/records";
import type { SheetStatus } from "@/lib/records-api";

const STATUS: Record<SheetStatus, { label: MessageKey; tone: string }> = {
  DRAFT: { label: "grd.stDraft", tone: "neutral" }, SUBMITTED: { label: "grd.stSubmitted", tone: "info" }, APPROVED: { label: "grd.stApproved", tone: "info" },
  PUBLISHED: { label: "grd.stPublished", tone: "success" }, RETURNED: { label: "grd.stReturned", tone: "danger" },
};

/** Where the mark sheet of a class is on its way from the lecturer to the students. */
export function SheetPill({ status }: { status: SheetStatus }) {
  const t = useT();
  return <span className="campus-pill" data-tone={STATUS[status].tone}>{t(STATUS[status].label)}</span>;
}
