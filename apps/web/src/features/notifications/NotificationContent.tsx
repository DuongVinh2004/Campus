import { KeepCodes } from "@/components/shared/Code";
import React from "react";
import { Bell, BookOpen, Building2, CalendarClock, FolderOpen, Megaphone, Scale, type LucideIcon } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import { PathIcon } from "@/components/brand/path-icon";
import { useT } from "@/lib/i18n";
import type { AppNotification } from "@/lib/campus-ops-api";
import { agoText, whenText } from "@/lib/vn-date";

const KINDS: Record<string, { icon: LucideIcon; area: string } | undefined> = {
  TICKET: { icon: FolderOpen, area: "tickets" }, ROOM_BOOKING: { icon: Building2, area: "rooms" }, REMINDER: { icon: CalendarClock, area: "reminders" },
  ANNOUNCEMENT: { icon: Megaphone, area: "announcements" }, POLICY_RULE: { icon: Scale, area: "knowledge" }, LEARNING: { icon: BookOpen, area: "learning" },
};

/** One notification as the list and the bell show it: what kind it is, what happened, how long ago. */
export function NotificationContent({ item }: { item: AppNotification }) {
  const t = useT();
  const kind = KINDS[item.kind];
  return (
    <>
      {kind ? <AreaIcon {...kind} /> : <PathIcon href={item.link} fallback={Bell} area="notifications" />}
      <span className="inbox-text">
        <strong><KeepCodes text={item.title} /></strong>
        <span><KeepCodes text={item.body} /></span>
        <time dateTime={item.created_at} title={whenText(item.created_at, t)}>{agoText(item.created_at, t)}</time>
      </span>
      {!item.read && <span className="inbox-new"><span className="sr-only">{t("inbox.new")}</span></span>}
    </>
  );
}
