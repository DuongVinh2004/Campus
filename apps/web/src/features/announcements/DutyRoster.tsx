"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useConfirm } from "@/components/shared/ConfirmProvider";
import { DateInput } from "@/components/shared/DateInput";
import { ApiClientError } from "@/lib/api/client";
import { useFeature } from "@/lib/features";
import { addDays, fullDate, vnToday } from "@/lib/vn-date";
import { announcementsApi, type DutyTurn, type DutyView } from "../../lib/announcements-api";

const message = (error: unknown) => (error instanceof Error && error.message ? error.message : "Không thực hiện được. Hãy thử lại.");

/** Who may send an urgent notice at once and be read by the second person afterwards. Staff see the list, an administrator changes it. */
export function DutyRoster() {
  const on = useFeature("announcements.second_approval");
  const confirm = useConfirm();
  const [view, setView] = useState<DutyView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [person, setPerson] = useState("");
  const [from, setFrom] = useState(vnToday());
  const [to, setTo] = useState(addDays(vnToday(), 6));
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => announcementsApi.duty().then(next => { setView(next); setError(null); })
    .catch(e => { if (!(e instanceof ApiClientError && (e.status === 403 || e.status === 404))) setError(message(e)); }), []);
  useEffect(() => { if (on) void load(); }, [on, load]);
  if (!on || (!view && !error)) return null;
  const run = async (call: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    let wrong: string | null = null;
    try { await call(); } catch (e) { wrong = message(e); }
    await load();
    if (wrong) setError(wrong);
    setBusy(false);
  };
  const add = async () => {
    const name = view?.people.find(p => p.subject_id === person)?.name ?? "";
    if (!await confirm({ title: "Phân công người trực?", description: "Trong những ngày này, người trực được gửi ngay thông báo khẩn. Người thứ hai xem lại sau và có thể thu hồi.",
      details: [{ label: "Người trực", value: name }, { label: "Từ ngày", value: fullDate(from) }, { label: "Đến hết ngày", value: fullDate(to) }], confirmLabel: "Phân công" })) return;
    await run(() => announcementsApi.dutyAdd(person, from, to).then(() => setPerson("")));
  };
  const remove = async (turn: DutyTurn) => {
    if (await confirm({ title: "Bỏ lịch trực này?", description: <p><strong>{turn.name}</strong> sẽ không còn gửi được thông báo khẩn khi chưa có người thứ hai duyệt.</p>,
      details: [{ label: "Lịch trực", value: `${fullDate(turn.starts_on)} đến ${fullDate(turn.ends_on)}` }], confirmLabel: "Bỏ lịch trực", destructive: true })) await run(() => announcementsApi.dutyRemove(turn.id));
  };
  const last = addDays(from || vnToday(), (view?.max_days ?? 31) - 1);
  const need = !person ? "Hãy chọn người trực." : !from || !to ? "Hãy chọn đủ hai ngày." : to < from ? "Ngày cuối phải từ ngày đầu trở đi." : to > last ? `Mỗi lần phân công không quá ${view?.max_days ?? 31} ngày.` : "";
  return (
    <section aria-label="Người trực gửi thông báo khẩn" className="campus-panel">
      <h2>Người trực gửi thông báo khẩn</h2>
      <p className="case-none">Người trực gửi ngay được thông báo khẩn, ví dụ khi có bão trong đêm. Người thứ hai xem lại sau và có thể thu hồi.</p>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {view && (view.items.length === 0 ? <p role="status" className="case-none">Chưa có ai trực: mọi thông báo khẩn đều chờ người thứ hai duyệt.</p> : (
        <ul className="campus-entries mt-3">{view.items.map(turn => (
          <li key={turn.id} className="campus-entry">
            <div className="campus-entry-what"><strong>{turn.name || "Tài khoản không còn trong danh bạ"}</strong><small>{fullDate(turn.starts_on)} đến {fullDate(turn.ends_on)}</small></div>
            {view.can_manage && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy} onClick={() => void remove(turn)}>Bỏ lịch trực</button>}
          </li>))}</ul>
      ))}
      {view?.can_manage && (
        <div className="campus-form mt-4" data-one-save>
          <div className="campus-field">
            <label htmlFor="duty-person">Người trực</label>
            <select id="duty-person" value={person} onChange={e => setPerson(e.target.value)}>
              <option value="">Chọn một cán bộ</option>
              {view.people.map(p => <option key={p.subject_id} value={p.subject_id}>{p.name}</option>)}
            </select>
          </div>
          <div className="campus-form-row" data-date>
            <div className="campus-field"><label htmlFor="duty-from">Từ ngày</label><DateInput id="duty-from" value={from} min={vnToday()} onChange={e => setFrom(e.target.value)} /></div>
            <div className="campus-field"><label htmlFor="duty-to">Đến hết ngày</label><DateInput id="duty-to" value={to} min={from || undefined} max={last} onChange={e => setTo(e.target.value)} /></div>
          </div>
          <button type="button" className="fluent-btn-secondary" disabled={busy || !!need} aria-describedby={need ? "duty-need" : undefined} onClick={() => void add()}>Phân công trực</button>
          {need && <small id="duty-need">{need}</small>}
        </div>
      )}
    </section>
  );
}
