"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Bot, CornerDownLeft, FileText, LayoutGrid, Search, Zap, type LucideIcon } from "lucide-react";
import { useT, type MessageKey } from "@/lib/i18n";
import { ResultCount } from "@/components/shared/ResultCount";
import { leaveBy } from "@/components/shared/unsaved";
import { markAsk } from "@/lib/ask-handoff";
import { usePageOpen } from "@/lib/features";
import { OPS_ENABLED, staffApi, ticketsApi, type Ticket } from "@/lib/campus-ops-api";
import { isTyping, shortcutsOn } from "@/lib/shortcuts";

export interface SearchPage { label: string; href: string; external?: boolean; icon?: LucideIcon; /** Other names people type for it, separated by commas. */ also?: string }
type Kind = "ask" | "action" | "page" | "ticket";
type Result = { kind: Kind; label: string; detail?: string; href: string; external?: boolean; icon?: LucideIcon };

const NONE: SearchPage[] = [];
const ICONS = { ask: Bot, action: Zap, page: LayoutGrid, ticket: FileText };
const GROUPS: Record<Kind, MessageKey> = { ask: "gsearch.groupAsk", action: "gsearch.groupAction", page: "gsearch.groupPage", ticket: "gsearch.groupTicket" };

const fold = (value: string) => value.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();

/** Every word that was typed starts a word of the text, in any order: "phong hoc" names "Đặt phòng học", "ong" does not. */
const named = (text: string, words: string[]) => { const has = fold(text).split(/[^a-z0-9]+/); return words.every(word => has.some(part => part.startsWith(word))); };

/** The text with the part that matches what was typed standing out, accents ignored as in the search itself. */
function Matched({ text, query }: { text: string; query: string }) {
  const letters = Array.from(text.normalize("NFC"));
  const at = query ? letters.map(fold).join("").indexOf(query) : -1;
  if (at < 0 || letters.some(letter => fold(letter).length !== 1)) return <>{text}</>;
  return <>{letters.slice(0, at).join("")}<mark>{letters.slice(at, at + query.length).join("")}</mark>{letters.slice(at + query.length).join("")}</>;
}

/**
 * The toolbar search. Opened empty, it offers what the person does most and every page of the menu. While typing, the line that
 * stands out is the one Enter opens: the page, action or case that carries the typed name, otherwise the question for the
 * assistant (the form posts to /chat as before). Ctrl+K or "/" focuses it. Cases come from the same APIs the case pages use, so nobody sees a case they could not open.
 */
