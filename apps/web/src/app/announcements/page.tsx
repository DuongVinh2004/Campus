"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { useEffect, useState } from "react";
import { useT } from "@/lib/i18n";
import { AppShell } from "../../components/AppShell";
import { useShellActor } from "../../lib/shell-actor";
import { AnnouncementInbox } from "../../features/announcements/AnnouncementInbox";

function Content() {
  const t = useT();
  const [id, setId] = useState<string | null | undefined>(undefined);
  const actor = useShellActor();
  const visitor = !!actor?.loaded && actor.roles.length === 0;
  useEffect(() => { setId(new URLSearchParams(window.location.search).get("id")); }, []);
  return (
    <div className="campus-page inbox">
      {/* A visitor reads what the school publishes for everyone; the rest is asked for once the account is known. */}
      {id !== undefined && actor?.loaded !== false && <AnnouncementInbox initialId={id} publicOnly={visitor} heading={(
        <header className="campus-page-heading">
          <div>
            <h1><PageMark />{t("annc.title")}</h1>
            <p>{t(visitor ? "annc.leadPublic" : "annc.lead")}</p>
          </div>
        </header>
      )} />}
    </div>
  );
}

export default function AnnouncementsPage() {
  return <AppShell activeNav="announcements"><Content /></AppShell>;
}
