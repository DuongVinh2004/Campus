"use client";

import React, { useEffect, useState } from "react";
import { OPS_ENABLED, ticketsApi, type Ticket } from "@/lib/campus-ops-api";

const OPEN = new Set(["SUBMITTED", "IN_REVIEW", "NEED_INFO"]);

/**
 * "Dịch vụ học vụ" and "Làm thủ tục" both create a case in the same queue. Before a student sends another one of the same
 * kind, say which case of that kind is still open, so the same request is not sent twice by two routes.
 */
export function OpenRequestNotice({ kind }: { kind: string | null | undefined }) {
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
    <div role="status" data-testid="open-request-notice" className="rounded-xl border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3 text-sm">
      Bạn đang có {open.length > 1 ? `${open.length} hồ sơ` : "hồ sơ"} cùng loại chưa xử lý xong:{" "}
      {open.map((t, i) => (
        <React.Fragment key={t.id}>
          {i > 0 && ", "}
          <a className="font-medium underline" href={`/tickets?id=${encodeURIComponent(t.id)}`}>{t.code}</a>
        </React.Fragment>
      ))}
      . Nếu cần bổ sung, hãy trả lời trong hồ sơ đó thay vì gửi hồ sơ mới.
    </div>
  );
}
