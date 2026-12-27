"use client";

import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bell, CheckCheck } from "lucide-react";
import { NotificationContent } from "@/features/notifications/NotificationContent";
import { appLink } from "@/lib/app-link";
import { usePageOpen } from "@/lib/features";
import { notificationsApi, problemMessage, type AppNotification } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";

const SHOWN = 6;
const changed = () => window.dispatchEvent(new Event("campus:notifications-changed"));

/**
 * The bell. On a wide screen it opens the newest notifications in place, so reading one does not cost the page the person is
 * on; on a phone, or without an account, it is the plain link to the notifications page.
 */
export function BellMenu({ unread, signedIn }: { unread: number; signedIn: boolean }) {
  const t = useT();
  const panelId = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLAnchorElement>(null);
  const [open, setOpen] = useState(false);
  const pageOpen = usePageOpen();
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [marking, setMarking] = useState(false);

  const load = useCallback(() => {
    setError(null);
    notificationsApi.list({ limit: SHOWN }).then(value => setItems(value.items.slice(0, SHOWN))).catch(reason => setError(problemMessage(reason)));
  }, []);

  useEffect(() => {
    if (!open) return;
    load();
    const onPointer = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [open, load]);

  const read = (item: AppNotification) => {
    setOpen(false);
    if (!item.read) void notificationsApi.markRead(item.id).then(changed).catch(() => undefined); // stays unread, and the list says so
  };
  const readAll = async () => {
    setMarking(true); setError(null);
    try { await notificationsApi.markAllRead(); setItems(list => list?.map(item => ({ ...item, read: true })) ?? null); changed(); }
    catch (reason) { setError(problemMessage(reason)); } finally { setMarking(false); }
  };

  if (!pageOpen("/notifications")) return null;
  const target = (item: AppNotification) => { const link = appLink(item.link); return link && pageOpen(link) ? link : "/notifications"; };
  return (
    <div className="campus-bell-menu" ref={root}>
      <Link ref={trigger} href="/notifications" className="campus-icon-button campus-bell" aria-label={unread > 0 ? t("shell.openUnread", { n: unread }) : t("shellx.38")}
        aria-expanded={signedIn ? open : undefined} aria-controls={open ? panelId : undefined}
        onClick={event => {
          if (!signedIn || event.metaKey || event.ctrlKey || !window.matchMedia?.("(min-width: 960px)")?.matches) return;
          event.preventDefault(); setOpen(value => !value);
        }}>
        <Bell size={20} aria-hidden="true" />
        {unread > 0 && <span className="campus-bell-count" aria-hidden="true">{unread > 9 ? "9+" : unread}</span>}
      </Link>
      {open && (
        <section id={panelId} className="campus-bell-panel" aria-label={t("bell.title")}>
          <header>
            <h2>{t("bell.title")}</h2>
            {unread > 0 && <button type="button" className="campus-text-button" disabled={marking} onClick={() => void readAll()}><CheckCheck size={17} aria-hidden="true" />{t("inbox.markAll")}</button>}
          </header>
          {error && <p role="alert" className="campus-alert" data-tone="danger"><span>{error}</span> <button type="button" className="campus-text-button" onClick={load}>{t("inbox.retry")}</button></p>}
          {!items && !error && <div role="status"><span className="sr-only">{t("inbox.loading")}</span>{[0, 1, 2, 3].map(i => <span key={i} className="campus-skeleton case-skeleton" aria-hidden="true" />)}</div>}
          {items?.length === 0 && <p className="campus-bell-empty">{t("inbox.empty")}</p>}
          {items && items.length > 0 && (
            <ul className="inbox-list">
              {items.map(item => (
                <li key={item.id}>
                  <Link href={target(item)} data-unread={!item.read || undefined} onClick={() => read(item)}><NotificationContent item={item} /></Link>
                </li>
              ))}
            </ul>
          )}
          <footer><Link href="/notifications" onClick={() => setOpen(false)}>{t("bell.all")}<ArrowRight size={16} aria-hidden="true" /></Link></footer>
        </section>
      )}
    </div>
  );
}
