"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, FileText, MessageSquareText } from "lucide-react";
import { problemMessage, ticketsApi, type Ticket, type TicketDetail } from "@/lib/campus-ops-api";
import { leaveBy } from "@/components/shared/unsaved";
import { useT, type MessageKey } from "@/lib/i18n";
import { rowKeys, useShortcuts } from "@/lib/shortcuts";
import { useOpened } from "@/lib/use-opened";
import { whenIn } from "@/lib/vn-date";
import { CaseStatus, isOpenStatus } from "./CaseStatus";
import { Code } from "@/components/shared/Code";
import { TicketDetailView } from "./TicketDetailView";

interface SubmittedTicketsProps {
  initialId?: string | null;
  refreshToken?: number;
  /** The list, when the page around this one has just read it. */
  loaded?: Ticket[] | null;
}

const GROUPS: { title: MessageKey; has: (ticket: Ticket) => boolean }[] = [
  { title: "case.groupYou", has: (ticket) => ticket.status === "NEED_INFO" },
  { title: "case.groupOpen", has: (ticket) => ticket.status === "SUBMITTED" || ticket.status === "IN_REVIEW" },
  { title: "case.groupDone", has: (ticket) => !isOpenStatus(ticket.status) },
];

const wide = () => window.matchMedia?.("(min-width: 960px)")?.matches ?? false;

/** The cases a student has sent: what waits for them first, the chosen one open beside the list (over it on a phone). */
export function SubmittedTickets({ initialId = null, refreshToken = 0, loaded = null }: SubmittedTicketsProps) {
  const t = useT();
  const [tickets, setTickets] = useState<Ticket[]>(loaded ?? []);
  const [loadingList, setLoadingList] = useState(!loaded);
  const [listError, setListError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(initialId);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [chosen, setChosen] = useState(initialId !== null);
  const pane = useRef<HTMLDivElement>(null);
  const latest = useRef(0);
  const fresh = useRef(loaded !== null);

  const fetchTickets = useCallback(async () => {
    try {
      const res = await ticketsApi.mine();
      setListError(null);
      setTickets(res.items || []);
    } catch (err) {
      setListError(problemMessage(err));
    } finally {
      setLoadingList(false);
    }
  }, []);

  const fetchDetail = useCallback(async (id: string) => {
    const request = ++latest.current;
    try {
      setDetailError(null);
      const data = await ticketsApi.detail(id);
      if (request === latest.current) setDetail(data);
    } catch (err) {
      if (request === latest.current) setDetailError(problemMessage(err));
    }
  }, []);

  useEffect(() => {
    if (!fresh.current) void fetchTickets();
    fresh.current = false;
    const interval = setInterval(() => void fetchTickets(), 30000);
    return () => clearInterval(interval);
  }, [fetchTickets, refreshToken]);

  const address = useOpened("id", (id) => { setChosen(id !== null); if (id) setSelectedId(id); }, { keeps: true });
  const open = useCallback((id: string) => { setSelectedId(id); setChosen(true); address(id, { over: !wide() }); }, [address]);
  useEffect(() => { if (initialId) open(initialId); }, [initialId, open]);
  useEffect(() => { if (selectedId) void fetchDetail(selectedId); }, [selectedId, fetchDetail]);

  const groups = GROUPS.map((group) => ({ ...group, items: tickets.filter(group.has) })).filter((group) => group.items.length > 0);
  // Side by side there is room for a case, so the first one is already open; on a phone the list comes first.
  const first = groups[0]?.items[0]?.id;
  useEffect(() => {
    if (!selectedId && first && wide()) setSelectedId(first);
  }, [selectedId, first]);

  const show = (id: string) => {
    open(id);
    // The pane replaces the list on a phone: bring its start into view and move the reader there.
    window.requestAnimationFrame(() => { if (!wide()) pane.current?.scrollIntoView?.({ block: "start" }); });
  };
  // Another case takes the place of this one: a word about how it was handled, or a reason to open it again, goes with it.
  const select = (id: string) => id === selectedId ? show(id) : void leaveBy(() => show(id), "leave", pane.current);
  useShortcuts(rowKeys(groups.flatMap((group) => group.items.map((row) => row.id)), selectedId, select, "submitted-ticket-"));
  const update = (next: TicketDetail) => { setDetail(next); void fetchTickets(); };

  if (loadingList) {
    return (
      <div role="status" className="case-board">
        <span className="sr-only">{t("stx.5")}</span>
        <div className="campus-panel case-list" aria-hidden="true">{[0, 1, 2, 3].map((i) => <span key={i} className="campus-skeleton case-skeleton" />)}</div>
        <div className="campus-panel case-placeholder" aria-hidden="true"><span className="campus-skeleton case-skeleton" /><span className="campus-skeleton case-skeleton" data-tall /></div>
      </div>
    );
  }
  if (listError && tickets.length === 0) {
    return (
      <div role="alert" className="campus-panel campus-empty-state">
        <AlertCircle aria-hidden="true" />
        <p>{listError}</p>
        <button type="button" className="fluent-btn-secondary" onClick={() => void fetchTickets()}>{t("stx.6")}</button>
      </div>
    );
  }
  if (tickets.length === 0) {
    return (
      <div className="campus-empty-state">
        <FileText aria-hidden="true" />
        <h2>{t("stx.7")}</h2>
        <p>{t("stx.8")}</p>
      </div>
    );
  }

  const current = detail && detail.id === selectedId ? detail : null;
  return (
    <div className="case-board" data-open={(chosen && selectedId) || undefined}>
      <section data-testid="submitted-tickets" className="campus-panel case-list" aria-label={t("stx.9")}>
        {groups.map((group) => (
          <div key={group.title}>
            <h2>{t(group.title)} <small>{group.items.length}</small></h2>
            <ul>
              {group.items.map((row) => (
                <li key={row.id}>
                  <button type="button" data-testid={`submitted-ticket-${row.id}`} aria-pressed={row.id === selectedId} className="case-row" onClick={() => select(row.id)}>
                    <strong>{row.title}</strong>
                    <span className="case-row-meta"><span><Code>{row.code}</Code></span><span>{t("case.sentAt", { when: whenIn(row.created_at, t) })}</span></span>
                    <span className="case-row-state">
                      <CaseStatus status={row.status} plain={row.status !== "NEED_INFO"} />
                      {row.overdue && isOpenStatus(row.status) && <span data-testid={`ticket-overdue-${row.id}`} className="campus-pill" data-tone="danger">{t("stx.44")}</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
      <div ref={pane} className="case-pane">
        {!selectedId ? (
          <div className="campus-panel campus-empty-state"><MessageSquareText aria-hidden="true" /><p>{t("stx.11")}</p></div>
        ) : current ? (
          <TicketDetailView key={current.id} detail={current} onChange={update} onReload={async () => { await fetchDetail(current.id); void fetchTickets(); }} onBack={() => { setChosen(false); address(null); }} />
        ) : detailError ? (
          <div data-testid="ticket-detail" role="alert" className="campus-panel campus-empty-state">
            <AlertCircle aria-hidden="true" />
            <p>{detailError}</p>
            <button type="button" className="fluent-btn-secondary" onClick={() => void fetchDetail(selectedId)}>{t("stx.6")}</button>
          </div>
        ) : (
          <div role="status" className="campus-panel case-placeholder"><span className="sr-only">{t("stx.5")}</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /><span className="campus-skeleton case-skeleton" data-tall aria-hidden="true" /></div>
        )}
      </div>
    </div>
  );
}
