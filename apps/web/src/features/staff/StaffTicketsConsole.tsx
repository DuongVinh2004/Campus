"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Flag, Inbox, MessageSquareText, RefreshCw, Search } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { Forbidden } from "@/components/Forbidden";
import { ResultCount } from "@/components/shared/ResultCount";
import { CaseStatus, DESK_NEW, DESK_WAITING, isOpenStatus } from "@/features/tickets/CaseStatus";
import { ApiClientError, problemMessage, staffApi, type StaffQueue, type Ticket, type TicketDetail, type TicketStatus } from "@/lib/campus-ops-api";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/session-message";
import { sessionLoginHref } from "@/features/chat/local-session";
import { searchKey } from "@/features/knowledge/platform-model";
import { rowKeys, useShortcuts } from "@/lib/shortcuts";
import { StaffCase, focusReply } from "./StaffCase";
import { dueText } from "./due-text";
import { leaveBy } from "@/components/shared/unsaved";
import { useOpened } from "@/lib/use-opened";
import { Code } from "@/components/shared/Code";
import { useDeskDrafts } from "./desk-drafts";

export interface StaffTicketsConsoleProps {
  initialId?: string | null;
}

type FilterKey = "open" | "SUBMITTED" | "IN_REVIEW" | "NEED_INFO" | "closed";

const FILTERS: { key: FilterKey; label: string; has: (status: TicketStatus) => boolean }[] = [
  { key: "open", label: "Đang mở", has: isOpenStatus },
  { key: "SUBMITTED", label: DESK_NEW, has: (status) => status === "SUBMITTED" },
  { key: "IN_REVIEW", label: "Đang xử lý", has: (status) => status === "IN_REVIEW" },
  { key: "NEED_INFO", label: DESK_WAITING, has: (status) => status === "NEED_INFO" },
  { key: "closed", label: "Đã đóng", has: (status) => !isOpenStatus(status) },
];
const EMPTY: Record<FilterKey, string> = {
  open: "Không còn hồ sơ nào đang mở.",
  SUBMITTED: "Không có hồ sơ nào chờ nhận.",
  IN_REVIEW: "Không có hồ sơ nào đang xử lý.",
  NEED_INFO: "Không có hồ sơ nào chờ sinh viên bổ sung.",
  closed: "Chưa có hồ sơ nào đã đóng.",
};
const wide = () => window.matchMedia?.("(min-width: 960px)")?.matches ?? false;

