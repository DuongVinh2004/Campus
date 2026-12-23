"use client";

import React, { type ReactNode } from "react";
import { LockKeyhole } from "lucide-react";
import { shellAllows, useShellActor } from "@/lib/shell-actor";

/** What a signed-in person sees on a page made for another role. No "try again": the answer would be the same. */
export function Forbidden({ who }: { who: string }) {
  return (
    <div role="alert" className="campus-empty-state" data-tone="warning">
      <LockKeyhole aria-hidden="true" />
      <h2>Trang này dành cho {who}</h2>
      <p>Tài khoản của bạn không có quyền xem. Nếu cần dùng, hãy nhờ quản trị hệ thống cấp quyền.</p>
    </div>
  );
}

/** Shows the page only to the roles the API answers. It decides nothing: while the role is not known the API still does. */
export function RoleGate({ roles, who, children }: { roles: string[]; who: string; children: ReactNode }) {
  return shellAllows(useShellActor(), roles) === false ? <Forbidden who={who} /> : <>{children}</>;
}
