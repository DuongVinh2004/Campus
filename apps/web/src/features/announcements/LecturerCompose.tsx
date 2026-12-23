"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Megaphone } from "lucide-react";
import { useT } from "@/lib/i18n";
import { announcementsApi, type AuthoredItem, type TaughtSection } from "../../lib/announcements-api";
import { AnnouncementCompose } from "./AnnouncementCompose";

/** A lecturer writes only to the class sections they teach, so those are read first; without any there is nobody to write to. */
export function LecturerCompose({ draft, onNew }: { draft?: AuthoredItem; onNew?: () => void }) {
  const t = useT();
  const [sections, setSections] = useState<TaughtSection[] | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    setFailed(false);
    announcementsApi.sections().then(r => setSections(r.items)).catch(() => setFailed(true));
  }, []);
  useEffect(() => { load(); }, [load]);
  if (failed) return <div role="alert" className="campus-empty-state"><Megaphone aria-hidden="true" /><p>{t("annw.sectionsError")}</p><button type="button" className="fluent-btn-secondary" onClick={load}>{t("inbox.retry")}</button></div>;
  if (!sections) return <div role="status"><span className="sr-only">{t("annw.sectionsLoading")}</span><span className="campus-skeleton case-skeleton" aria-hidden="true" /></div>;
  if (sections.length === 0) return <div role="status" className="campus-empty-state"><Megaphone aria-hidden="true" /><h2>{t("annw.noSections")}</h2><p>{t("annw.noSectionsText")}</p></div>;
  return <AnnouncementCompose draft={draft} onNew={onNew} sections={sections} />;
}
