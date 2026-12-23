import React from "react";
import { Bell, BookOpen, Building2, CalendarClock, FolderOpen, Megaphone, Scale } from "lucide-react";
import { useT } from "@/lib/i18n";
import type { AppNotification } from "@/lib/campus-ops-api";
import { agoText, whenText } from "@/lib/vn-date";

function notificationIcon(kind: string) {
  switch (kind) {
    case "TICKET":
      return FolderOpen;
    case "ROOM_BOOKING":
      return Building2;
    case "REMINDER":
      return CalendarClock;
    case "ANNOUNCEMENT":
      return Megaphone;
    case "POLICY_RULE":
      return Scale;
    case "LEARNING":
      return BookOpen;
    default:
      return Bell;
  }
}

/** One notification as the list and the bell show it: what kind it is, what happened, how long ago. */
export function NotificationContent({ item }: { item: AppNotification }) {
  const t = useT();
  const Icon = notificationIcon(item.kind);
  return (
    <>
      <span className="inbox-icon" data-kind={item.kind} aria-hidden="true"><Icon size={20} /></span>
      <span className="inbox-text">
        <strong>{item.title}</strong>
        <span>{item.body}</span>
        <time dateTime={item.created_at} title={whenText(item.created_at, t)}>{agoText(item.created_at, t)}</time>
      </span>
      {!item.read && <span className="inbox-new"><span className="sr-only">{t("inbox.new")}</span></span>}
    </>
  );
}
