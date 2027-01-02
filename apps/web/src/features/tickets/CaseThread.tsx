import React from "react";
import { Lock } from "lucide-react";
import type { TicketEvent } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { whenText } from "@/lib/vn-date";

const MESSAGES = new Set<TicketEvent["kind"]>(["STAFF_REPLY", "STUDENT_REPLY", "NOTE"]);

/**
 * The history of a case as a conversation: what people wrote stands out, what the system recorded (received, moved,
 * status changed) is a quiet line between the messages. `mine` says which side the reader is on.
 */
export function CaseThread({ events, mine }: { events: TicketEvent[]; mine?: (event: TicketEvent) => boolean }) {
  const t = useT();
  if (events.length === 0) return <p className="case-none">{t("stx.19")}</p>;
  return (
    <ol className="case-thread">
      {events.map((event) => {
        const own = mine ? mine(event) : Boolean(event.is_mine);
        const side = own ? t("stx.20") : event.actor_kind === "student" ? t("stx.21") : event.actor_kind === "system" ? t("stx.22") : t("stx.23");
        const name = !own && event.actor_display && event.actor_display !== side ? event.actor_display : null;
        if (!MESSAGES.has(event.kind)) {
          return <li key={event.id} className="case-log"><span>{own ? event.body.replace(/^Sinh viên /u, "Bạn ") : event.body}</span> <time dateTime={event.created_at}>{whenText(event.created_at, t)}</time></li>;
        }
        return (
          <li key={event.id} className="case-message" data-own={own || undefined} data-internal={event.visibility === "INTERNAL" || undefined}>
            <p className="case-who">
              <strong>{side}</strong>{name && <span>{name}</span>}
              {event.visibility === "INTERNAL" && <em><Lock size={14} aria-hidden="true" />{t("case.internal")}</em>}
              <time dateTime={event.created_at}>{whenText(event.created_at, t)}</time>
            </p>
            <p className="case-text">{event.body}</p>
          </li>
        );
      })}
    </ol>
  );
}
