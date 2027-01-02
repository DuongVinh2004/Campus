"use client";
import { PageMark } from "@/components/brand/page-mark";
import { useEffect, useState } from "react";
import Link from "@/components/shared/PageLink";
import { AppShell } from "@/components/AppShell";
import { AsyncState } from "@/components/AsyncState";
import { useLanguage, useT, type MessageKey } from "@/lib/i18n";
import { ApiClient, ApiClientError } from "@/lib/api/client";
import { useShellRole } from "@/lib/shell-actor";
import { DataCopy, MyDataRequests } from "./MyDataRequests";
import { Check, ChevronRight, ShieldAlert, ShieldCheck } from "lucide-react";

type Notice = { version: string; effective_at: string; data_categories: string[]; purposes: string[]; retention_summary: string | Record<string, unknown>; disclaimer?: { statement?: string } };
type Consent = { id: string; purpose: string; decision: string; notice_version: string; recorded_at: string };

const AGREED = new Set(["GRANTED", "ACCEPTED"]);
const LABELS: Record<string, MessageKey> = {
  ACCOUNT_CONTEXT: "privx.l0",
  CONVERSATION_CONTENT: "privx.l1",
  REQUEST_METADATA: "privx.l2",
  AUDIT_METADATA: "privx.l3",
  SERVICE_DELIVERY: "privx.l4",
  SAFETY_HANDOVER: "privx.l5",
  QUALITY_FEEDBACK: "privx.l6",
  SECURITY_AUDIT: "privx.l7",
  GRANTED: "privx.l8",
  ACCEPTED: "privx.l9",
  DENIED: "privx.l10",
  DECLINED: "privx.l11",
  WITHDRAWN: "privx.l12",
};
/** Where a question goes. Each sentence is checked against the code that does it: rag_v2/generation/rewrite.py (four questions),
 *  infrastructure/llm/egress_policy.py (what is refused), application/agents/staff_brief.py, application/input_media. */
const OUTSIDE: MessageKey[] = ["privx.out1", "privx.out2", "privx.out3", "privx.out4", "privx.out5"];
/** The server states the periods in Vietnamese; these are the same words for an English reader. */
const KEPT_EN: Record<string, MessageKey> = { CONVERSATION_CONTENT: "privx.keptChat", ACCOUNT_CONTEXT: "privx.ruleOnly", REQUEST_METADATA: "privx.keptRequest", AUDIT_METADATA: "privx.keptAudit" };
const VIETNAMESE = /[à-ỹđ]/i;
type T = (key: MessageKey, params?: Record<string, string | number>) => string;
const label = (code: string, t: T) => (LABELS[code] ? t(LABELS[code]) : code.toLowerCase().replace(/_/g, " "));

/** Each kind of data with how long it is kept. A rule id ("PRIV-RET-001") tells a student nothing, so it is said in words. */
function dataRows(notice: Notice, t: T, english: boolean): { name: string; kept: string }[] {
  const summary = notice.retention_summary ?? [];
  const kept = new Map<string, string>();
  const loose: string[] = typeof summary === "string" ? [summary] : [];
  if (typeof summary !== "string") {
    for (const item of Array.isArray(summary) ? summary : [summary]) {
      const row = item as { data_class?: string; configured_rule?: string; retention?: string };
      if (row.data_class) kept.set(row.data_class, english && VIETNAMESE.test(row.retention ?? "") && KEPT_EN[row.data_class] ? t(KEPT_EN[row.data_class])
        : row.retention ?? (row.configured_rule ? t("privx.ruleOnly") : ""));
    }
  }
  const kinds = [...new Set([...(notice.data_categories ?? []), ...kept.keys()])];
  return [...kinds.map(code => ({ name: label(code, t), kept: kept.get(code) ?? "" })), ...loose.map(text => ({ name: t("privx.8"), kept: text }))];
}

/** The notice in two columns, with one's own records and requests among it. Those stay in reach even while the notice cannot be read,
 *  and keep their place, so nothing typed is lost when it arrives. */
