"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, CircleCheck, Clock3 } from "lucide-react";
import { useT, type MessageKey } from "../../lib/i18n";
import { nudgesApi, type NudgeItem } from "../../lib/nudges-api";
import { useFeature } from "../../lib/features";

const URGENCY_KEY: Record<string, MessageKey> = { HIGH: "tasks.HIGH", MEDIUM: "tasks.MEDIUM", LOW: "tasks.LOW" };
const KIND_LABEL: Record<string, string> = {
  EXAM: "Lịch thi", TICKET_NEED_INFO: "Hồ sơ cần bổ sung", ANNOUNCEMENT_ACK: "Thông báo cần xác nhận", ANNOUNCEMENT_URGENT_UNREAD: "Thông báo khẩn chưa đọc",
  EXIT_TICKET_CLOSING: "Phiếu cuối giờ sắp đóng", PRACTICE_DUE: "Câu ôn tập đến hạn", PROCEDURE_DRAFT: "Thủ tục đang làm dở",
};
// The kinds a person can switch, in this order; kinds without a signal source yet (POLICY_CHANGE, TRACKED_ITEM) are not offered.
const PREFERENCE_KINDS = ["EXAM", "TICKET_NEED_INFO", "ANNOUNCEMENT_ACK", "ANNOUNCEMENT_URGENT_UNREAD", "EXIT_TICKET_CLOSING", "PRACTICE_DUE", "PROCEDURE_DRAFT"];

/** "Tùy chọn nhắc": which kinds of reminders reach this person, and the weekly digest when that feature is on. Saved per switch. */
export function NudgePreferences({ defaultOpen = false }: { defaultOpen?: boolean }) {
  const digestOn = useFeature("proactive.digest");
  const [prefs, setPrefs] = useState<Record<string, boolean> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  useEffect(() => {
    nudgesApi.preferences().then(r => setPrefs(r.preferences)).catch(e => setError(e instanceof Error ? e.message : "Không tải được tùy chọn nhắc."));
  }, []);
  const change = async (kind: string, enabled: boolean) => {
    if (!prefs) return;
    const before = prefs;
    setPrefs({ ...prefs, [kind]: enabled }); setSaved(null);
    try {
      const r = await nudgesApi.setPreferences({ [kind]: enabled });
      setPrefs(r.preferences); setError(null); setSaved("Đã lưu tùy chọn nhắc.");
    } catch (e) {
      setPrefs(before);  // keep what the server has
      setError(e instanceof Error ? e.message : "Không lưu được tùy chọn.");
    }
  };
  const kinds = [...PREFERENCE_KINDS, ...(digestOn ? ["DIGEST"] : [])];
  const body = <>
    {error && <p role="alert" className="campus-field-error">{error}</p>}
    {!prefs ? (!error && <p role="status">Đang tải tùy chọn…</p>) : (
      <ul>
        {kinds.map(kind => (
          <li key={kind}>
            <label htmlFor={`nudge-${kind}`}><strong>{kind === "DIGEST" ? "Bản tin tổng hợp hằng tuần" : KIND_LABEL[kind]}</strong></label>
            <input id={`nudge-${kind}`} type="checkbox" className="campus-switch" checked={Boolean(prefs[kind])} onChange={e => void change(kind, e.target.checked)} />
          </li>
        ))}
      </ul>
    )}
    {saved && <p role="status" className="case-ok">{saved}</p>}
  </>;
  // In the settings sheet the switches stand open under their own heading; on the home page they stay folded.
  if (defaultOpen) return <section className="switches" aria-labelledby="nudge-heading"><h3 id="nudge-heading">Gợi ý ở trang Hôm nay</h3>{body}</section>;
  return <details className="today-preferences switches"><summary>Tùy chọn nhắc</summary>{body}</details>;
}

/** "Việc cần làm hôm nay": computed live from the person's own signals; done and snooze act on one item at a time.
 *  `quiet` (roles with few signals): nothing at all while loading, on failure or when there is nothing to do. */
export function TodayTasks({ quiet = false }: { quiet?: boolean }) {
  const t = useT();
  const [items, setItems] = useState<NudgeItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    nudgesApi.today().then(r => { setItems(r.items); setError(null); }).catch(e => setError(e instanceof Error ? e.message : "Không tải được việc cần làm."));
  }, []);
  useEffect(load, [load]);

  const act = async (action: () => Promise<unknown>) => {
    try { await action(); load(); } catch (e) { setError(e instanceof Error ? e.message : "Không thực hiện được."); }
  };

  if (quiet && (error || !items || items.length === 0)) return null;
  return (
    <section aria-labelledby="today-tasks-title" className="campus-panel today-panel">
      <header><h2 id="today-tasks-title">{t("tasks.title")}</h2></header>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
      {!items && !error && <p role="status" className="today-empty">{t("tasks.loading")}</p>}
      {items && items.length === 0 && !error && <p className="today-empty"><CircleCheck size={19} aria-hidden="true" />{t("tasks.empty")}</p>}
      {items && items.length > 0 && !error && (
        <ul className="today-tasks">
          {items.map(item => (
            <li key={item.key} data-urgency={item.urgency}>
              <div className="today-task-text">
                <p className="today-task-kind"><strong>{URGENCY_KEY[item.urgency] ? t(URGENCY_KEY[item.urgency]) : t("tasks.LOW")}</strong><span>{KIND_LABEL[item.kind] ?? "Việc cần làm"}</span></p>
                {item.link ? <Link href={item.link} className="today-task-title">{item.title}</Link> : <span className="today-task-title">{item.title}</span>}
                <small>{item.reason}</small>
                <div className="today-task-actions">
                  <button type="button" onClick={() => void act(() => nudgesApi.done(item.key))}><Check size={17} aria-hidden="true" />{t("tasks.done")}<span className="sr-only">: {item.title}</span></button>
                  <button type="button" onClick={() => void act(() => nudgesApi.snooze(item.key, 24))}><Clock3 size={16} aria-hidden="true" />{t("tasks.snooze")}<span className="sr-only">: {item.title}</span></button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!quiet && <NudgePreferences />}
    </section>
  );
}
