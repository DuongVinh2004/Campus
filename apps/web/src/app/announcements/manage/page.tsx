"use client";

import React, { useState } from "react";
import { Megaphone } from "lucide-react";
import { useT } from "@/lib/i18n";
import { AppShell } from "../../../components/AppShell";
import { shellAllows, useShellActor } from "../../../lib/shell-actor";
import { Forbidden } from "../../../components/Forbidden";
import { AnnouncementCompose } from "../../../features/announcements/AnnouncementCompose";
import { AnnouncementManager } from "../../../features/announcements/AnnouncementManager";
import type { AuthoredItem } from "../../../lib/announcements-api";

// UAM announcements.author: the API refuses everyone else, so the form is not offered to them.
const STAFF_ROLES = ["SUPPORT_OFFICER", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"];
const AUTHOR_ROLES = ["LECTURER", ...STAFF_ROLES];

type Tab = "write" | "sent" | "approvals";

function Content() {
  const t = useT();
  const [tab, setTab] = useState<Tab>("write");
  const [waiting, setWaiting] = useState(0);
  // The draft taken up from the list; the count makes a new form each time, so the same draft can be opened twice.
  const [form, setForm] = useState<{ draft?: AuthoredItem; count: number }>({ count: 0 });
  const edit = (draft?: AuthoredItem) => { setForm(old => ({ draft, count: old.count + 1 })); setTab("write"); window.scrollTo({ top: 0 }); };
  const tabs: [Tab, string][] = [["write", t("annw.heading")], ["sent", t("annw.tabSent")], ...(waiting > 0 ? [["approvals", t("annw.tabApprovals")] as [Tab, string]] : [])];
  const actor = useShellActor();
  const allowed = shellAllows(actor, AUTHOR_ROLES);
  // A lecturer may write only to the class sections they teach, and the runtime has no list of those yet: every
  // announcement of theirs would be refused at the last step, so the page says it before anything is written.
  const lecturer = shellAllows(actor, STAFF_ROLES) === false;
  const shown = tab === "approvals" && waiting === 0 ? "sent" : tab;
  if (allowed === false) return <div className="campus-page"><header className="campus-page-heading"><div><h1>{t("annw.heading")}</h1></div></header><Forbidden who="cán bộ và giảng viên" /></div>;
  return (
    <div className="campus-page">
      <header className="campus-page-heading">
        <div>
          <h1>{t("annw.heading")}</h1>
          <p>{t("annw.lead")}</p>
        </div>
      </header>
      <div role="tablist" aria-label={t("annw.heading")} className="campus-segments mb-[18px]">
        {tabs.map(([value, label]) => <button key={value} type="button" role="tab" aria-selected={shown === value} onClick={() => setTab(value)}>{label}{value === "approvals" && <small>{waiting}</small>}</button>)}
      </div>
      {/* Kept while the other tabs are open, so a half-written announcement is not lost. */}
      <div hidden={shown !== "write"}>{!lecturer ? <AnnouncementCompose key={form.count} draft={form.draft} onNew={() => edit()} /> : (
        <div role="status" className="campus-empty-state"><Megaphone aria-hidden="true" /><h2>{t("annw.lecturerTitle")}</h2><p>{t("annw.lecturerText")}</p></div>
      )}</div>
      <div hidden={shown === "write"}><AnnouncementManager show={shown === "approvals" ? "approvals" : "sent"} onApprovals={setWaiting} onEdit={edit} /></div>
    </div>
  );
}

export default function ManageAnnouncementsPage() {
  return <AppShell activeNav="announcementsManage"><Content /></AppShell>;
}
