"use client";

import { PageMark } from "@/components/brand/page-mark";
import { useWide } from "@/lib/use-wide";
import { useT } from "@/lib/i18n";
import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { keepFocus, placeInUse } from "@/components/shared/focus";
import { IconButton } from "@/components/shared/IconButton";
import { appLink } from "@/lib/app-link";
import { usePageOpen } from "@/lib/features";
import { vnDate, vnToday, whenText } from "@/lib/vn-date";
import { Bell, CheckCheck, Settings2, X } from "lucide-react";
import {
  notificationsApi,
  problemMessage,
  type AppNotification,
} from "@/lib/campus-ops-api";
import { NotificationContent } from "./NotificationContent";

const PAGE = 15;
// How many are asked for: more only when somebody reads on. The last is the most the server gives; what is older is said, not hidden.
const STEPS = [50, 200, 500];

/** Everything sent to this person, today first. `settings` is what the reminder button opens (switches for reminders and push). */
export function NotificationsInbox({ settings }: { settings?: React.ReactNode }) {
  const t = useT();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const wide = useWide(1400); // room for the settings beside the list
  const [shown, setShown] = useState(PAGE);
  const [step, setStep] = useState(0);
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState<boolean>(false);
  const [said, setSaid] = useState("");

  const latest = useRef(0); // the answer for the other filter, or an older poll, may arrive after the one on screen
  const loadNotifications = useCallback(
    async (showSkeleton = true) => {
      const request = ++latest.current;
      if (showSkeleton) {
        setLoading(true);
      }
      setError(null);
      try {
        const res = await notificationsApi.list({
          unreadOnly: filter === "unread", limit: STEPS[step],
        });
        if (request !== latest.current) return;
        setItems(res.items);
        setUnreadCount(res.unread_count);
      } catch (err) {
        if (request === latest.current) setError(problemMessage(err));
      } finally {
        if (request === latest.current) setLoading(false);
      }
    },
    [filter, step]
  );

  useEffect(() => {
    loadNotifications(true);
  }, [loadNotifications]);

  // Everything asked for so far is about to be on screen, and there may be more.
  const cut = items.length === STEPS[step];
  useEffect(() => {
    if (cut && shown + PAGE > items.length && step < STEPS.length - 1) setStep(step + 1);
  }, [cut, shown, items.length, step]);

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
    const place = placeInUse();
    try {
      setMarkingAll(true);
      setError(null);
      setSaid("");
      await notificationsApi.markAllRead();
      setSaid(t("inbox.allRead"));
      keepFocus(place); // the button goes with the last unread one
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

  const pageOpen = usePageOpen();
  const row = (item: AppNotification) => {
    const common = {
      "data-testid": `notification-item-${item.id}`,
      "data-unread": !item.read || undefined,
      onClick: () => handleItemClick(item),
      children: <NotificationContent item={item} />,
    };
    // Only addresses inside the app are followed, and only to a page whose switch is on.
    const href = appLink(item.link);
    return <li key={item.id}>{href && pageOpen(href) ? <Link href={href} {...common} /> : <button type="button" {...common} />}</li>;
  };

  return (
    <div className="campus-page inbox" data-testid="notifications-inbox">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />{t("inbox.title")}</h1>
          <p>{t("inbox.subtitle")}</p>
        </div>
        {settings && !wide && <button type="button" className="fluent-btn-secondary" onClick={() => setSettingsOpen(true)}><Settings2 size={18} aria-hidden="true" />{t("inbox.settings")}</button>}
      </header>

      <div className="inbox-columns" data-aside={(settings && wide) || undefined}>
        <div>
          <div className="inbox-bar">
            <div role="group" aria-label={t("inbox.filterLabel")} className="campus-segments">
              <button type="button" aria-pressed={filter === "all"} data-testid="notifications-filter-all" onClick={() => setFilter("all")}>{t("inbox.all")}</button>
              <button type="button" aria-pressed={filter === "unread"} data-testid="notifications-filter-unread" onClick={() => setFilter("unread")}>{unreadCount ? t("inbox.unread", { count: unreadCount }) : t("annc.unread")}</button>
            </div>
            <p aria-live="polite" className="sr-only">{said}</p>
            {!unreadCount && loading && items.length === 0 && <span className="campus-text-button invisible" aria-hidden="true">{t("inbox.markAll")}</span>}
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
                {items.length > shown && <button type="button" className="campus-text-button inbox-more" onClick={() => setShown((n) => n + PAGE)}>{t(cut ? "inbox.moreAtLeast" : "inbox.more", { n: items.length - shown })}</button>}
                {cut && step === STEPS.length - 1 && items.length <= shown && <p className="inbox-more">{t("inbox.cut", { n: items.length })}</p>}
              </>
            )}
          </div>
        </div>
        {settings && wide && (
          <aside className="campus-panel" aria-labelledby="inbox-aside-title">
            <h2 id="inbox-aside-title">{t("inbox.settings")}</h2>
            <div className="inbox-settings">{settings}</div>
          </aside>
        )}
      </div>

      {settings && !wide && (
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