export function GlobalSearch({ pages, inner = NONE, actions = NONE, scope, expanded = false, askHere = true }: {
  pages: SearchPage[];
  /** The parts inside those pages (a tab of the training office, of administration): found by name, never listed unasked. */
  inner?: SearchPage[];
  /** What this role starts most often, offered before anything is typed. */
  actions?: SearchPage[];
  scope: "student" | "staff" | "none"; expanded?: boolean;
  /** False on the page that has its own question box, so the two boxes do not ask for the same thing. */
  askHere?: boolean;
}) {
  const t = useT();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const loading = useRef(false);
  const chat = usePageOpen()("/chat"); // without the assistant the box finds pages and cases only

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey)) || (event.key === "/" && !isTyping(event.target) && shortcutsOn())) {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // On a phone the field is folded behind the search button; opening it puts the caret in.
  useEffect(() => { if (expanded) inputRef.current?.focus(); }, [expanded]);
  useEffect(() => { if (active >= 0) document.getElementById(`${listId}-${active}`)?.scrollIntoView?.({ block: "nearest" }); }, [active, listId]);

  const loadTickets = () => {
    if (!OPS_ENABLED || scope === "none" || tickets !== null || loading.current) return;
    loading.current = true;
    const request = scope === "student" ? ticketsApi.mine() : staffApi.queue({});
    request.then((value) => setTickets(value.items ?? [])).catch(() => setTickets([])).finally(() => { loading.current = false; });
  };

  const typed = fold(query.trim());
  const results = useMemo<Result[]>(() => {
    if (!typed) return [...actions.map(item => ({ kind: "action" as const, ...item })), ...pages.filter(item => !item.external).map(item => ({ kind: "page" as const, ...item }))];
    const ask: Result = { kind: "ask", label: t("gsearch.ask", { q: query.trim() }), href: `/chat?q=${encodeURIComponent(query.trim())}` };
    const words = typed.split(/[^a-z0-9]+/).filter(Boolean);
    const out: Result[] = [];
    let exact = false; // something carries the typed name, so it comes before the question for the assistant
    for (const [kind, items] of [["action", actions], ["page", [...pages, ...inner]]] as const) for (const { also, ...item } of items) {
      const byName = words.length > 0 && named(item.label, words);
      const other = byName || fold(item.label).includes(typed) || typed.length < 3 ? undefined : also?.split(",").map(name => name.trim()).find(name => named(name, words));
      if (!byName && !other && !fold(item.label).includes(typed)) continue;
      if (other && out.some(result => result.href.split("?")[0] === item.href)) continue; // "Đặt phòng học" already leads there
      exact ||= byName || other !== undefined;
      out.push({ kind, ...item, detail: other });
    }
    for (const ticket of tickets ?? []) {
      if (out.length >= 8) break;
      if (fold(`${ticket.code} ${ticket.title} ${ticket.service_label} ${scope === "staff" ? `${ticket.owner_display} ${ticket.owner_code}` : ""}`).includes(typed)) {
        exact ||= typed.length >= 3 && /\d/.test(typed) && fold(ticket.code).includes(typed);
        out.push({ kind: "ticket", label: `${ticket.code} · ${ticket.title}`, detail: ticket.service_label === ticket.title ? undefined : ticket.service_label,
          href: scope === "student" ? `/tickets?id=${encodeURIComponent(ticket.id)}` : `/staff?id=${encodeURIComponent(ticket.id)}` });
      }
    }
    return !chat ? out : exact ? [...out, ask] : [ask, ...out];
  }, [query, typed, pages, inner, actions, tickets, scope, chat, t]);
  // While something is typed one line always stands out, so Enter never does something the list does not show.
  const chosenAt = active >= 0 ? active : typed ? 0 : -1;

  const go = (result: Result) => {
    setOpen(false);
    if (result.kind === "ask") markAsk(query);
    if (result.external) window.open(result.href, "_blank", "noopener,noreferrer");
    else void leaveBy(() => window.location.assign(result.href)); // AppShell renders outside the app router in some surfaces
  };

  const showList = open && results.length > 0;
  const kinds = [...new Set(results.map(result => result.kind))];
  return (
    <form action="/chat" method="GET" role="search" aria-label={t("shell.searchForm")} className="campus-toolbar-search relative"
      onSubmit={(event) => {
        const chosen = showList && chosenAt >= 0 ? results[chosenAt] : undefined;
        if (chosen && chosen.kind !== "ask") { event.preventDefault(); go(chosen); return; }
        if (query.trim() && chat) markAsk(query); else event.preventDefault(); // an empty question has nothing to open
      }}>
      <Search size={18} aria-hidden="true" />
      <input ref={inputRef} aria-label={t("shell.searchLabel")} name="q" placeholder={t(askHere && chat ? "shell.searchPlaceholder" : "shell.searchPages")} value={query}
        role="combobox" aria-expanded={showList} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={showList && chosenAt >= 0 ? `${listId}-${chosenAt}` : undefined} autoComplete="off"
        onFocus={() => { setOpen(true); loadTickets(); }}
        onClick={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onChange={(event) => { setQuery(event.target.value); setActive(-1); setOpen(true); }}
        onKeyDown={(event) => {
          if (event.key === "Escape") { if (showList) setOpen(false); else event.currentTarget.blur(); return; }
          if (event.key === "Tab") { setOpen(false); return; }
          if (!showList) return;
          if (event.key === "ArrowDown") { event.preventDefault(); setActive((chosenAt + 1) % results.length); }
          else if (event.key === "ArrowUp") { event.preventDefault(); setActive(chosenAt <= 0 ? results.length - 1 : chosenAt - 1); }
        }} />
      <kbd aria-hidden="true">Ctrl K</kbd>
      <ResultCount count={open && typed ? results.length : null} />
      {showList && (
        <div className="campus-search-results">
          {/* A scrolling box is a Tab stop by itself; this one closes on Tab, which would drop the keyboard focus. */}
          <div id={listId} role="listbox" tabIndex={-1} aria-label={t("gsearch.results")} className="campus-search-list">
            {kinds.map(kind => (
              <div key={kind} role="group" aria-label={t(GROUPS[kind])} data-kind={kind}>
                <p aria-hidden="true">{t(GROUPS[kind])}</p>
                {results.map((result, index) => {
                  if (result.kind !== kind) return null;
                  const Icon = result.icon ?? ICONS[kind];
                  return (
                    <div key={`${kind}-${result.href}-${result.label}`} id={`${listId}-${index}`} role="option" aria-selected={index === chosenAt} className="campus-search-option"
                      onMouseDown={(event) => { event.preventDefault(); go(result); }} onMouseMove={() => { if (chosenAt !== index) setActive(index); }}>
                      <Icon size={18} aria-hidden="true" />
                      <span>
                        <span>{kind === "ask" ? result.label : <Matched text={result.label} query={typed} />}</span>
                        {result.detail && <small>{result.detail}</small>}
                      </span>
                      <CornerDownLeft size={16} aria-hidden="true" />
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
          <p className="campus-search-keys" aria-hidden="true"><kbd>↑</kbd><kbd>↓</kbd> {t("gsearch.keyMove")} <kbd>Enter</kbd> {t("gsearch.keyOpen")} <kbd>Esc</kbd> {t("gsearch.keyClose")}</p>
        </div>
      )}
    </form>
  );
}
