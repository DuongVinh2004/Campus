"use client";

import React, { useId, useState } from "react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { problemMessage, roomsApi, type Room, type RoomStatusChange } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";

const MIN_REASON = 5;

/** For the officers who manage rooms (UAM room.maintain): take a room out of use, or put it back. The dialog stays open
 *  after the change, because what the officer must do next (the bookings and classes already in the room) is said there. */
export function RoomStatusAction({ room, onChanged }: { room: Room; onChanged: () => void }) {
  const t = useT();
  const id = useId();
  const down = room.status === "MAINTENANCE";
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<RoomStatusChange | null>(null);

  const close = () => {
    setOpen(false);
    setError(null);
    setReason("");
    if (done) { setDone(null); onChanged(); }
  };
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    try {
      setBusy(true);
      setError(null);
      setDone(await roomsApi.setStatus(room.id, down ? "ACTIVE" : "MAINTENANCE", reason.trim()));
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const affected = done && done.room.status === "MAINTENANCE" ? done : null;
  return (
    <>
      <button type="button" className="campus-text-button" data-testid={`room-status-${room.room_code}`} onClick={() => setOpen(true)}>
        {down ? t("rooms6.reopen") : t("rooms6.close")}<span className="sr-only"> {room.room_code}</span>
      </button>
      <AccessibleDialog closeOnBackdrop={false} open={open} onClose={close} preventClose={busy} labelledBy={`${id}-title`} describedBy={`${id}-note`} className="campus-sheet">
        <form onSubmit={(event) => void submit(event)}>
          <div className="campus-sheet-head">
            <h2 id={`${id}-title`}>{done ? t(affected ? "rooms6.closed" : "rooms6.reopened", { room: room.room_code }) : t(down ? "rooms6.reopenAsk" : "rooms6.closeAsk", { room: room.room_code })}</h2>
          </div>
          <div id={`${id}-note`} className="campus-sheet-lead">
            {!done && <p>{t(down ? "rooms6.reopenNote" : "rooms6.closeNote")}</p>}
            {done && !affected && <p role="status">{t("rooms6.reopenedNote")}</p>}
            {affected && <p role="status">{affected.bookings === 0 && affected.lessons === 0 ? t("rooms6.closedFree") : [
              affected.bookings > 0 && t("rooms6.closedBookings", { n: affected.bookings }),
              affected.lessons > 0 && t("rooms6.closedLessons", { n: affected.lessons }),
            ].filter(Boolean).join(" ")}</p>}
          </div>
          {!down && !done && (
            <div className="campus-field">
              <label htmlFor={`${id}-reason`}>{t("rooms6.closeReason")}</label>
              <input id={`${id}-reason`} data-autofocus value={reason} onChange={(event) => setReason(event.target.value)} maxLength={200} placeholder={t("rooms5.reasonHint")} aria-describedby={`${id}-min`} />
              <small id={`${id}-min`}>{t("rooms6.min", { n: MIN_REASON })}</small>
            </div>
          )}
          {error && <p role="alert" className="campus-field-error mt-3">{error}</p>}
          <div className="campus-sheet-foot">
            {done ? <button type="button" className="fluent-btn-primary" onClick={close}>{t("rooms5.cancel")}</button> : <>
              <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={close}>{t("rooms4.22")}</button>
              <button type="submit" className="fluent-btn-primary" disabled={busy || (!down && reason.trim().length < MIN_REASON)}>{t(down ? "rooms6.reopen" : "rooms6.close")}</button>
            </>}
          </div>
        </form>
      </AccessibleDialog>
    </>
  );
}
