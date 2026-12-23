"use client";

import React, { useState } from "react";
import { CalendarCheck } from "lucide-react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { problemMessage, roomsApi, type Booking } from "@/lib/campus-ops-api";
import { useT, type MessageKey } from "@/lib/i18n";
import { clock, dayMonth, shortWeekday, slotText } from "@/lib/vn-date";

const STATUS: Record<Booking["status"], { label: MessageKey; tone: string }> = {
  CONFIRMED: { label: "rooms2.24", tone: "success" },
  PENDING: { label: "rooms4.7", tone: "warning" },
  REJECTED: { label: "rooms4.8", tone: "danger" },
  CANCELLED: { label: "rooms2.25", tone: "neutral" },
  EXPIRED: { label: "rooms5.expired", tone: "neutral" },
};

/** The person's own bookings: the ones still ahead first, the finished and cancelled ones folded below. */
export function MyBookings({ items, loading, error, onReload, onCancelled, onFind }: {
  items: Booking[]; loading: boolean; error: string | null; onReload: () => void; onCancelled: () => void; onFind: () => void;
}) {
  const t = useT();
  const confirm = useConfirm();
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);

  // Anything that can still be cancelled counts as ahead, whatever this device's clock says.
  const isAhead = (b: Booking) => (b.status === "CONFIRMED" || b.status === "PENDING") && (b.can_cancel || new Date(b.ends_at).getTime() > Date.now());
  const ahead = items.filter(isAhead).sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const past = items.filter((b) => !isAhead(b));

  const cancel = async (b: Booking) => {
    const label = b.status === "PENDING" ? t("rooms4.10") : t("rooms2.28");
    const ok = await confirm({
      title: b.status === "PENDING" ? `${t("rooms4.10")}?` : t("rooms.21"),
      description: t("rooms5.cancelNote"),
      details: [
        { label: t("rooms5.room"), value: b.room_name },
        { label: t("week.when"), value: slotText(b.starts_at, b.ends_at, t) },
        { label: t("rooms5.code"), value: b.code },
      ],
      confirmLabel: label,
      cancelLabel: t("rooms5.keep"),
      destructive: true,
    });
    if (!ok) return;
    setCancelling(true);
    setCancelError(null);
    try {
      await roomsApi.cancel(b.id);
      window.dispatchEvent(new Event("campus:notifications-changed"));
      onCancelled();
    } catch (err) {
      setCancelError(problemMessage(err));
    } finally {
      setCancelling(false);
    }
  };

  const row = (b: Booking) => (
    <li key={b.id} className="campus-entry" data-muted={!isAhead(b) || undefined}>
      <span className="campus-date-chip"><small>{shortWeekday(b.starts_at, t)}</small><strong>{dayMonth(b.starts_at)}</strong></span>
      <div className="campus-entry-what">
        <strong>{b.room_name}</strong>
        <span>{clock(b.starts_at)} – {clock(b.ends_at)} · {t("rooms3.11", { purpose: b.purpose, n: b.attendees })}</span>
        {b.cancel_reason && <span>{t("rooms4.9", { note: b.cancel_reason })}</span>}
        {b.decision_note && !b.cancel_reason && <span>{t(b.status === "REJECTED" ? "rooms4.9" : "rooms4.26", { note: b.decision_note })}</span>}
        {isAhead(b) && b.room_status === "MAINTENANCE" && <span className="campus-warn">{t("rooms6.maintenance")}</span>}
        <small>{t("rooms5.code")} {b.code}</small>
      </div>
      <span className="campus-pill" data-tone={STATUS[b.status].tone}>{t(STATUS[b.status].label)}</span>
      {b.can_cancel && isAhead(b) && (
        <button type="button" data-testid={`booking-cancel-${b.code}`} className="fluent-btn-secondary" disabled={cancelling} onClick={() => void cancel(b)}>
          {b.status === "PENDING" ? t("rooms4.10") : t("rooms2.28")}
        </button>
      )}
    </li>
  );

  return (
    <section id="my-bookings" data-testid="my-bookings" className="campus-panel rooms-mine" aria-label={t("rooms.20")}>
      {cancelError && <div role="alert" className="campus-alert" data-tone="danger">{cancelError}</div>}
      {error ? (
        <div role="alert" className="campus-empty-state">
          <p>{error}</p>
          <button type="button" className="fluent-btn-secondary" onClick={onReload}>{t("rooms2.9")}</button>
        </div>
      ) : loading && items.length === 0 ? (
        <div role="status" className="rooms-loading"><span className="sr-only">{t("rooms2.22")}</span>{[0, 1, 2].map((i) => <span key={i} className="campus-skeleton" aria-hidden="true" />)}</div>
      ) : (
        <>
          {ahead.length > 0 ? <ul className="campus-entries">{ahead.map(row)}</ul> : (
            <div className="campus-empty-state">
              <CalendarCheck aria-hidden="true" />
              <p>{t("rooms2.23")}</p>
              <button type="button" className="fluent-btn-primary" onClick={onFind}>{t("rooms5.find")}</button>
            </div>
          )}
          {past.length > 0 && (
            <details className="campus-more">
              <summary>{t("rooms5.past", { n: past.length })}</summary>
              <ul className="campus-entries">{past.map(row)}</ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
