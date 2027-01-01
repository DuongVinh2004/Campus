"use client";

// Teaching-room requests waiting for approval (UAM room.approve: SUPPORT_OFFICER, SYSTEM_ADMIN). When the app shell
// knows the roles, the list is only requested for those roles; without a shell the API decides (403 renders nothing). Nobody approves their own request (the API says
// so per row with can_decide), and a rejection needs a reason that the requester is shown.
import { AsyncState } from "@/components/AsyncState";
import React, { useCallback, useEffect, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { ApiClientError } from "../../lib/api/client";
import { roomsApi, type RoomRequest } from "../../lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { clock, dayMonth, shortWeekday, slotText } from "@/lib/vn-date";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { UpcomingBookings } from "./UpcomingBookings";

const APPROVER_ROLES = ["SUPPORT_OFFICER", "SYSTEM_ADMIN"] as const;
/** The API refuses a shorter reason. */
const MIN_REASON = 3;

// onSettled: called once the queue's place on the page is known (not an approver, or the first list loaded), so a page
// can hold what sits below it until then instead of letting the queue push it down (audit N7).
// onCount: how many requests wait, or null when the queue is not this person's to work on.
export function RoomRequestsQueue({ onDecided, onSettled, onCount }: { onDecided?: () => void; onSettled?: () => void; onCount?: (count: number | null) => void }) {
  const t = useT();
  const actor = useShellActor();
  const mayApprove = shellAllows(actor, APPROVER_ROLES);
  const [items, setItems] = useState<RoomRequest[] | null>(null);
  const [allowed, setAllowed] = useState(true);
  const [decided, setDecided] = useState(0);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [unread, setUnread] = useState<string | null>(null); // the list itself could not be loaded
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      setItems((await roomsApi.requests("PENDING")).items);
      setUnread(null);
    } catch (err) {
      if (err instanceof ApiClientError && (err.status === 403 || err.status === 401)) setAllowed(false);
      else setUnread(err instanceof ApiClientError ? err.message : String(err));
    }
  }, []);

  // Shell still loading the roles: wait. Shell says the person may not approve: do not ask the API at all.
  const waiting = actor !== null && mayApprove === undefined;
  useEffect(() => { if (!waiting && mayApprove !== false) void load(); }, [load, waiting, mayApprove]);
  const settled = mayApprove === false || !allowed || items !== null || error !== null;
  useEffect(() => { if (settled) onSettled?.(); }, [settled, onSettled]);
  const count = mayApprove === false || !allowed || waiting ? null : items?.length ?? 0;
  useEffect(() => { onCount?.(count); }, [count, onCount]);

  const decide = async (r: RoomRequest, decision: "APPROVE" | "REJECT") => {
    const id = r.id;
    const ok = await confirm({
      title: decision === "APPROVE" ? t("rooms5.approveAsk") : t("rooms5.rejectAsk"),
      description: decision === "APPROVE" ? t("rooms5.approveNote") : t("rooms5.rejectNote"),
      details: [
        { label: t("rooms5.code"), value: r.code },
        { label: t("rooms5.room"), value: `${r.room_name} (${r.room_code})` },
        { label: t("week.when"), value: slotText(r.starts_at, r.ends_at, t) },
        { label: t("rooms5.requester"), value: r.owner_display ?? "" },
        ...(decision === "REJECT" ? [{ label: t("rooms5.reason"), value: reason.trim() }] : []),
      ],
      confirmLabel: decision === "APPROVE" ? t("rooms4.15") : t("rooms4.16"),
      destructive: decision === "REJECT",
    });
    if (!ok) return;
    setBusyId(id);
    setError(null);
    try {
      await roomsApi.decide(id, decision, decision === "REJECT" ? reason : "");
      setRejecting(null);
      setReason("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      await load();
      setDecided(n => n + 1);
      onDecided?.();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  if (!allowed || mayApprove === false || waiting) return null;
  return (
    <section className="campus-panel rooms-queue" aria-label={t("rooms4.11")} data-testid="room-requests">
      <p className="rooms-queue-lead">{t("rooms4.12")}</p>
      {error && <div role="alert" className="campus-alert" data-tone="danger">{error}</div>}
      {unread ? <AsyncState status="error" errorMessage={unread} onRetry={() => void load()} /> : items === null && !error && <div role="status" className="rooms-loading"><span className="sr-only">{t("rooms4.21")}</span>{[0, 1, 2].map((i) => <span key={i} className="campus-skeleton" aria-hidden="true" />)}</div>}
      {items !== null && items.length === 0 && <div className="campus-empty-state"><ClipboardCheck aria-hidden="true" /><p>{t("rooms4.13")}</p></div>}
      {items !== null && items.length > 0 && (
        <ul className="campus-entries">
          {items.map((r) => {
            const clash = (r.conflicts?.length ?? 0) > 0;
            return (
              <li key={r.id} className="campus-entry" data-testid={`room-request-${r.code}`}>
                <span className="campus-date-chip"><small>{shortWeekday(r.starts_at, t)}</small><strong>{dayMonth(r.starts_at)}</strong></span>
                <div className="campus-entry-what">
                  <strong>{r.room_name}</strong>
                  <span>{clock(r.starts_at)} – {clock(r.ends_at)} · {t("rooms3.11", { purpose: r.purpose, n: r.attendees })}</span>
                  <small>{t("rooms4.14", { name: r.owner_display ?? "" })} · {r.code}</small>
                  {clash && <span className="campus-field-error">{t("rooms4.19", { items: r.conflicts!.map((c) => c.label).join("; ") })}</span>}
                  {r.can_decide === false && <small>{t("rooms4.20")}</small>}
                </div>
                {r.can_decide !== false && rejecting !== r.id && (
                  <div className="campus-entry-actions">
                    <button type="button" className="fluent-btn-secondary" disabled={busyId === r.id} onClick={() => { setReason(""); setRejecting(r.id); }}>{t("rooms4.16")}<span className="sr-only"> {r.code}</span></button>
                    <button type="button" className="fluent-btn-primary" disabled={busyId === r.id || clash} title={clash ? t("rooms5.clashNote") : undefined} onClick={() => void decide(r, "APPROVE")} data-testid={`room-request-approve-${r.code}`}>{t("rooms4.15")}</button>
                  </div>
                )}
                {rejecting === r.id && (
                  <form className="campus-entry-form" onSubmit={(event) => { event.preventDefault(); void decide(r, "REJECT"); }}>
                    <div className="campus-field">
                      <label htmlFor={`reject-${r.id}`}>{t("rooms4.17")}</label>
                      <input id={`reject-${r.id}`} autoFocus value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} placeholder={t("rooms5.reasonHint")} aria-describedby={`reject-min-${r.id}`} />
                      <small id={`reject-min-${r.id}`}>{t("rooms6.min", { n: MIN_REASON })}</small>
                    </div>
                    <div className="campus-entry-actions">
                      <button type="button" onClick={() => { setRejecting(null); setReason(""); }} className="fluent-btn-secondary">{t("rooms4.22")}</button>
                      <button type="submit" disabled={busyId === r.id || reason.trim().length < MIN_REASON} className="btn-danger">{t("rooms4.18")}</button>
                    </div>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <UpcomingBookings version={decided} />
    </section>
  );
}
