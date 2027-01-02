"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Download, Lock, X } from "lucide-react";
import { Code } from "@/components/shared/Code";
import { DateInput } from "@/components/shared/DateInput";
import { DetailList } from "@/components/shared/DetailList";
import { adminApi, auditActionLabel, problemMessage, type AuditEntry, type AuditFilters } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { addDays, clock, dayName, vnDate, vnToday } from "@/lib/vn-date";
import { UUID } from "./AdminOverviewPanel";
import { auditDetail } from "./audit-details";

// The date fields are local days; the API takes instants. Midnight in Vietnam is 17:00 UTC of the day before.
const dayStart = (day: string) => (day ? `${day}T00:00:00+07:00` : "");
const dayAfter = (day: string) => (day ? new Date(`${addDays(day, 1)}T00:00:00+07:00`).toISOString() : "");

/** Everything written on cases, rooms, schedules, templates and accounts, newest first, one heading a day. */
export function AuditLogPanel({ person: startWith = null }: { person?: { id: string; name: string } | null }) {
  const t = useT();
  const [action, setAction] = useState("");
  const [person, setPerson] = useState(startWith);
  const [fromDay, setFromDay] = useState("");
  const [toDay, setToDay] = useState("");
  const [items, setItems] = useState<AuditEntry[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [state, setState] = useState<"loading" | "more" | "ready" | "error" | "forbidden">("loading");
  const [message, setMessage] = useState("");
  const latest = useRef(0);

  const load = useCallback(async (active: AuditFilters, before?: number) => {
    const request = ++latest.current;
    setState(before ? "more" : "loading");
    try {
      const page = await adminApi.audit(active, before);
      if (request !== latest.current) return;
      setItems((all) => (before ? [...all, ...page.items] : page.items));
      setActions(page.actions);
      setNext(page.next_before_id);
      setState("ready");
    } catch (error) {
      if (request !== latest.current) return;
      setState((error as { status?: number })?.status === 403 ? "forbidden" : "error");
      setMessage(problemMessage(error, "Không tải được nhật ký."));
    }
  }, []);

  const filters: AuditFilters = {
    ...(action && { action }), ...(person && { actor: person.id }), ...(fromDay && { from: dayStart(fromDay) }), ...(toDay && { to: dayAfter(toDay) }),
  };
  const asked = JSON.stringify(filters);
  useEffect(() => { void load(JSON.parse(asked)); }, [asked, load]);

  if (state === "forbidden") {
    return <div role="alert" className="campus-panel campus-empty-state" data-tone="warning"><Lock aria-hidden="true" /><h2>Bạn chưa có quyền xem</h2><p>Chỉ quản trị viên mới xem được nhật ký.</p></div>;
  }

  const narrowed = asked !== "{}";
  const clear = () => { setAction(""); setPerson(null); setFromDay(""); setToDay(""); };
  const days: { day: string; items: AuditEntry[] }[] = [];
  for (const item of items) {
    const day = vnDate(item.at);
    if (days.at(-1)?.day === day) days.at(-1)!.items.push(item); else days.push({ day, items: [item] });
  }
  const dayTitle = (day: string) => day === vnToday() ? "Hôm nay" : day === addDays(vnToday(), -1) ? "Hôm qua" : `${dayName(day, t)}${day.slice(0, 4) === vnToday().slice(0, 4) ? "" : `/${day.slice(0, 4)}`}`;

  return (
    <section aria-label="Nhật ký" className="adm" data-testid="audit-log-panel">
      <div className="adm-filters">
        <div className="campus-field">
          <label htmlFor="audit-action">Hành động</label>
          <select id="audit-action" value={action} onChange={(event) => setAction(event.target.value)}>
            <option value="">Tất cả</option>
            {actions.map((key) => ({ key, label: auditActionLabel(key) })).sort((a, b) => a.label.localeCompare(b.label, "vi")).map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <div className="campus-field"><label htmlFor="audit-from">Từ ngày</label><DateInput id="audit-from" value={fromDay} max={toDay || undefined} onChange={(event) => setFromDay(event.target.value)} /></div>
        <div className="campus-field"><label htmlFor="audit-to">Đến ngày</label><DateInput id="audit-to" value={toDay} min={fromDay || undefined} onChange={(event) => setToDay(event.target.value)} /></div>
        <a href={adminApi.auditCsvHref(filters)} download className="fluent-btn-secondary" title="Tối đa 5.000 dòng mới nhất theo bộ lọc"><Download size={18} aria-hidden="true" />Xuất CSV</a>
      </div>
      {narrowed && (
        <p className="adm-chosen">
          {person && <button type="button" onClick={() => setPerson(null)}>Người thực hiện: {person.name}<X size={16} aria-hidden="true" /><span className="sr-only">, bỏ lọc</span></button>}
          <button type="button" className="campus-text-button" onClick={clear}>Bỏ hết bộ lọc</button>
        </p>
      )}

      <div className="campus-panel adm-log">
        {state === "loading" ? (
          <div role="status"><span className="sr-only">Đang tải nhật ký…</span>{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</div>
        ) : state === "error" && items.length === 0 ? (
          <div role="alert" className="campus-empty-state" data-tone="danger"><AlertTriangle aria-hidden="true" /><h2>Chưa tải được nhật ký</h2><p>{message}</p><button type="button" className="fluent-btn-secondary" onClick={() => void load(filters)}>Thử lại</button></div>
        ) : items.length === 0 ? (
          <p className="case-none">{narrowed ? "Không có thao tác nào khớp bộ lọc." : "Chưa có thao tác nào."}</p>
        ) : days.map(({ day, items: ofDay }) => (
          <section key={day}>
            <h2>{dayTitle(day)}</h2>
            <ul>
              {ofDay.map((item) => (
                <li key={item.id}>
                  <details>
                    <summary>
                      <time dateTime={item.at}>{clock(item.at)}</time>
                      <strong>{auditActionLabel(item.action)}{" "}{item.resource && item.resource !== "—" && !UUID.test(item.resource) && <span>{item.resource}</span>}</strong>
                      <span>{item.actor}</span>
                    </summary>
                    <div>
                      <DetailList data={auditDetail(item.detail)} />
                      <p className="campus-note">Mã để đối chiếu: đối tượng <Code>{item.resource_id || "không có"}</Code>, người thực hiện <Code>{item.actor_id}</Code></p>
                      {person?.id !== item.actor_id && <button type="button" className="campus-text-button" onClick={() => setPerson({ id: item.actor_id, name: item.actor })}>Chỉ xem thao tác của {item.actor}</button>}
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {state === "error" && items.length > 0 && <p role="alert" className="campus-field-error">{message}</p>}
        {next && state !== "loading" && <button type="button" className="fluent-btn-secondary adm-more" disabled={state === "more"} onClick={() => void load(filters, next)}>{state === "more" ? "Đang tải…" : "Xem thao tác cũ hơn"}</button>}
      </div>
      <p className="adm-foot">Nhật ký ghi mọi thao tác trên hồ sơ, phòng, lịch, mẫu trả lời và tài khoản. Không ai sửa hay xóa được.</p>
    </section>
  );
}
