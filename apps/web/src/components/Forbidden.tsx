"use client";

import React, { type ReactNode } from "react";
import { LockKeyhole } from "lucide-react";
import { useT } from "@/lib/i18n";
import { roleGate, useShellActor } from "@/lib/shell-actor";

/** What a signed-in person sees on a page made for another role. No "try again": the answer would be the same.
 *  `title` is for the page that has its own sentence about who it is for. */
export function Forbidden({ who, title }: { who: string; title?: undefined } | { who?: undefined; title: string }) {
  const t = useT();
  return (
    <div role="alert" className="campus-empty-state" data-tone="warning">
      <LockKeyhole aria-hidden="true" />
      <h2>{title ?? t("asx.forWho", { who: who! })}</h2>
      <p>{t("asx.noRight")}</p>
    </div>
  );
}

/** Shows the page only to the roles the API answers. It decides nothing: while the role is not known, or could not be read, the API still does. */
export function RoleGate({ roles, who, children }: { roles: string[]; who: string; children: ReactNode }) {
  return roleGate(useShellActor(), roles) === "deny" ? <Forbidden who={who} /> : <>{children}</>;
}
