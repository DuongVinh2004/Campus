import React from "react";
import { Bell, Building2, CalendarClock, FolderOpen, Megaphone } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import type { AppNotification } from "@/lib/campus-ops-api";
import { whenText } from "@/lib/vn-date";

function formatRelativeTime(isoString: string, t: (key: MessageKey, params?: Record<string, string | number>) => string): string {
  const date = new Date(isoString);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  if (Number.isNaN(diffMs) || diffMs < 0) {
    return t("inbox.justNow");
  }

  const diffSec = Math.floor(diffMs / 1000);
  const diffMin = Math.floor(diffSec / 60);
  const diffHours = Math.floor(diffMin / 60);

  if (diffMin < 1) {
    return t("inbox.justNow");
  }
  if (diffMin < 60) {
    return t("inbox.minutesAgo", { n: diffMin });
  }

  const toDayString = (d: Date) =>
    new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Ho_Chi_Minh",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(d);

  const todayStr = toDayString(now);
  const notifStr = toDayString(date);

  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  const yesterdayStr = toDayString(yesterday);

  if (diffHours < 24 && notifStr === todayStr) {
    return t("inbox.hoursAgo", { n: diffHours });
  }
  if (notifStr === yesterdayStr) {
    return t("inbox.yesterday");
  }
  if (diffHours < 24) {
    return t("inbox.hoursAgo", { n: diffHours });
  }

  return whenText(isoString, t);
}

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
        <time dateTime={item.created_at} title={whenText(item.created_at, t)}>{formatRelativeTime(item.created_at, t)}</time>
      </span>
      {!item.read && <span className="inbox-new"><span className="sr-only">{t("inbox.new")}</span></span>}
    </>
  );
}
