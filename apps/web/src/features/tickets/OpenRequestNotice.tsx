"use client";

import React, { useEffect, useState } from "react";
import { Info } from "lucide-react";
import { useT } from "@/lib/i18n";
import { OPS_ENABLED, ticketsApi, type Ticket } from "@/lib/campus-ops-api";

const OPEN = new Set(["SUBMITTED", "IN_REVIEW", "NEED_INFO"]);

/**
 * "Dịch vụ học vụ" and "Làm thủ tục" both create a case in the same queue. Before a student sends another one of the same
 * kind, say which case of that kind is still open, so the same request is not sent twice by two routes.
 */
export function OpenRequestNotice({ kind }: { kind: string | null | undefined }) {
  const t = useT();
  const [open, setOpen] = useState<Ticket[]>([]);
  useEffect(() => {
    if (!OPS_ENABLED || !kind) return;
    let active = true;
    ticketsApi.mine()
      .then((value) => { if (active) setOpen((value.items ?? []).filter((t) => t.service_kind === kind && OPEN.has(t.status))); })
      .catch(() => { if (active) setOpen([]); });
    return () => { active = false; };
  }, [kind]);
  if (!open.length) return null;
  return (
    <div role="status" data-testid="open-request-notice" className="campus-alert" data-tone="info">
      <Info size={18} aria-hidden="true" />
      <p>
        {t("case.openSame", { n: open.length })}{" "}
        {open.map((ticket, i) => (
          <React.Fragment key={ticket.id}>
            {i > 0 && ", "}
            <a href={`/tickets?id=${encodeURIComponent(ticket.id)}`}>{ticket.code}</a>
          </React.Fragment>
        ))}
        . {t("case.openSameNote")}
      </p>
    </div>
  );
}
