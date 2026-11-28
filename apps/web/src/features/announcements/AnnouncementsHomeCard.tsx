"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { announcementsApi, type AnnouncementSummary } from "../../lib/announcements-api";

const PRIORITY_WORD: Record<string, string> = { URGENT: "Khẩn", IMPORTANT: "Quan trọng", NORMAL: "Thông báo" };
const SHOWN = 3;

/** Home page card (F1.7): the newest unread official announcements of the signed-in person, at most three. */
export function AnnouncementsHomeCard({ quiet = false }: { quiet?: boolean }) {
  const [items, setItems] = useState<AnnouncementSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    announcementsApi.mine("unread")
      .then(r => { if (alive) setItems(r.items); })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : "Không tải được thông báo."); });
    return () => { alive = false; };
  }, []);
  if (quiet && (error || !items || items.length === 0)) return null;  // the chat welcome shows it only when there is news
  return (
    <section aria-labelledby="home-announcements-title" className="campus-card space-y-2">
      <h2 id="home-announcements-title">Thông báo mới</h2>
      {error ? <p role="alert">{error}</p> : !items ? <p role="status">Đang tải thông báo…</p> : items.length === 0 ? (
        <p>Bạn đã đọc hết thông báo.</p>
      ) : (
        <ul>
          {items.slice(0, SHOWN).map(item => (
            <li key={item.id}>
              <strong>{PRIORITY_WORD[item.priority] ?? "Thông báo"}</strong>
              {item.requires_ack && " · cần xác nhận"}: <Link href={`/announcements?id=${encodeURIComponent(item.id)}`}>{item.title}</Link>
              {item.issuer_unit && <small> — {item.issuer_unit}</small>}
            </li>
          ))}
        </ul>
      )}
      {items && items.length > SHOWN && <p><small>Còn {items.length - SHOWN} thông báo chưa đọc.</small></p>}
      <Link href="/announcements" className="inline-flex min-h-11 items-center">Xem tất cả thông báo</Link>
    </section>
  );
}
