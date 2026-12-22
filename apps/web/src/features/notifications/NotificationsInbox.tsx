"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { IconButton } from "@/components/shared/IconButton";
import { appLink } from "@/lib/app-link";
import { vnDate, vnToday, whenText } from "@/lib/vn-date";
import {
  Bell,
  Building2,
  CalendarClock,
  CheckCheck,
  FolderOpen,
  Megaphone,
  Settings2,
  X,
} from "lucide-react";
import {
  notificationsApi,
  problemMessage,
  type AppNotification,
} from "@/lib/campus-ops-api";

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

function getNotificationIcon(kind: string) {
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

const PAGE = 15;

/** Everything sent to this person, today first. `settings` is what the reminder button opens (switches for reminders and push). */
export function NotificationsInbox({ settings }: { settings?: React.ReactNode }) {
  const t = useT();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [shown, setShown] = useState(PAGE);
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState<boolean>(false);

  const loadNotifications = useCallback(
    async (showSkeleton = true) => {
      if (showSkeleton) {
        setLoading(true);
      }
      setError(null);
      try {
        const res = await notificationsApi.list({
          unreadOnly: filter === "unread",
        });
        setItems(res.items);
        setUnreadCount(res.unread_count);
      } catch (err) {
        setError(problemMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [filter]
  );

  useEffect(() => {
    loadNotifications(true);
  }, [loadNotifications]);

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      loadNotifications(false);
    }, 60000);

    const handleFocus = () => {
      loadNotifications(false);
    };

    const handleNotificationsChanged = () => {
      loadNotifications(false);
    };

    window.addEventListener("focus", handleFocus);
    window.addEventListener(
      "campus:notifications-changed",
      handleNotificationsChanged
    );

    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener(
        "campus:notifications-changed",
        handleNotificationsChanged
      );
    };
  }, [loadNotifications]);

  const handleMarkAllRead = async () => {
    if (unreadCount === 0 || markingAll) return;
    try {
      setMarkingAll(true);
      setError(null);
      await notificationsApi.markAllRead();
      setUnreadCount(0);
      if (filter === "unread") {
        setItems([]);
      } else {
        setItems((prev) => prev.map((item) => ({ ...item, read: true })));
      }
      window.dispatchEvent(new Event("campus:notifications-changed"));
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setMarkingAll(false);
    }
  };

  const handleItemClick = (item: AppNotification) => {
    if (!item.read) {
      setItems((prev) =>
        prev.map((n) => (n.id === item.id ? { ...n, read: true } : n))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
      void notificationsApi
        .markRead(item.id)
        .then(() => {
          window.dispatchEvent(new Event("campus:notifications-changed"));
        })
        .catch((err) => {
          setError(problemMessage(err));
        });
    }
  };

  const today = vnToday();
  const groups = [
    { label: t("inbox.today"), items: items.filter((item) => vnDate(item.created_at) === today) },
    { label: t("inbox.earlier"), items: items.filter((item) => vnDate(item.created_at) !== today) },
  ].filter((group) => group.items.length > 0);
  let left = shown;

  const row = (item: AppNotification) => {
    const Icon = getNotificationIcon(item.kind);
    const common = {
      "data-testid": `notification-item-${item.id}`,
      "data-unread": !item.read || undefined,
      onClick: () => handleItemClick(item),
      children: (
        <>
          <span className="inbox-icon" data-kind={item.kind} aria-hidden="true"><Icon size={20} /></span>
          <span className="inbox-text">
            <strong>{item.title}</strong>
            <span>{item.body}</span>
            <time dateTime={item.created_at} title={whenText(item.created_at, t)}>{formatRelativeTime(item.created_at, t)}</time>
          </span>
          {!item.read && <span className="inbox-new"><span className="sr-only">{t("inbox.new")}</span></span>}
        </>
      ),
    };
    // Only addresses inside the app are followed.
    const href = appLink(item.link);
    return <li key={item.id}>{href ? <Link href={href} {...common} /> : <button type="button" {...common} />}</li>;
  };

  return (
    <div className="campus-page inbox" data-testid="notifications-inbox">
      <header className="campus-page-heading">
        <div>
          <h1>{t("inbox.title")}</h1>
          <p>{t("inbox.subtitle")}</p>
        </div>
        {settings && <button type="button" className="fluent-btn-secondary" onClick={() => setSettingsOpen(true)}><Settings2 size={18} aria-hidden="true" />{t("inbox.settings")}</button>}
      </header>

      <div className="inbox-bar">
        <div role="tablist" aria-label={t("inbox.filterLabel")} className="campus-segments">
          <button type="button" role="tab" aria-selected={filter === "all"} data-testid="notifications-filter-all" onClick={() => setFilter("all")}>{t("inbox.all")}</button>
          <button type="button" role="tab" aria-selected={filter === "unread"} data-testid="notifications-filter-unread" onClick={() => setFilter("unread")}>{t("inbox.unread", { count: unreadCount })}</button>
        </div>
        {unreadCount > 0 && (
          <button type="button" data-testid="notifications-read-all" disabled={markingAll} onClick={handleMarkAllRead} className="campus-text-button">
            <CheckCheck size={18} aria-hidden="true" />{t("inbox.markAll")}
          </button>
        )}
      </div>

      {error && items.length > 0 && (
        <p role="alert" className="campus-alert" data-tone="danger"><span>{error}</span> <button type="button" className="campus-text-button" onClick={() => loadNotifications(false)}>{t("inbox.retry")}</button></p>
      )}

      <div className="campus-panel inbox-panel">
        {loading && items.length === 0 ? (
          <div role="status">
            <span className="sr-only">{t("inbox.loading")}</span>
            {[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="campus-skeleton case-skeleton" aria-hidden="true" />)}
          </div>
        ) : error && items.length === 0 ? (
          <div role="alert" className="campus-empty-state">
            <Bell aria-hidden="true" />
            <p>{error}</p>
            <button type="button" className="fluent-btn-secondary" onClick={() => loadNotifications(true)}>{t("inbox.retry")}</button>
          </div>
        ) : items.length === 0 ? (
          <div className="campus-empty-state">
            <Bell aria-hidden="true" />
            <h2>{filter === "unread" ? t("inbox.emptyUnread") : t("inbox.empty")}</h2>
            <p>{filter === "unread" ? t("inbox.emptyUnreadHint") : t("inbox.emptyHint")}</p>
          </div>
        ) : (
          <>
            {groups.map((group) => {
              const visible = group.items.slice(0, Math.max(0, left));
              left -= visible.length;
              return visible.length > 0 && <section key={group.label} aria-label={group.label}><h2>{group.label}</h2><ul className="inbox-list">{visible.map(row)}</ul></section>;
            })}
            {items.length > shown && <button type="button" className="campus-text-button inbox-more" onClick={() => setShown((n) => n + PAGE)}>{t("inbox.more", { n: items.length - shown })}</button>}
          </>
        )}
      </div>

      {settings && (
        <AccessibleDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} labelledBy="inbox-settings-title" className="campus-sheet">
          <div className="campus-sheet-head">
            <h2 id="inbox-settings-title">{t("inbox.settings")}</h2>
            <IconButton label={t("inbox.close")} icon={<X size={20} />} onClick={() => setSettingsOpen(false)} />
          </div>
          <div className="inbox-settings">{settings}</div>
        </AccessibleDialog>
      )}
    </div>
  );
}
