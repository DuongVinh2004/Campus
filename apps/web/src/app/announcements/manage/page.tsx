"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { useRef, useState } from "react";
import { tabKeys } from "@/components/shared/tab-keys";
import { leaveBy } from "@/components/shared/unsaved";
import { useT } from "@/lib/i18n";
import { usePageHash } from "@/lib/use-page-hash";
import { AppShell } from "../../../components/AppShell";
import { shellAllows, useShellActor } from "../../../lib/shell-actor";
import { Forbidden } from "../../../components/Forbidden";
import { AnnouncementCompose } from "../../../features/announcements/AnnouncementCompose";
import { LecturerCompose } from "../../../features/announcements/LecturerCompose";
import { AnnouncementManager } from "../../../features/announcements/AnnouncementManager";
import { DutyRoster } from "../../../features/announcements/DutyRoster";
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
  const written = useRef<HTMLDivElement>(null);
  const edit = (draft?: AuthoredItem) => leaveBy(() => { setForm(old => ({ draft, count: old.count + 1 })); setTab("write"); window.scrollTo({ top: 0 }); }, "switch", written.current);
  const tabs: [Tab, string][] = [["write", t("annw.heading")], ["sent", t("annw.tabSent")], ...(waiting > 0 ? [["approvals", t("annw.tabApprovals")] as [Tab, string]] : [])];
  // A notice about the queue or about one's own text opens on that tab (application/announcements/service.py).
  usePageHash((hash) => { const at = hash.slice(1); if (at === "approvals" || at === "sent") setTab(at); });
  const actor = useShellActor();
  const allowed = shellAllows(actor, AUTHOR_ROLES);
  // A lecturer may write only to the class sections they teach: their form lists those instead of roles and faculties.
  const lecturer = shellAllows(actor, STAFF_ROLES) === false;
  const shown = tab === "approvals" && waiting === 0 ? "sent" : tab;
  if (allowed === false) return <div className="campus-page"><header className="campus-page-heading"><div><h1><PageMark />{t("annw.heading")}</h1></div></header><Forbidden who="cán bộ và giảng viên" /></div>;
  return (
    <div className="campus-page">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />{t("annw.heading")}</h1>
          <p>{t("annw.lead")}</p>
        </div>
      </header>
      <div role="tablist" aria-label={t("annw.heading")} className="campus-segments tr-tabs mb-[18px]" onKeyDown={tabKeys(tabs.map(([value]) => value), shown, setTab)}>
        {tabs.map(([value, label]) => <button key={value} type="button" role="tab" id={`annw-tab-${value}`} aria-controls={value === "write" ? "annw-write" : "annw-list"}
          aria-selected={shown === value} tabIndex={shown === value ? 0 : -1} onClick={() => setTab(value)}>{label}{value === "approvals" && <small>{waiting}</small>}</button>)}
      </div>
      {/* Kept while the other tabs are open, so a half-written announcement is not lost. */}
      <div ref={written} id="annw-write" role="tabpanel" aria-labelledby="annw-tab-write" hidden={shown !== "write"}>{lecturer
        ? <LecturerCompose key={form.count} draft={form.draft} onNew={() => void edit()} />
        : <AnnouncementCompose key={form.count} draft={form.draft} onNew={() => void edit()} />}</div>
      <div id="annw-list" role="tabpanel" aria-labelledby={`annw-tab-${shown === "approvals" ? "approvals" : "sent"}`} hidden={shown === "write"}><AnnouncementManager show={shown === "approvals" ? "approvals" : "sent"} approver={shellAllows(actor, STAFF_ROLES) === true} onApprovals={setWaiting} onEdit={draft => void edit(draft)} /></div>
      {shellAllows(actor, STAFF_ROLES) === true && <div className="mt-[18px]" hidden={shown !== "sent"}><DutyRoster /></div>}
    </div>
  );
}

export default function ManageAnnouncementsPage() {
  return <AppShell activeNav="announcementsManage"><Content /></AppShell>;
}
