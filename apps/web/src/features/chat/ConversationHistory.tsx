"use client";

import { useT } from "@/lib/i18n";
import React, { useEffect, useRef, useState } from "react";
import { MoreHorizontal, Pin } from "lucide-react";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { sessionLoginHref } from "./local-session";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { roleGate, useShellActor } from "@/lib/shell-actor";

interface ConversationSummary { id: string; title: string; pinned?: boolean; archived?: boolean; version?: number }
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

  return <section data-conversation-history className="mb-4 min-w-0">
    <h2 className="mb-1 px-3 text-xs font-semibold text-slate-500 dark:text-slate-400">{t("c3ConversationHistory.7")}</h2>
    <div className="mb-2 space-y-1 px-3">
      <label className="sr-only" htmlFor="history-search">{t("c3ConversationHistory.17")}</label>
      <div className="relative">
        <input id="history-search" type="search" value={query} maxLength={120} onChange={event => setQuery(event.target.value)}
          onKeyDown={event => { if (event.key === "Escape" && query) { event.preventDefault(); setQuery(""); } }}
          placeholder={t("c3ConversationHistory.18")}
          className="campus-search-input w-full min-h-9 rounded-lg border border-[var(--border-color)] bg-transparent pl-2 pr-8 text-xs" />
        {query && <button type="button" onClick={() => { setQuery(""); document.getElementById("history-search")?.focus(); }}
          aria-label="Xóa ô tìm kiếm" title="Xóa ô tìm kiếm"
          className="absolute right-1 top-1/2 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-sm text-[var(--text-secondary)] hover:bg-[var(--surface-subtle)] hover:text-[var(--text-primary)]">×</button>}
      </div>
      <label className="inline-flex min-h-9 items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
        <input type="checkbox" checked={archived} onChange={event => setArchived(event.target.checked)} />
        {t("c3ConversationHistory.19")}
      </label>
    </div>
    {actionError && <p role="alert" className="px-3 text-xs text-[var(--color-danger)]">{t("c3ConversationHistory.30")}</p>}
    <nav aria-label={t("c3ConversationHistory.8")} className="space-y-1">
      {items.map(item => <div key={item.id} className="group relative">
      {renaming?.id === item.id ? (
        <form className="flex items-center gap-1 px-2" onSubmit={event => {
          event.preventDefault();
          if (renaming.value.trim()) void act(item, { title: renaming.value });
        }}>
          <label className="sr-only" htmlFor={`rename-${item.id}`}>{t("c3ConversationHistory.26")}</label>
          <input id={`rename-${item.id}`} autoFocus value={renaming.value} maxLength={120} disabled={busy}
            onChange={event => setRenaming({ id: item.id, value: event.target.value })}
            className="min-h-9 min-w-0 flex-1 rounded-lg border border-[var(--border-color)] bg-transparent px-2 text-sm" />
          <button type="submit" disabled={busy || !renaming.value.trim()} className="min-h-9 rounded px-2 text-xs underline">{t("c3ConversationHistory.27")}</button>
          <button type="button" onClick={() => setRenaming(null)} className="min-h-9 rounded px-2 text-xs">{t("c3ConversationHistory.28")}</button>
        </form>
      ) : <a href={`/chat?conversation_id=${encodeURIComponent(item.id)}`}
        onClick={event => {
          if (!onSelect || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault(); onSelect(item.id);
        }}
        aria-current={item.id === activeId ? "page" : undefined}
        className={`block min-h-11 break-words rounded-xl py-2 pl-3 ${typeof item.version === "number" ? "pr-10" : "pr-3"} text-sm ${item.id === activeId
          ? "bg-slate-200/70 font-semibold text-slate-900 dark:bg-slate-800 dark:text-slate-100"
          : "text-slate-600 hover:bg-slate-200/50 dark:text-slate-400 dark:hover:bg-slate-800/50"}`}>
        {item.pinned && <Pin className="mr-1 inline h-3 w-3" aria-label={t("c3ConversationHistory.32")} />}
        {item.title.trim() || t("c3ConversationHistory.9")}
      </a>}
      {typeof item.version === "number" && renaming?.id !== item.id && <button type="button"
        aria-label={t("c3ConversationHistory.20", { title: item.title.trim() || t("c3ConversationHistory.9") })}
        aria-expanded={menuFor === item.id} onClick={() => setMenuFor(menuFor === item.id ? null : item.id)}
        className="absolute right-1 top-1 inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-200/60 dark:hover:bg-slate-800">
        <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
      </button>}
      {menuFor === item.id && renaming?.id !== item.id && <div className="mx-2 mb-1 flex flex-wrap gap-1 rounded-lg border border-[var(--border-color)] p-1 text-xs">
        <>
          <button type="button" disabled={busy} onClick={() => { setRenaming({ id: item.id, value: item.title }); setMenuFor(null); }} className="min-h-9 rounded px-2 underline">{t("c3ConversationHistory.21")}</button>
          {!item.archived && <button type="button" disabled={busy} onClick={() => void act(item, { pinned: !item.pinned })} className="min-h-9 rounded px-2 underline">{t(item.pinned ? "c3ConversationHistory.23" : "c3ConversationHistory.22")}</button>}
          {item.archived
            ? <button type="button" disabled={busy} onClick={() => void act(item, { archived: false })} className="min-h-9 rounded px-2 underline">{t("c3ConversationHistory.25")}</button>
            : <button type="button" disabled={busy} onClick={async () => {
                if (await confirm({ title: `${t("c3ConversationHistory.24")}: ${item.title.trim() || t("c3ConversationHistory.9")}`,
                  description: t("c3ConversationHistory.29"),
                  confirmLabel: t("c3ConversationHistory.24"), cancelLabel: t("c3ConversationHistory.28") })) void act(item, { archived: true });
              }} className="min-h-9 rounded px-2 underline">{t("c3ConversationHistory.24")}</button>}
        </>
      </div>}
      </div>)}
    </nav>
    {state === "loading" && <p role="status" className="px-3 text-xs">{t("c3ConversationHistory.10")}</p>}
    {state === "success" && !items.length && <p className="px-3 text-xs">{t(title || archived ? "c3ConversationHistory.31" : "c3ConversationHistory.11")}</p>}
    {state === "error" && <p role="status" className="px-3 text-xs">{t("c3ConversationHistory.12")}</p>}
    {state === "forbidden" && <p role="status" className="px-3 text-xs">{t("c3ConversationHistory.13")}</p>}
    {state === "expired" && <p role="status" className="px-3 text-xs">{t("sess.1")} <a className="underline" href={sessionLoginHref()}>{t("sess.2")}</a>.</p>}
    {moreError && <p role="status" className="px-3 text-xs">{t("c3ConversationHistory.14")}</p>}
    {nextCursor && <button type="button" disabled={loadingMore} onClick={() => loadMore.current()}
      className="min-h-11 rounded-xl px-3 py-2 text-sm underline">{loadingMore ? t("c3ConversationHistory.15") : t("c3ConversationHistory.16")}</button>}
    {/* Quick prompts are suggestions; selection belongs to conversation links. */}
    <style>{`.campus-chat-history [data-conversation-history] ~ div > button {
      background-color: transparent; font-weight: 400; color: var(--color-text-muted);
    }`}</style>
  </section>;
}
