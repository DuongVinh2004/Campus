"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Bot, FileText, LayoutGrid, Search } from "lucide-react";
import { useT } from "@/lib/i18n";
import { markAsk } from "@/lib/ask-handoff";
import { OPS_ENABLED, staffApi, ticketsApi, type Ticket } from "@/lib/campus-ops-api";

export interface SearchPage { label: string; href: string; external?: boolean }
type Result = { kind: "ask" | "page" | "ticket"; label: string; detail?: string; href: string; external?: boolean };

const fold = (value: string) => value.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();

/**
 * The toolbar search. Enter with nothing chosen still asks the assistant (the form posts to /chat as before); while typing,
 * it also suggests matching pages and the person's own cases. Ctrl+K or "/" focuses it. Cases come from the same APIs the
 * case pages use, so nobody sees a case they could not open.
 */
export function GlobalSearch({ pages, scope, expanded = false, askHere = true }: {
  pages: SearchPage[]; scope: "student" | "staff" | "none"; expanded?: boolean;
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

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if ((event.key === "k" && (event.ctrlKey || event.metaKey)) || (event.key === "/" && !typing)) {
        event.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // On a phone the field is folded behind the search button; opening it puts the caret in.
  useEffect(() => { if (expanded) inputRef.current?.focus(); }, [expanded]);

  const loadTickets = () => {
    if (!OPS_ENABLED || scope === "none" || tickets !== null || loading.current) return;
    loading.current = true;
    const request = scope === "student" ? ticketsApi.mine() : staffApi.queue({});
    request.then((value) => setTickets(value.items ?? [])).catch(() => setTickets([])).finally(() => { loading.current = false; });
  };

  const results = useMemo<Result[]>(() => {
    const q = fold(query.trim());
    if (!q) return [];
    const out: Result[] = [{ kind: "ask", label: t("gsearch.ask", { q: query.trim() }), href: `/chat?q=${encodeURIComponent(query.trim())}` }];
    for (const page of pages) if (fold(page.label).includes(q)) out.push({ kind: "page", label: page.label, href: page.href, external: page.external });
    for (const ticket of tickets ?? []) {
      if (out.length >= 9) break;
      if (fold(`${ticket.code} ${ticket.title} ${ticket.service_label} ${scope === "staff" ? `${ticket.owner_display} ${ticket.owner_code}` : ""}`).includes(q)) {
        out.push({ kind: "ticket", label: `${ticket.code} · ${ticket.title}`, detail: ticket.service_label,
          href: scope === "student" ? `/tickets?id=${encodeURIComponent(ticket.id)}` : `/staff?id=${encodeURIComponent(ticket.id)}` });
      }
    }
    return out;
  }, [query, pages, tickets, scope, t]);

  const go = (result: Result) => {
    setOpen(false);
    if (result.kind === "ask") markAsk(query);
    if (result.external) window.open(result.href, "_blank", "noopener,noreferrer");
    else window.location.assign(result.href); // AppShell renders outside the app router in some surfaces
  };

  const showList = open && results.length > 0;
  return (
    <form action="/chat" method="GET" role="search" aria-label={t("shell.searchForm")} className="campus-toolbar-search relative"
      onSubmit={(event) => {
        if (showList && active > 0) { event.preventDefault(); go(results[active]); return; }
        if (query.trim()) markAsk(query);
      }}>
      <Search size={18} aria-hidden="true" />
      <input ref={inputRef} aria-label={t("shell.searchLabel")} name="q" placeholder={t(askHere ? "shell.searchPlaceholder" : "shell.searchPages")} value={query}
        role="combobox" aria-expanded={showList} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined} autoComplete="off"
        onFocus={() => { setOpen(true); loadTickets(); }}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onChange={(event) => { setQuery(event.target.value); setActive(-1); setOpen(true); }}
        onKeyDown={(event) => {
          if (!showList) return;
          if (event.key === "ArrowDown") { event.preventDefault(); setActive((i) => (i + 1) % results.length); }
          else if (event.key === "ArrowUp") { event.preventDefault(); setActive((i) => (i <= 0 ? results.length - 1 : i - 1)); }
          else if (event.key === "Escape") { setOpen(false); }
        }} />
      <kbd aria-hidden="true">Ctrl K</kbd>
      {showList && (
        <ul id={listId} role="listbox" aria-label={t("gsearch.results")}
          className="campus-search-results">
          {results.map((result, index) => {
            const Icon = result.kind === "ask" ? Bot : result.kind === "page" ? LayoutGrid : FileText;
            return (
              <li key={`${result.kind}-${result.href}`} id={`${listId}-${index}`} role="option" aria-selected={index === active}
                onMouseDown={(event) => { event.preventDefault(); go(result); }}
                className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm ${index === active ? "bg-[var(--color-primary-light)]" : "hover:bg-[var(--surface-subtle)]"}`}>
                <Icon size={18} className="shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block break-words text-[var(--text-primary)]">{result.label}</span>
                  {result.detail && <span className="block text-xs text-[var(--text-secondary)]">{result.detail}</span>}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </form>
  );
}
