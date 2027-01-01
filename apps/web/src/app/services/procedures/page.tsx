"use client";

import { PageMark } from "@/components/brand/page-mark";
import React, { Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { useT } from "@/lib/i18n";
import { AppShell } from "../../../components/AppShell";
import { RoleGate } from "../../../components/Forbidden";
import { ProcedureRunner } from "../../../features/procedures/ProcedureRunner";
import { MyProcedures } from "../../../features/procedures/MyProcedures";

function Content() {
  const params = useSearchParams();
  const router = useRouter();
  const runId = params.get("run") ?? undefined;
  return (
    <>
      <ProcedureRunner runId={runId} procedureId={params.get("procedure") ?? undefined}
        onRun={id => router.replace(`/services/procedures?run=${encodeURIComponent(id)}`)} />
      <MyProcedures currentRunId={runId} />
    </>
  );
}

function ProcedureContent() {
  const t = useT();
  return (
    <div className="campus-page services-page">
      <div>
        <Link href="/services" className="case-back" data-always><ArrowLeft size={18} aria-hidden="true" />{t("osw.27")}</Link>
        <header className="campus-page-heading">
          <div>
            <h1><PageMark />{t("proc.title")}</h1>
            <p>{t("proc.lead")}</p>
          </div>
        </header>
      </div>
      <RoleGate roles={["STUDENT"]} who={t("proc.who")}>
        <Suspense fallback={<p role="status" className="sr-only">{t("stx.5")}</p>}><Content /></Suspense>
      </RoleGate>
    </div>
  );
}

export default function ProcedurePage() {
  const t = useT();
  return <AppShell activeNav="services" needsAccount title={t("proc.title")}><ProcedureContent /></AppShell>;
}