/** The officers' desk: the queue on the left, the case being worked on at the right (one after the other on a phone). */
export function StaffTicketsConsole({ initialId = null }: StaffTicketsConsoleProps) {
  const [queue, setQueue] = useState<StaffQueue | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);
  // 403: this account may not work the queue. Retrying or polling cannot change that.
  const [queueForbidden, setQueueForbidden] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  // The last quiet refresh failed: what is on screen is older than it looks.
  const [stale, setStale] = useState(false);

  const [filter, setFilter] = useState<FilterKey>("open");
  const [mineOnly, setMineOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [unit, setUnit] = useState("");

  const [selectedId, setSelectedId] = useState<string | null>(initialId);
  const [chosen, setChosen] = useState(initialId !== null);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  // What an officer has typed stays with its case: opening another one to compare, or another page, must not lose it.
  const [drafts, setDraft] = useDeskDrafts();
  // The student wrote while the case was open: the officer is told, because their half-written answer may no longer fit.
  const [news, setNews] = useState<string | null>(null);
  const pane = useRef<HTMLDivElement>(null);
  const latestQueue = useRef(0);
  const latestDetail = useRef(0);

  const loadQueue = useCallback(async (quiet = false) => {
    const request = ++latestQueue.current;
    try {
      const result = await staffApi.queue({ mine: mineOnly || undefined, q: query || undefined, unit: unit || undefined });
      if (request !== latestQueue.current) return;
      setQueue(result);
      setQueueError(null);
      setStale(false);
    } catch (err) {
      if (request !== latestQueue.current) return;
      if (err instanceof ApiClientError && err.status === 403) setQueueForbidden(true);
      if (quiet) setStale(true); else setQueueError(problemMessage(err));
    }
  }, [mineOnly, query, unit]);

  const loadDetail = useCallback(async (id: string) => {
    const request = ++latestDetail.current;
    try {
      setDetailError(null);
      const result = await staffApi.detail(id);
      if (request === latestDetail.current) setDetail(result);
    } catch (err) {
      if (request === latestDetail.current) { setDetail(null); setDetailError(problemMessage(err)); }
    }
  }, []);

  // The open case is read again with the queue, quietly: a failure leaves it as it is.
  const shownDetail = useRef(detail);
  shownDetail.current = detail;
  const refreshDetail = useCallback(async () => {
    const before = shownDetail.current;
    if (!before) return;
    const request = latestDetail.current;
    try {
      const next = await staffApi.detail(before.id);
      if (request !== latestDetail.current || shownDetail.current !== before) return; // opened, changed or left meanwhile
      const seen = new Set(before.events.map((event) => event.id));
      if (next.events.every((event) => seen.has(event.id)) && next.status === before.status && next.assignee_display === before.assignee_display) return;
      if (next.events.some((event) => !seen.has(event.id) && event.actor_role === "STUDENT")) setNews(next.id);
      setDetail(next);
    } catch { /* the queue's own refresh says when the screen is behind */ }
  }, []);

  useEffect(() => { const timer = setTimeout(() => setQuery(search.trim()), 300); return () => clearTimeout(timer); }, [search]);

  useEffect(() => {
    if (queueForbidden) return;
    void loadQueue();
    const interval = setInterval(() => { void loadQueue(true); void refreshDetail(); }, 30000);
    return () => clearInterval(interval);
  }, [loadQueue, refreshDetail, queueForbidden]);

  const address = useOpened("id", (id) => { setChosen(id !== null); if (id) setSelectedId(id); }, { keeps: true });
  const openCase = useCallback((id: string) => { setSelectedId(id); setChosen(true); address(id, { over: !wide() }); }, [address]);
  useEffect(() => { if (initialId) openCase(initialId); }, [initialId, openCase]);
  useEffect(() => { setNews(null); if (selectedId) void loadDetail(selectedId); }, [selectedId, loadDetail]);

  const found = useMemo(() => {
    const needle = searchKey(search.trim());
    const items = queue?.items ?? [];
    return needle ? items.filter((it) => [it.code, it.title, it.owner_display, it.owner_code].some((text) => searchKey(text).includes(needle))) : items;
  }, [queue, search]);
  const items = useMemo(() => found.filter((it) => FILTERS.find((option) => option.key === filter)!.has(it.status)), [found, filter]);

  // The server counts the whole queue of an office; "Của tôi" and a search are counted from what they return.
  const narrowed = mineOnly || search.trim() !== "";
  const countOf = (has: (status: TicketStatus) => boolean) => narrowed
    ? found.filter((it) => has(it.status)).length
    : Object.entries(queue?.counts ?? {}).reduce((sum, [status, n]) => sum + (has(status as TicketStatus) ? n : 0), 0);
  const hidden = narrowed ? 0 : countOf(FILTERS.find((option) => option.key === filter)!.has) - items.length;

  const late = items.filter((it) => it.overdue && isOpenStatus(it.status));
  const groups = late.length > 0 && late.length < items.length
    ? [{ title: "Quá hạn", items: late }, { title: "Còn hạn", items: items.filter((it) => !late.includes(it)) }]
    : [{ title: null, items }];

  // Side by side there is room for a case, so the first one is already open; on a phone the queue comes first.
  const first = groups[0].items[0]?.id;
  useEffect(() => { if (!selectedId && first && wide()) setSelectedId(first); }, [selectedId, first]);

  const reading = useRef(false); // opened with Enter: the keyboard goes along to the case, past the rest of the queue
  const shownId = detail?.id === selectedId ? detail?.id : undefined;
  useEffect(() => {
    if (!reading.current || !shownId) return;
    reading.current = false;
    document.getElementById("desk-case-title")?.focus({ preventScroll: true });
  }, [shownId]);
  const show = (id: string) => {
    openCase(id);
    window.requestAnimationFrame(() => { if (!wide()) pane.current?.scrollIntoView?.({ block: "start" }); });
  };
  // The answer waits with its case; an internal note, a reason or a transfer being written would go.
  const select = (id: string) => id === selectedId ? show(id) : void leaveBy(() => show(id), "leave", pane.current);
  useShortcuts({
    ...rowKeys(groups.flatMap((group) => group.items.map((row) => row.id)), selectedId, select, "staff-ticket-"),
    r: focusReply,
  });
  const refresh = async () => {
    setRefreshing(true);
    await Promise.all([loadQueue(), selectedId ? loadDetail(selectedId) : undefined]);
    setRefreshing(false);
  };
  const reload = async (id: string) => { setNews(null); await Promise.all([loadQueue(true), loadDetail(id)]); };

  const open = queue && !queueForbidden ? Object.entries(queue.counts).reduce((sum, [status, n]) => sum + (isOpenStatus(status as TicketStatus) ? n : 0), 0) : null;
  const current = detail && detail.id === selectedId ? detail : null;

  return (
    <div data-testid="staff-console" className="campus-page">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />Hàng đợi hồ sơ</h1>
          <p>{queue?.own_units ? `Hồ sơ của ${queue.own_units.join(", ")}. ` : ""}{open === null || narrowed || unit ? "Nhận hồ sơ, trả lời sinh viên và báo kết quả." : open === 0 ? "Không còn hồ sơ nào đang mở." : `${open} hồ sơ đang mở${queue!.overdue > 0 ? `, ${queue!.overdue} hồ sơ đã quá hạn` : ", không hồ sơ nào quá hạn"}.`}</p>
        </div>
        {!queueForbidden && <IconButton label="Tải lại" variant="outline" disabled={refreshing} onClick={() => void refresh()} icon={<RefreshCw size={20} className={refreshing ? "animate-spin" : undefined} />} />}
      </header>

      {queueForbidden ? (
        <Forbidden who="cán bộ xử lý hồ sơ" />
      ) : queueError && !queue ? (
        <div role="alert" className="campus-panel campus-empty-state" data-tone="danger">
          <AlertCircle aria-hidden="true" />
          <h2>Chưa tải được hàng đợi</h2>
          <p>{queueError}</p>
          {queueError === SESSION_EXPIRED_MESSAGE ? <a className="fluent-btn-primary" href={sessionLoginHref()}>Đăng nhập lại</a>
            : <button type="button" className="fluent-btn-secondary" onClick={() => void loadQueue()}>Thử lại</button>}
        </div>
      ) : (
        <div className="desk" data-open={(chosen && selectedId) || undefined}>
          <div className="desk-tools">
            <div className="campus-quick" role="group" aria-label="Lọc theo trạng thái">
              {FILTERS.map((option) => (
                <button key={option.key} type="button" data-testid={`staff-filter-${option.key}`} aria-pressed={filter === option.key} onClick={() => setFilter(option.key)}>
                  {option.label}{queue && <small>{countOf(option.has)}</small>}
                </button>
              ))}
            </div>
          </div>
          <div className="case-board desk-board" data-open={(chosen && selectedId) || undefined}>
            <section className="campus-panel case-list desk-list" aria-label="Danh sách hồ sơ">
              <div className="desk-find">
                <div className="desk-search">
                  <Search size={18} aria-hidden="true" />
                  <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Mã hồ sơ, tiêu đề, sinh viên" aria-label="Tìm hồ sơ theo mã, tiêu đề hoặc sinh viên" />
                </div>
                <div className="desk-narrow">
                  {(queue?.units?.length ?? 0) > 1 && (
                    <select data-testid="staff-unit-filter" aria-label="Đơn vị" value={unit} onChange={(event) => setUnit(event.target.value)}>
                      <option value="">Tất cả đơn vị</option>
                      {queue!.units!.map((option) => <option key={option.key} value={option.key}>{option.label} ({option.open})</option>)}
                    </select>
                  )}
                  <label className="desk-mine"><input type="checkbox" checked={mineOnly} onChange={(event) => setMineOnly(event.target.checked)} />Của tôi</label>
                </div>
              </div>
              <ResultCount count={queue ? items.length : null} />
              <p className="desk-keys">Bấm <kbd>?</kbd> để xem phím tắt</p>
              {queueError && <p role="alert" className="campus-field-error">{queueError}{queueError === SESSION_EXPIRED_MESSAGE && <> <a href={sessionLoginHref()}>Đăng nhập lại</a></>}</p>}
              {stale && queue && !queueError && <p role="status" className="desk-stale">Chưa cập nhật được hàng đợi, danh sách có thể đã cũ. Trang sẽ tự thử lại.</p>}
              {!queue ? (
                <div role="status">
                  <span className="sr-only">Đang tải hàng đợi…</span>
                  {[0, 1, 2, 3, 4].map((i) => <span key={i} className="campus-skeleton case-skeleton" aria-hidden="true" />)}
                </div>
              ) : items.length === 0 ? (
                <div className="campus-empty-state desk-empty">
                  <Inbox aria-hidden="true" />
                  <p>{narrowed ? "Không có hồ sơ nào khớp." : EMPTY[filter]}</p>
                  {narrowed && <button type="button" className="campus-text-button" onClick={() => { setSearch(""); setMineOnly(false); }}>Bỏ bộ lọc</button>}
                </div>
              ) : groups.map((group) => (
                <div key={group.title ?? "all"}>
                  {group.title && <h2>{group.title} <small>{group.items.length}</small></h2>}
                  <ul>{group.items.map((row) => <li key={row.id}><QueueRow row={row} pressed={row.id === selectedId} onOpen={(byKeyboard) => {
                    if (byKeyboard && row.id === shownId) document.getElementById("desk-case-title")?.focus();
                    else { reading.current = byKeyboard; select(row.id); }
                  }} /></li>)}</ul>
                </div>
              ))}
              {queue && hidden > 0 && items.length > 0 && <p className="desk-rest">Còn {hidden} hồ sơ chưa hiện. Tìm theo mã hoặc tên sinh viên để mở.</p>}
            </section>

            <div ref={pane} className="case-pane" data-testid="staff-detail">
              {!selectedId ? (
                <div className="campus-panel campus-empty-state"><MessageSquareText aria-hidden="true" /><p>Chọn một hồ sơ để xem nội dung và trả lời.</p></div>
              ) : current ? (
                <StaffCase key={current.id} detail={current} news={news === current.id} draft={drafts[current.id] ?? ""} onDraft={(text) => setDraft(current.id, text)}
                  onReload={() => reload(current.id)} onReplaced={(next) => { setDetail(next); void loadQueue(true); }} onBack={() => { setChosen(false); address(null); }} />
              ) : detailError ? (
                <div role="alert" className="campus-panel campus-empty-state" data-tone="danger">
                  <AlertCircle aria-hidden="true" />
                  <h2>Chưa mở được hồ sơ này</h2>
                  <p>{detailError}</p>
                  {detailError === SESSION_EXPIRED_MESSAGE ? <a className="fluent-btn-primary" href={sessionLoginHref()}>Đăng nhập lại</a>
                    : <button type="button" className="fluent-btn-secondary" onClick={() => void loadDetail(selectedId)}>Thử lại</button>}
                </div>
              ) : (
                <div role="status" className="campus-panel case-placeholder"><span className="sr-only">Đang tải hồ sơ…</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /><span className="campus-skeleton case-skeleton" data-tall aria-hidden="true" /></div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function QueueRow({ row, pressed, onOpen }: { row: Ticket; pressed: boolean; onOpen: (byKeyboard: boolean) => void }) {
  const due = isOpenStatus(row.status) && !row.sla_paused && row.due_at ? dueText(row.due_at) : null;
  return (
    <button type="button" data-testid={`staff-ticket-${row.id}`} aria-pressed={pressed} className="case-row" onClick={(event) => onOpen(event.detail === 0)}>
      <strong>{row.title}</strong>
      <span className="case-row-meta"><span>{row.owner_display}</span><span><Code>{row.code}</Code></span></span>
      <span className="case-row-state">
        <CaseStatus status={row.status} desk plain />
        {row.priority === "HIGH" && <span className="campus-pill" data-tone="warning" data-plain><Flag size={14} aria-hidden="true" />Ưu tiên cao</span>}
        {due && <span className={due.late ? "campus-pill" : "desk-due"} data-tone={due.late ? "danger" : undefined}>{due.text}</span>}
      </span>
    </button>
  );
}
