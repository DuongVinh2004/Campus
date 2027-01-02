"use client";

import React, { useEffect, useState } from "react";
import { LoadProblem } from "@/features/home/loaded";
import Link from "@/components/shared/PageLink";
import { ArrowRight, MailOpen } from "lucide-react";
import { useT, type MessageKey } from "../../lib/i18n";
import { announcementsApi, type AnnouncementSummary } from "../../lib/announcements-api";

const PRIORITY_KEY: Record<string, MessageKey> = { URGENT: "newsCard.URGENT", IMPORTANT: "newsCard.IMPORTANT", NORMAL: "newsCard.NORMAL" };
const SHOWN = 3;

/** Home page card (F1.7): the newest unread official announcements of the signed-in person, at most three. */
export function AnnouncementsHomeCard({ quiet = false }: { quiet?: boolean }) {
  const t = useT();
  const [items, setItems] = useState<AnnouncementSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let alive = true;
    setError(null);
    announcementsApi.mine("unread")
      .then(r => { if (alive) setItems(r.items); })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : "Không tải được thông báo."); });
    return () => { alive = false; };
  }, [turn]);
  if (quiet && (error || !items || items.length === 0)) return null;
  return (
    <section aria-labelledby="home-announcements-title" className="campus-panel today-panel">
      <header>
        <h2 id="home-announcements-title">{t("newsCard.title")}</h2>
        <Link href="/announcements" className="today-link" aria-label={t("newsCard.all")}>{t("today.all")}<ArrowRight size={16} aria-hidden="true" /></Link>
      </header>
      {error ? <LoadProblem text={error} onRetry={() => setTurn(value => value + 1)} /> : !items ? <p role="status" className="today-empty">{t("newsCard.loading")}</p> : items.length === 0 ? (
        <p className="today-empty" data-quiet><MailOpen size={20} aria-hidden="true" />{t("newsCard.empty")}</p>
      ) : (
        <ul className="today-news">
          {items.slice(0, SHOWN).map(item => (
            <li key={item.id}>
              <Link href={`/announcements?id=${encodeURIComponent(item.id)}`}>{item.title}</Link>
              <p>
                {item.priority !== "NORMAL" && <span className="campus-pill" data-tone={item.priority === "URGENT" ? "danger" : "warning"}>{t(PRIORITY_KEY[item.priority])}</span>}
                {item.requires_ack && <span className="campus-pill" data-tone="info">{t("newsCard.ack")}</span>}
                {item.issuer_unit && <span>{item.issuer_unit}</span>}
              </p>
            </li>
          ))}
        </ul>
      )}
      {items && items.length > SHOWN && <footer><small>{t("newsCard.more", { n: items.length - SHOWN })}</small></footer>}
    </section>
  );
}
