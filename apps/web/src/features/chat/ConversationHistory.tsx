"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/chat";
import React, { useEffect, useRef, useState } from "react";
import { Archive, ArchiveRestore, ArrowLeft, MoreHorizontal, Pencil, Pin, PinOff, Search, X } from "lucide-react";
import { addDays, vnToday } from "@/lib/vn-date";
import { TopicIcon, topicOf } from "@/components/brand/topics";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { sessionLoginHref } from "./local-session";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { roleGate, useShellActor } from "@/lib/shell-actor";

interface ConversationSummary { id: string; title: string; pinned?: boolean; archived?: boolean; version?: number; created_at?: string }
const UUID7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** A time-ordered client id, so a retried confirmation is recognised by the server as the same change. */
function uuid7() {
  const bytes = crypto.getRandomValues(new Uint8Array(16)); let stamp = Date.now();
  for (let i = 5; i >= 0; i--) { bytes[i] = stamp % 256; stamp = Math.floor(stamp / 256); }
  bytes[6] = (bytes[6] & 15) | 112; bytes[8] = (bytes[8] & 63) | 128;
  const h = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/** Rename, pin or archive one conversation: the server prepares a signed preview of exactly this change, then the same
 * change is confirmed. Only the metadata changes; the messages are never touched. */
async function saveMetadata(item: ConversationSummary, change: { title?: string; pinned?: boolean; archived?: boolean }) {
  const base = `${CAMPUS_API_BASE_URL}/v1/assistant/conversations`;
  const post = async (url: string, body: unknown) => {
    const response = await fetch(url, { method: "POST", credentials: "include", cache: "no-store",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  };
  const preview = await post(`${base}/${encodeURIComponent(item.id)}:preview`, {
    title: (change.title ?? item.title).trim().slice(0, 120), pinned: change.pinned ?? Boolean(item.pinned),
    archived: change.archived ?? Boolean(item.archived), expected_version: item.version ?? 0, client_id: uuid7(),
  });
  if (typeof preview?.normalized_payload !== "string" || typeof preview?.confirmation_token !== "string") throw new Error("preview");
  await post(`${base}:confirm`, { normalized_payload: preview.normalized_payload, confirmation_token: preview.confirmation_token, confirmed: true });
}

type Group = { label: MessageKey | null; items: ConversationSummary[] };

/** The list as the server ordered it (pinned, then newest), split under "Đã ghim", "Hôm nay", "7 ngày qua" and "Trước đó". */
export function groupByDay(items: ConversationSummary[], today: string): Group[] {
  const groups: Group[] = [];
  for (const item of items) {
    const day = item.created_at && Number.isFinite(Date.parse(item.created_at)) ? vnToday(Date.parse(item.created_at)) : null;
    const label: MessageKey | null = item.pinned ? "c3ConversationHistory.32" : !day ? null
      : day >= today ? "chatx.today" : day > addDays(today, -7) ? "chatx.week" : "chatx.older";
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.items.push(item); else groups.push({ label, items: [item] });
  }
  return groups;
}

export function ConversationHistory({ activeId, revision, onSelect }: { activeId: string | null; revision: number; onSelect?: (id: string) => void }) {
  const t = useT();
  const gate = roleGate(useShellActor(), ["STUDENT"]); // UAM chat.ask: the list of past conversations is kept for students only
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [state, setState] = useState<"loading" | "success" | "error" | "expired" | "forbidden">("loading");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState(false);
  const loadMore = useRef<() => void>(() => {});
  const [query, setQuery] = useState("");
  const [title, setTitle] = useState("");
  const [archived, setArchived] = useState(false);
  const [reload, setReload] = useState(0);
  const [menuFor, setMenuFor] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setTitle(query.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [query]);
  const act = async (item: ConversationSummary, change: { title?: string; pinned?: boolean; archived?: boolean }) => {
    setBusy(true); setActionError(false);
    try {
      await saveMetadata(item, change);
      setMenuFor(null); setRenaming(null);
      setReload(value => value + 1);
    } catch {
      setActionError(true);
      // It may have been done, or done elsewhere: without the version it has now every other try would fail too. The list itself stays.
      const now = await fetch(`${CAMPUS_API_BASE_URL}/v1/assistant/conversations?limit=20${archived ? "&archived=true" : ""}`, { credentials: "include", cache: "no-store" })
        .then(answer => answer.ok ? answer.json() : null).catch(() => null) as { items?: ConversationSummary[] } | null;
      if (Array.isArray(now?.items)) setItems(old => old.map(one => now.items!.find(row => row.id === one.id) ?? one));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (gate !== "call") { setItems([]); setNextCursor(null); setState(gate === "deny" ? "forbidden" : "loading"); return; }
    let active = true;
    let loading = false;
    let controller: AbortController | null = null;
    let timeout: number | undefined;
    let cursor: string | null = null;
    const seenCursors = new Set<string>();
    const seenIds = new Set<string>();
    setItems([]); setState("loading");
    setNextCursor(null); setLoadingMore(false); setMoreError(false);
    async function load(append: boolean) {
      if (!active || loading || (append && !cursor)) return;
      loading = true;
      controller = new AbortController();
      timeout = window.setTimeout(() => controller?.abort(), 10000);
      setMoreError(false);
      if (append) setLoadingMore(true);
      try {
        const filters = `${title ? `&title=${encodeURIComponent(title)}` : ""}${archived ? "&archived=true" : ""}`;
        const response = await fetch(`${CAMPUS_API_BASE_URL}/v1/assistant/conversations?limit=20${filters}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`, {
          credentials: "include", cache: "no-store", signal: controller.signal,
        });
        if (!active) return;
        if (response.status === 401 || response.status === 403) {
          setItems([]); setNextCursor(null);
          setState(response.status === 401 ? "expired" : "forbidden"); return;
        }
        if (!response.ok) throw new Error();
        const value = await response.json();
        if (!Array.isArray(value?.items) || value.items.length > 20 || !value.items.every((item: ConversationSummary) =>
          item && UUID7.test(item.id) && typeof item.title === "string" && item.title.length <= 2000)
          || new Set(value.items.map((item: ConversationSummary) => item.id)).size !== value.items.length) throw new Error();
        const next = value.page?.has_more === true ? value.page.next_cursor : null;
        if (next !== null && (typeof next !== "string" || !next || next.length > 1000 || seenCursors.has(next))) throw new Error();
        if (value.items.some((item: ConversationSummary) => seenIds.has(item.id))) throw new Error();
        if (active && !controller.signal.aborted) {
          for (const item of value.items) seenIds.add(item.id);
          if (next) seenCursors.add(next);
          cursor = next;
          setItems(previous => append ? [...previous, ...value.items] : value.items);
          setNextCursor(next); setState("success");
        }
      } catch {
        if (active) {
          if (append) setMoreError(true);
          else { setItems([]); setState("error"); }
        }
      } finally {
        window.clearTimeout(timeout); loading = false;
        if (active) setLoadingMore(false);
      }
    }
    loadMore.current = () => { void load(true); };
    void load(false);
    return () => { active = false; controller?.abort(); window.clearTimeout(timeout); };
  }, [gate, revision, title, archived, reload]);

  // The menu closes like any other one: Escape, or a press anywhere else.
  useEffect(() => {
    if (!menuFor) return;
    const away = (event: PointerEvent) => { if (!(event.target as HTMLElement).closest?.("[data-history-menu]")) setMenuFor(null); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.stopPropagation(); setMenuFor(null); } };
    document.addEventListener("pointerdown", away); document.addEventListener("keydown", escape, true);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", escape, true); };
  }, [menuFor]);

  const nameOf = (item: ConversationSummary) => item.title.trim() || t("c3ConversationHistory.9");
  const archive = async (item: ConversationSummary) => {
    setMenuFor(null);
    if (await confirm({ title: `${t("c3ConversationHistory.24")}: ${nameOf(item)}`, description: t("c3ConversationHistory.29"),
      confirmLabel: t("c3ConversationHistory.24"), cancelLabel: t("c3ConversationHistory.28") })) void act(item, { archived: true });
  };
  const row = (item: ConversationSummary) => renaming?.id === item.id
    ? <form key={item.id} className="chat-history-rename" onSubmit={event => {
        event.preventDefault();
        if (renaming.value.trim()) void act(item, { title: renaming.value });
      }}>
        <label className="sr-only" htmlFor={`rename-${item.id}`}>{t("c3ConversationHistory.26")}</label>
        <input id={`rename-${item.id}`} autoFocus value={renaming.value} maxLength={120} disabled={busy}
          onChange={event => setRenaming({ id: item.id, value: event.target.value })}
          onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); setRenaming(null); } }} />
        <div>
          <button type="submit" className="fluent-btn-primary" disabled={busy || !renaming.value.trim()}>{t("c3ConversationHistory.27")}</button>
          <button type="button" className="fluent-btn-secondary" onClick={() => setRenaming(null)}>{t("c3ConversationHistory.28")}</button>
        </div>
      </form>
    : <div key={item.id} className="chat-history-row" data-active={item.id === activeId || undefined} data-history-menu={menuFor === item.id || undefined}>
        <a href={`/chat?conversation_id=${encodeURIComponent(item.id)}`} aria-current={item.id === activeId ? "page" : undefined} title={nameOf(item)}
          onClick={event => {
            if (!onSelect || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault(); onSelect(item.id);
          }}><TopicIcon topic={topicOf(item.title)} size={16} /><span>{nameOf(item)}</span></a>
        {typeof item.version === "number" && <button type="button" className="campus-icon-btn" aria-label={t("c3ConversationHistory.20", { title: nameOf(item) })}
          aria-expanded={menuFor === item.id} onClick={() => setMenuFor(menuFor === item.id ? null : item.id)}><MoreHorizontal size={18} aria-hidden="true" /></button>}
        {menuFor === item.id && <div className="chat-history-menu">
          <button type="button" disabled={busy} onClick={() => { setRenaming({ id: item.id, value: item.title }); setMenuFor(null); }}><Pencil size={18} aria-hidden="true" />{t("c3ConversationHistory.21")}</button>
          {!item.archived && <button type="button" disabled={busy} onClick={() => void act(item, { pinned: !item.pinned })}>
            {item.pinned ? <PinOff size={18} aria-hidden="true" /> : <Pin size={18} aria-hidden="true" />}{t(item.pinned ? "c3ConversationHistory.23" : "c3ConversationHistory.22")}</button>}
          {item.archived
            ? <button type="button" disabled={busy} onClick={() => void act(item, { archived: false })}><ArchiveRestore size={18} aria-hidden="true" />{t("c3ConversationHistory.25")}</button>
            : <button type="button" disabled={busy} onClick={() => void archive(item)}><Archive size={18} aria-hidden="true" />{t("c3ConversationHistory.24")}</button>}
        </div>}
      </div>;

  return <section data-conversation-history className="chat-history">
    {(items.length > 0 || query || archived) && <div className="chat-history-search">
      <Search size={18} aria-hidden="true" />
      <input id="history-search" type="search" aria-label={t("c3ConversationHistory.17")} value={query} maxLength={120} onChange={event => setQuery(event.target.value)}
        onKeyDown={event => { if (event.key === "Escape" && query) { event.preventDefault(); event.stopPropagation(); setQuery(""); } }}
        placeholder={t("c3ConversationHistory.18")} className="campus-search-input" />
      {query && <button type="button" className="campus-icon-btn" onClick={() => { setQuery(""); document.getElementById("history-search")?.focus(); }}
        aria-label={t("chatx.clearSearch")} title={t("chatx.clearSearch")}><X size={18} aria-hidden="true" /></button>}
    </div>}
    {actionError && <p role="alert" className="campus-field-error">{t("c3ConversationHistory.30")}</p>}
    <nav aria-label={t("c3ConversationHistory.8")}>
      {groupByDay(items, vnToday()).map((group, index) => <div key={index} className="chat-history-group">
        {group.label && <h3>{t(group.label)}</h3>}
        {group.items.map(row)}
      </div>)}
    </nav>
    {state === "loading" && <div role="status" className="chat-history-wait"><span className="sr-only">{t("c3ConversationHistory.10")}</span><i className="campus-skeleton" /><i className="campus-skeleton" /><i className="campus-skeleton" /></div>}
    {state === "success" && !items.length && <p className="chat-history-say">{t(title ? "c3ConversationHistory.31" : archived ? "chatx.noArchived" : "c3ConversationHistory.11")}</p>}
    {state === "error" && <div role="status" className="chat-history-say"><p>{t("c3ConversationHistory.12")}</p><button type="button" className="campus-text-button" onClick={() => setReload(value => value + 1)}>{t("chat.15")}</button></div>}
    {state === "forbidden" && <p role="status" className="chat-history-say">{t("c3ConversationHistory.13")}</p>}
    {state === "expired" && <p role="status" className="chat-history-say">{t("sess.1")} <a href={sessionLoginHref()}>{t("sess.2")}</a>.</p>}
    {moreError && <p role="status" className="chat-history-say">{t("c3ConversationHistory.14")}</p>}
    {nextCursor && <button type="button" disabled={loadingMore} onClick={() => loadMore.current()} className="campus-text-button">{loadingMore ? t("c3ConversationHistory.15") : t("c3ConversationHistory.16")}</button>}
    {state === "success" && <button type="button" className="chat-history-archive" onClick={() => { setArchived(!archived); setQuery(""); }}>
      {archived ? <ArrowLeft size={18} aria-hidden="true" /> : <Archive size={18} aria-hidden="true" />}{t(archived ? "chatx.backToList" : "chatx.archivedList")}</button>}
  </section>;
}
