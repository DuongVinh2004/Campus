"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { nudgesApi, type NudgeItem } from "../../lib/nudges-api";
import { useFeature } from "../../lib/features";

const URGENCY_WORD: Record<string, string> = { HIGH: "Gấp", MEDIUM: "Sắp đến hạn", LOW: "Nhắc nhẹ" };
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
  return (
    <details className="campus-card" open={defaultOpen || undefined}>
      <summary className="cursor-pointer text-sm font-medium">Tùy chọn nhắc</summary>
      {error && <p role="alert">{error}</p>}
      {!prefs ? (!error && <p role="status">Đang tải tùy chọn…</p>) : (
        <fieldset>
          <legend>Nhận nhắc về</legend>
          {kinds.map(kind => (
            <label key={kind} className="flex min-h-11 items-center gap-2">
              <input type="checkbox" checked={Boolean(prefs[kind])} onChange={e => void change(kind, e.target.checked)} />
              {kind === "DIGEST" ? "Bản tin tổng hợp hằng tuần" : KIND_LABEL[kind]}
            </label>
          ))}
        </fieldset>
      )}
      {saved && <p role="status">{saved}</p>}
    </details>
  );
}

/** "Việc cần làm hôm nay": computed live from the person's own signals; done and snooze act on one item at a time.
 *  `quiet` (the chat welcome screen): nothing at all while loading, on failure or when there is nothing to do. */
export function TodayTasks({ quiet = false }: { quiet?: boolean }) {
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
  if (error) return <section aria-label="Việc cần làm"><p role="alert">{error}</p></section>;
  if (!items) return <section aria-label="Việc cần làm"><p role="status">Đang tải việc cần làm…</p></section>;
  return (
    <section aria-labelledby="today-tasks-title" className="campus-card space-y-2">
      <h2 id="today-tasks-title">Việc cần làm</h2>
      {!quiet && <NudgePreferences />}
      {items.length === 0 ? <p>Hôm nay bạn không có việc nào cần xử lý.</p> : (
        <ul>
          {items.map(item => (
            <li key={item.key}>
              <strong>{URGENCY_WORD[item.urgency] ?? "Nhắc"}</strong> · {KIND_LABEL[item.kind] ?? "Việc cần làm"}: {item.link ? <Link href={item.link}>{item.title}</Link> : item.title}
              <small> — {item.reason}</small>
              <button onClick={() => void act(() => nudgesApi.done(item.key))} aria-label={`Đã xong: ${item.title}`}>Xong</button>
              <button onClick={() => void act(() => nudgesApi.snooze(item.key, 24))} aria-label={`Hoãn 1 ngày: ${item.title}`}>Hoãn 1 ngày</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