function PrivacyNotice() {
  const t = useT();
  const { language } = useLanguage();
  const [notice, setNotice] = useState<Notice | null>(null);
  // null: nobody is signed in. What the notice says is for everyone; the choices one made belong to an account.
  const [consents, setConsents] = useState<Consent[] | null>([]);
  const [error, setError] = useState<{ text: string; signIn: boolean } | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let active = true;
    setError(null);
    void Promise.all([new ApiClient().get<Notice>("/v1/privacy/notice"), new ApiClient().get<{ items: Consent[] }>("/v1/privacy/consents")
      .catch(e => { if (e instanceof ApiClientError && e.problem.status === 401) return null; throw e; })]).then(([value, records]) => {
      if (active) { setNotice(value); setConsents(records && records.items); }
    }).catch(e => { if (active) setError({ text: e instanceof Error ? e.message : t("privx.loadError"), signIn: e instanceof ApiClientError && e.problem.status === 401 }); });
    return () => { active = false; };
  }, [tick]);
  const day = (iso: string, time = false) => new Date(iso).toLocaleString(language === "vi" ? "vi-VN" : "en-GB", {
    timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric", ...(time ? { hour: "2-digit", minute: "2-digit" } : {}) });

  const role = useShellRole();
  const own = role !== "guest";

  return (
    <div className="privacy">
      {notice?.disclaimer?.statement && <div className="campus-alert" data-tone="info"><ShieldCheck size={18} aria-hidden="true" /><p>{notice.disclaimer.statement}</p></div>}
      {!notice && !error && <i className="campus-skeleton privacy-say" aria-hidden="true" />}
      <div className="privacy-columns">
        <div>
          {error ? (
            <div role="alert" className="campus-empty-state" data-tone="danger">
              <ShieldAlert aria-hidden="true" />
              <p>{error.text}</p>
              {error.signIn ? <Link href="/login" className="fluent-btn-primary">{t("privx.3")}</Link>
                : <button type="button" className="fluent-btn-secondary" onClick={() => setTick(n => n + 1)}>{t("privx.retry")}</button>}
            </div>
          // About as tall as the notice will be, so what stands below it does not jump when it arrives.
          ) : !notice ? <div className="privacy-wait"><AsyncState status="loading" loadingMessage={t("privx.4")} /></div> : (
            <section className="campus-panel">
              <h2>{t("privx.6")}</h2>
              <p>{t("privx.keptLead")}</p>
              <dl className="privacy-data">
                {dataRows(notice, t, language === "en").map(row => <div key={row.name + row.kept}><dt>{row.name}</dt><dd>{row.kept || t("privx.notStated")}</dd></div>)}
              </dl>
            </section>
          )}
          {notice && <section className="campus-panel">
            <h2>{t("privx.7")}</h2>
            <ul className="privacy-uses">{(notice.purposes ?? []).map(item => <li key={item}><Check size={18} aria-hidden="true" />{label(item, t)}</li>)}</ul>
          </section>}
          {role && own && <MyDataRequests />}
        </div>
        <div>
          {notice && <>
            <section className="campus-panel">
              <h2>{t("privx.outTitle")}</h2>
              <ul className="privacy-out">{OUTSIDE.map(key => <li key={key}>{t(key)}</li>)}</ul>
            </section>
            {/* The notice speaks of asking for a deletion "on this page": a visitor is told how. */}
            {role && !own && <section className="campus-panel">
              <h2>{t("privx.own")}</h2>
              <p>{t("privx.guest")}</p>
              <p><Link href="/login" className="fluent-btn-secondary">{t("privx.3")}</Link></p>
            </section>}
            {consents && <section className="campus-panel">
              <h2>{t("privx.9")}</h2>
              {consents.length === 0 ? <p>{t("privx.10")}</p> : (
                <ul className="campus-entries">
                  {consents.map(record => (
                    <li key={record.id} className="campus-entry">
                      <div className="campus-entry-what"><strong>{label(record.purpose, t)}</strong><small>{day(record.recorded_at, true)}</small></div>
                      <span className="campus-pill" data-tone={AGREED.has(record.decision) ? "success" : "neutral"}>{label(record.decision, t)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>}
          </>}
          {/* What one may do here stands under what the notice says: it waits for the notice, or it would be pushed down. */}
          {own && (notice || error) && <section className="campus-panel">
            <h2>{t("privx.own")}</h2>
            <p>{t("privx.11")}</p>
            <ul className="campus-choices">
              {(!role || role === "student") && <li><Link href="/tickets"><span><strong>{t("privx.12")}</strong><small>{t("privx.12s")}</small></span><ChevronRight size={20} aria-hidden="true" /></Link></li>}
              <li><Link href="/chat"><span><strong>{t("privx.13")}</strong><small>{t("privx.13s")}</small></span><ChevronRight size={20} aria-hidden="true" /></Link></li>
            </ul>
          </section>}
          {role && own && (notice || error) && <DataCopy />}
        </div>
      </div>
      {notice && <p className="campus-data-note">{t("privx.version", { v: notice.version, d: day(notice.effective_at) })}</p>}
    </div>
  );
}

export function OperationalPrivacy() {
  const t = useT();
  return (
    <AppShell activeNav="privacy">
      <div className="campus-page campus-narrow">
        <header className="campus-page-heading"><div><h1><PageMark />{t("privx.1")}</h1><p>{t("privx.2")}</p></div></header>
        <PrivacyNotice />
      </div>
    </AppShell>
  );
}
