"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { problemMessage, roomsApi, type RoomRequest } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { clock, dayMonth, shortWeekday, slotText } from "@/lib/vn-date";

const MIN_REASON = 5;

/** Bookings that are still to come, for the officers who manage rooms (UAM room.cancel): a room that breaks down or is
 *  needed for something else is taken back here, with the reason the person who booked it reads. Loaded when opened, and again when `version` changes (a request was just decided). */
export function UpcomingBookings({ version = 0 }: { version?: number }) {
  const t = useT();
  const confirm = useConfirm();
  const [items, setItems] = useState<RoomRequest[] | null>(null);
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      setItems((await roomsApi.requests("CONFIRMED")).items);
    } catch (err) {
      setError(problemMessage(err));
    }
  }, []);

  const opened = items !== null;
  useEffect(() => { if (version > 0 && opened) void load(); }, [version, opened, load]);

  const cancel = async (event: React.FormEvent, b: RoomRequest) => {
    event.preventDefault();
    const why = reason.trim();
    if (why.length < MIN_REASON) return;
    const ok = await confirm({
      title: t("rooms6.cancelAsk"),
      description: t("rooms6.cancelNote"),
      details: [
        { label: t("rooms5.code"), value: b.code },
        { label: t("rooms5.room"), value: `${b.room_name} (${b.room_code})` },
        { label: t("week.when"), value: slotText(b.starts_at, b.ends_at, t) },
        { label: t("rooms6.owner"), value: b.owner_display ?? "" },
        { label: t("rooms5.reason"), value: why },
      ],
      confirmLabel: t("rooms2.28"),
      cancelLabel: t("rooms5.keep"),
      destructive: true,
    });
    if (!ok) return;
    try {
      setBusy(true);
      setError(null);
      await roomsApi.cancel(b.id, why);
      setCancelling(null);
      setReason("");
      await load();
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="campus-more" data-testid="upcoming-bookings" onToggle={(event) => { if (event.currentTarget.open && items === null) void load(); }}>
      <summary>{t("rooms6.title")}</summary>
      {error && <div role="alert" className="campus-alert" data-tone="danger">{error}</div>}
      {items === null && !error && <p role="status">{t("rooms2.22")}</p>}
      {items?.length === 0 && <p>{t("rooms6.none")}</p>}
      {items !== null && items.length > 0 && (
        <ul className="campus-entries">
          {items.map((b) => (
            <li key={b.id} className="campus-entry" data-testid={`upcoming-${b.code}`}>
              <span className="campus-date-chip"><small>{shortWeekday(b.starts_at, t)}</small><strong>{dayMonth(b.starts_at)}</strong></span>
              <div className="campus-entry-what">
                <strong>{b.room_name}</strong>
                <span>{clock(b.starts_at)} – {clock(b.ends_at)} · {t("rooms3.11", { purpose: b.purpose, n: b.attendees })}</span>
                <small>{t("rooms6.by", { name: b.owner_display ?? "" })} · {b.code}</small>
              </div>
              {b.can_cancel && cancelling !== b.id && (
                <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => { setReason(""); setCancelling(b.id); }}>{t("rooms2.28")}<span className="sr-only"> {b.code}</span></button>
              )}
              {cancelling === b.id && (
                <form className="campus-entry-form" onSubmit={(event) => void cancel(event, b)}>
                  <div className="campus-field">
                    <label htmlFor={`cancel-${b.id}`}>{t("rooms6.reason")}</label>
                    <input id={`cancel-${b.id}`} autoFocus value={reason} onChange={(event) => setReason(event.target.value)} maxLength={200} placeholder={t("rooms5.reasonHint")} aria-describedby={`cancel-min-${b.id}`} />
                    <small id={`cancel-min-${b.id}`}>{t("rooms6.min", { n: MIN_REASON })}</small>
                  </div>
                  <div className="campus-entry-actions">
                    <button type="button" className="fluent-btn-secondary" onClick={() => { setCancelling(null); setReason(""); }}>{t("rooms4.22")}</button>
                    <button type="submit" className="btn-danger" disabled={busy || reason.trim().length < MIN_REASON}>{t("rooms2.28")}</button>
                  </div>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
