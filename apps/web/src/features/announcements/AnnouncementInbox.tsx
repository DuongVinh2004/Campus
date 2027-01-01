"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, ChevronRight, ExternalLink, Megaphone } from "lucide-react";
import { isSessionExpired } from "@/lib/api/session-message";
import { sessionLoginHref } from "@/features/chat/local-session";
import { useT } from "@/lib/i18n";
import { useErrorWords } from "@/lib/shell-actor";
import { useWide } from "@/lib/use-wide";
import { whenIn, whenText } from "@/lib/vn-date";
import { announcementsApi, type AnnouncementDetail, type AnnouncementSummary } from "../../lib/announcements-api";

type Filter = "active" | "unread" | "all";

function message(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export function PriorityPill({ priority }: { priority: string }) {
  const t = useT();
  if (priority === "URGENT") return <strong className="campus-pill" data-tone="danger">{t("annc.urgent")}</strong>;
  if (priority === "IMPORTANT") return <span className="campus-pill" data-tone="warning">{t("annc.important")}</span>;
  return null;
}

function domain(url: string): string {
  try { return new URL(url).hostname; } catch { return ""; }
}

/** `beside` the list there is no way back to offer, and the page keeps its own title. `onSeen` hears what is known of it once read. */
export function AnnouncementDetailView({ id, onBack, beside = false, onSeen }: { id: string; onBack: () => void; beside?: boolean; onSeen?: (item: AnnouncementDetail) => void }) {
  const t = useT();
  const [item, setItem] = useState<AnnouncementDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [acking, setAcking] = useState(false);

  useEffect(() => {
    announcementsApi.get(id).then(value => { setItem(value); onSeen?.(value); }).catch(e => setError(message(e, t("annc.loadError"))));
  }, [id]);  // eslint-disable-line react-hooks/exhaustive-deps -- t only words the error

  const said = useErrorWords(error);
  const Title = beside ? "h2" : "h1";
  const back = !beside && <button type="button" className="case-back" data-always onClick={onBack}><ArrowLeft size={18} aria-hidden="true" />{t("annc.back")}</button>;
  if (error && !item) return <div className="news-detail">{back}<div role="alert" className="campus-panel campus-empty-state"><Megaphone aria-hidden="true" /><p>{said}</p>{isSessionExpired(error) && <a className="fluent-btn-primary" href={sessionLoginHref()}>{t("account.signIn")}</a>}</div></div>;
  if (!item) return <div className="news-detail">{back}<div role="status" className="campus-panel case-placeholder"><span className="sr-only">{t("stx.5")}</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /><span className="campus-skeleton case-skeleton" data-tall aria-hidden="true" /></div></div>;
  const confirm = async () => {
    setAcking(true);
    setError(null);
    try {
      await announcementsApi.ack(id);
      const done = { ...item, needs_ack: false, acked: true };
      setItem(done);
      onSeen?.(done);
    } catch (e) { setError(message(e, t("annc.loadError"))); } finally { setAcking(false); }
  };
  return (
    <div className="news-detail">
      {back}
      <article className="campus-panel" aria-labelledby="ann-title">
        <header>
          <PriorityPill priority={item.priority} />
          <Title id="ann-title">{item.title}</Title>
          <p className="case-meta">
            <span>{item.issuer_unit}</span>
            {item.published_at && <span>{whenText(item.published_at, t)}</span>}
            <span>{item.code}</span>
            {item.source_ref?.document_no && <span>{t("annc.document", { no: item.source_ref.document_no })}</span>}
          </p>
        </header>
        {item.revision > 1 && <p className="campus-alert" data-tone="info"><span>{t("annc.revision", { n: item.revision - 1 })}{item.revisions?.length ? `: ${item.revisions[item.revisions.length - 1].change_note}` : ""}</span></p>}
        <div className="news-body">{item.body}</div>
        {item.links.length > 0 && (
          <ul className="news-links">{item.links.map((link, i) => <li key={i}>{link.url
            ? <><ExternalLink size={16} aria-hidden="true" /><span><a href={link.url} rel="noopener noreferrer" target="_blank">{link.label}</a> ({domain(link.url)})</span></> : link.label}</li>)}</ul>
        )}
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        {item.viewer === "recipient" && item.requires_ack && (item.needs_ack ? (
          <div className="news-ack">
            <p id="ack-deadline">{item.ack_deadline ? <>{t("annc.ackBy")} <strong>{whenIn(item.ack_deadline, t)}</strong>.</> : t("annc.ackNeeded")}</p>
            <button type="button" className="fluent-btn-primary" disabled={acking} onClick={() => void confirm()} aria-describedby="ack-deadline">{t("annc.ack")}</button>
          </div>
        ) : <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{t("annc.acked")}</p>)}
        <footer>{t("annc.expires", { when: whenIn(item.expires_at, t) })}</footer>
      </article>
    </div>
  );
}

/** `heading` belongs to the list: an open announcement has the page to itself, with its own title. */
export function AnnouncementInbox({ initialId = null, publicOnly = false, heading = null }: { initialId?: string | null; publicOnly?: boolean; heading?: React.ReactNode }) {
  const t = useT();
  const [filter, setFilter] = useState<Filter>("active");
  const [items, setItems] = useState<AnnouncementSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(initialId);
  const wide = useWide(1200); // the list and what is being read, side by side

  const load = useCallback(() => {
    setItems(null);
    const request = publicOnly ? announcementsApi.publicList() : announcementsApi.mine(filter);
    request.then(r => { setItems(r.items); setError(null); }).catch(e => { setItems([]); setError(message(e, t("annc.loadError"))); });
  }, [filter, publicOnly]);  // eslint-disable-line react-hooks/exhaustive-deps -- t only words the error
  useEffect(() => { load(); }, [load]);

  // An open announcement has its own address, so the phone's back button returns to the list instead of leaving the page.
  const open = (id: string | null) => {
    setOpenId(id);
    try { window.history.pushState(null, "", id ? `/announcements?id=${encodeURIComponent(id)}` : "/announcements"); } catch { /* optional */ }
    if (!wide) document.getElementById("main-content")?.scrollIntoView?.({ block: "start" });
  };
  const seen = (value: AnnouncementDetail) => setItems(list => list?.map(item => (item.id === value.id ? { ...item, read: true, acked: value.acked ?? item.acked } : item)) ?? null);
  useEffect(() => {
    const onPop = () => setOpenId(new URLSearchParams(window.location.search).get("id"));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const nothing = error !== null || items?.length === 0; // no list to pick from
  if (openId && !wide) return <AnnouncementDetailView id={openId} onBack={() => { open(null); load(); }} />;
  return (
    <>{heading}
    <div className="news-columns" data-beside={(wide && (openId !== null || !nothing)) || undefined}>
    <section className="news" aria-label={t("annc.title")}>
      {!publicOnly && (
        <div role="group" aria-label={t("annc.filter")} className="campus-segments">
          {([["active", t("annc.active")], ["unread", t("annc.unread")], ["all", t("annc.all")]] as [Filter, string][]).map(([value, label]) => (
            <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
          ))}
        </div>
      )}
      <div className="campus-panel inbox-panel">
        {error ? (
          <div role="alert" className="campus-empty-state"><Megaphone aria-hidden="true" /><p>{error}</p><button type="button" className="fluent-btn-secondary" onClick={load}>{t("inbox.retry")}</button></div>
        ) : items === null ? (
          <div role="status"><span className="sr-only">{t("stx.5")}</span>{[0, 1, 2, 3].map(i => <span key={i} className="campus-skeleton case-skeleton" aria-hidden="true" />)}</div>
        ) : items.length === 0 ? (
          <div className="campus-empty-state"><Megaphone aria-hidden="true" /><h2>{t(publicOnly ? "annc.none" : filter === "unread" ? "annc.noneUnread" : filter === "active" ? "annc.noneActive" : "annc.none")}</h2>{filter !== "all" && !publicOnly && <p>{t("annc.noneHint")}</p>}</div>
        ) : (
          <ul className="inbox-list">
            {items.map(item => (
              <li key={item.id}>
                <button type="button" data-unread={(!item.read && !publicOnly) || undefined} aria-current={(wide && item.id === openId) || undefined} onClick={() => open(item.id)} aria-label={item.title} aria-describedby={`news-${item.id}`}>
                  <span className="inbox-text">
                    <strong>{item.title}</strong>
                    <span className="news-row" id={`news-${item.id}`}>
                      <PriorityPill priority={item.priority} />
                      {!item.read && !publicOnly && <span className="sr-only">{t("inbox.new")}</span>}
                      {item.requires_ack && <span className="campus-pill" data-tone={item.acked ? "success" : "info"}>{t(item.acked ? "annc.rowAcked" : "annc.rowAck")}</span>}
                      <span>{item.issuer_unit}</span>
                      <time dateTime={item.published_at ?? item.expires_at}>{item.published_at ? whenText(item.published_at, t) : t("annc.expiresShort", { when: whenIn(item.expires_at, t) })}</time>
                    </span>
                  </span>
                  {!item.read && !publicOnly ? <span className="inbox-new" aria-hidden="true" /> : <ChevronRight size={18} aria-hidden="true" />}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
    {wide && (openId ? <AnnouncementDetailView key={openId} id={openId} beside onSeen={seen} onBack={() => open(null)} /> : !nothing && (
      <div className="campus-panel campus-empty-state news-pick"><Megaphone aria-hidden="true" /><p>{t("annc.pick")}</p></div>
    ))}
    </div>
    </>
  );
}
