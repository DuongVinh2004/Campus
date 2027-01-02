"use client";

import { DoneMark } from "@/components/brand/DoneMark";
import React, { useRef, useState } from "react";
import { X } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { IconButton } from "@/components/shared/IconButton";
import { ApiClientError, problemMessage, roomsApi, type BookingPreview, type Room } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { dayName } from "@/lib/vn-date";
import { formatHold } from "./slots";

export interface Slot { date: string; start: string; end: string }

/**
 * Two steps, one main button at a time: say what the room is for, then read the checked summary and confirm. Nothing is
 * booked before the second step, and the server checks the slot again when it confirms.
 */
export function RoomBookingDialog({ room, slot, people, onClose, onPick, onBooked, onCheckMine }: {
  /** How many people the person was looking a room for. */
  people?: number;
  room: Room; slot: Slot; onClose: () => void; onPick: (roomId: string, slot: Slot) => void; onBooked: () => void; onCheckMine: () => void;
}) {
  const t = useT();
  const [purpose, setPurpose] = useState("");
  const [attendees, setAttendees] = useState(() => Math.min(room.capacity, Math.max(1, people ?? 1)));
  const [preview, setPreview] = useState<BookingPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // What is wrong with one of the two fields, said under that field.
  const [wrong, setWrong] = useState<{ at: "purpose" | "people"; text: string } | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const [networkUncertain, setNetworkUncertain] = useState(false);
  // One key per confirmation attempt, reused when the person retries after a network failure.
  const [idempotencyKey, setIdempotencyKey] = useState(() => roomsApi.newKey());
  const [done, setDone] = useState<{ code: string; pending: boolean } | null>(null);
  const asRequest = room.booking_mode === "REQUEST";
  const changed = () => { setPreview(null); setError(null); setWrong(null); setNetworkUncertain(false); };
  const refuse = (at: "purpose" | "people", text: string) => { setError(null); setWrong({ at, text }); form.current?.querySelector<HTMLElement>(at === "purpose" ? "textarea" : "input")?.focus(); };
  const fieldProps = (at: "purpose" | "people") => wrong?.at === at ? { "aria-invalid": true, "aria-describedby": `booking-${at}-wrong` } : {};
  const fieldWrong = (at: "purpose" | "people") => wrong?.at === at && <p id={`booking-${at}-wrong`} role="alert" className="campus-field-error">{wrong.text}</p>;

  const check = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = purpose.trim();
    if (text.length < 3 || text.length > 200) { refuse("purpose", t("rooms.28")); return; }
    if (!(attendees >= 1)) { refuse("people", t("rooms3.few")); return; }
    if (attendees > room.capacity) { refuse("people", t("rooms3.1", { n: attendees, max: room.capacity })); return; }
    setBusy(true);
    changed();
    try {
      setPreview(await roomsApi.preview({ room_id: room.id, ...slot, purpose: text, attendees }));
      setIdempotencyKey(roomsApi.newKey());
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const book = async () => {
    if (!preview?.can_confirm) return;
    setBusy(true);
    setError(null);
    setNetworkUncertain(false);
    try {
      const res = await roomsApi.confirm(preview.preview_id, idempotencyKey);
      setDone({ code: res.code, pending: res.status === "PENDING" });
      window.dispatchEvent(new Event("campus:notifications-changed"));
      onBooked();
    } catch (err) {
      if (err instanceof ApiClientError && (err.status === 0 || err.status === 504)) setNetworkUncertain(true);
      else setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const alternatives = preview && !preview.can_confirm ? preview.alternatives ?? [] : [];

  return (
    <AccessibleDialog closeOnBackdrop={false} open onClose={onClose} preventClose={busy} labelledBy="booking-dialog-title" className="campus-sheet" testId="booking-dialog">
      <div className="campus-sheet-head">
        <h2 id="booking-dialog-title">{done ? (done.pending ? t("rooms4.5") : t("rooms.15")) : asRequest ? t("rooms4.4") : t("rooms2.18")}</h2>
        <IconButton label={t("rooms.35")} icon={<X size={20} />} onClick={onClose} disabled={busy} />
      </div>

      {done ? (
        <>
          <div className="campus-done" role="status">
            <DoneMark size={60} />
            <p>{done.pending ? t("rooms4.6") : t("rooms3.7")} <strong>{done.code}</strong></p>
            <p>{room.display_name}<br />{dayName(slot.date, t)}, {slot.start} – {slot.end}</p>
          </div>
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" onClick={onCheckMine}>{t("rooms5.seeMine")}</button>
            <button type="button" className="fluent-btn-primary" data-autofocus onClick={onClose}>{t("rooms2.19")}</button>
          </div>
        </>
      ) : preview?.can_confirm ? (
        <>
          <dl className="campus-facts">
            <div><dt>{t("rooms5.room")}</dt><dd>{room.display_name}</dd></div>
            <div><dt>{t("week.when")}</dt><dd>{dayName(slot.date, t)}, {slot.start} – {slot.end}</dd></div>
            <div><dt>{t("rooms5.purpose")}</dt><dd>{purpose.trim()}</dd></div>
            <div><dt>{t("rooms5.people")}</dt><dd>{attendees}</dd></div>
          </dl>
          <div className="campus-alert mt-4 flex-col gap-1" data-tone="success">
            <p className="font-semibold">{t("rooms.17")}</p>
            {preview.notice && <p>{preview.notice}</p>}
            <p>{formatHold(preview.expires_at)}</p>
          </div>
          {networkUncertain && (
            <div role="alert" className="campus-alert mt-3 flex-col gap-2" data-tone="warning">
              <p className="font-semibold">{t("rooms.18")}</p>
              <p>{t("rooms.19")}</p>
              <button type="button" className="fluent-btn-secondary" onClick={onCheckMine}>{t("rooms2.21")}</button>
            </div>
          )}
          {error && <div role="alert" className="campus-alert mt-3" data-tone="danger">{error}</div>}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={changed}>{t("rooms5.back")}</button>
            <button type="button" data-testid="booking-confirm-button" className="fluent-btn-primary" disabled={busy} onClick={() => void book()}>
              {busy ? t("rooms.39") : preview.approval_required ? t("rooms4.4") : t("rooms.40")}
            </button>
          </div>
        </>
      ) : (
        <form ref={form} className="campus-form" noValidate onSubmit={(event) => void check(event)}>
          <p className="room-picked"><strong>{room.display_name}</strong><span>{dayName(slot.date, t)}, {slot.start} – {slot.end}</span></p>
          <div className="campus-field">
            <label htmlFor="purpose-input">{t("rooms2.20")}</label>
            <textarea id="purpose-input" {...fieldProps("purpose")} data-autofocus rows={3} maxLength={200} value={purpose} onChange={(e) => { setPurpose(e.target.value); changed(); }} placeholder={t(asRequest ? "rooms5.requestHint" : "rooms.36")} />
            {fieldWrong("purpose")}
          </div>
          <div className="campus-field">
            <label htmlFor="attendees-input">{t("rooms5.people")} <small>{t("rooms3.8", { max: room.capacity })}</small></label>
            <input id="attendees-input" {...fieldProps("people")} type="number" inputMode="numeric" min="1" max={room.capacity} value={attendees || ""} onChange={(e) => { setAttendees(Number(e.target.value)); changed(); }} />
            {fieldWrong("people")}
          </div>
          {error && <p role="alert" className="campus-field-error">{error}</p>}
          {preview && preview.problems.length > 0 && (
            <div role="alert" className="campus-alert flex-col gap-1" data-tone="danger">
              <p className="font-semibold">{t("rooms.16")}</p>
              {preview.problems.map((p) => <p key={p}>{p}</p>)}
            </div>
          )}
          {/* SVC-JRN-005: a taken slot comes with other choices that are free now */}
          {alternatives.length > 0 && (
            <div className="room-alternatives" data-testid="booking-alternatives">
              <p>{t("rooms3.12")}</p>
              <ul>
                {alternatives.map((alt) => (
                  <li key={`${alt.room_id}-${alt.start}`}>
                    <button type="button" className="fluent-btn-secondary" onClick={() => { onPick(alt.room_id, { date: alt.date, start: alt.start, end: alt.end }); changed(); }}>
                      {t("rooms3.13", { room: alt.room_code, start: alt.start, end: alt.end })}
                    </button>
                    <span>{alt.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" onClick={onClose}>{t("rooms5.cancel")}</button>
            <button type="submit" data-testid="booking-preview-button" className="fluent-btn-primary" disabled={busy}>{busy ? t("rooms.37") : t("rooms.38")}</button>
          </div>
        </form>
      )}
    </AccessibleDialog>
  );
}
