"use client";
// The lecturer's side of the lecture assistant: switch it on or off for one material and choose the modes (saved only
// after the confirmation dialog, which states what is sent to the model provider), and see which pages students ask
// about (a page is shown only when enough different students asked; who asked what is never shown).
import { useEffect, useMemo, useState } from "react";
import { LearningGateway, type StudyCapability, type StudyInsights, type StudyMode } from "../../lib/data/api/learning-gateway";
import { useT, type MessageKey } from "../../lib/i18n";
import "@/lib/i18n/learning";
import styles from "./learning.module.css";

const LECTURER_MODES: StudyMode[] = ["ask", "explain", "example", "summary", "quiz", "hint"];

export function LectureTutorSettings({ actorId, materialId, versionId, capability, confirmWrite, onSaved, onOpenPage }: {
  actorId?: string; materialId: string; versionId: string; capability: StudyCapability;
  confirmWrite: <T>(path: string, payload: Record<string, unknown>, action: string, title: string, method?: string) => Promise<T>;
  onSaved: () => void | Promise<void>; onOpenPage: (page: number) => void;
}) {
  const t = useT();
  const api = useMemo(() => new LearningGateway(undefined, actorId), [actorId]);
  const settings = capability.settings!;
  const [enabled, setEnabled] = useState(settings.enabled);
  const [modes, setModes] = useState<StudyMode[]>(settings.modes.filter(m => LECTURER_MODES.includes(m)));
  const [busy, setBusy] = useState(false), [message, setMessage] = useState(""), [error, setError] = useState("");
  const [insights, setInsights] = useState<StudyInsights | null>(null), [insightsError, setInsightsError] = useState("");
  useEffect(() => { setEnabled(settings.enabled); setModes(settings.modes.filter(m => LECTURER_MODES.includes(m))); }, [settings.revision, settings.enabled, settings.modes.join(",")]);

  // Not allowed for this document and not on: the switch would only be refused, so the sentence stands alone.
  const blocked = !settings.enabled && (capability.can_enable ?? capability.real_materials_allowed) === false;
  const changed = enabled !== settings.enabled || modes.join(",") !== settings.modes.filter(m => LECTURER_MODES.includes(m)).join(",");
  async function save() {
    setBusy(true); setError(""); setMessage("");
    try {
      // Grading a self-check answer goes with the self-check mode.
      const sent = modes.includes("quiz") ? [...modes, "check" as StudyMode] : modes;
      await confirmWrite(`/materials/${materialId}/study-assistant`, { revision: settings.revision, enabled, modes: sent },
        "study-assistant-settings", t("sta.manage.confirmTitle"), "PUT");
      setMessage(t("sta.manage.saved")); await onSaved();
    } catch (e) { setError(e instanceof Error ? e.message : t("sta.error")); } finally { setBusy(false); }
  }
  async function loadInsights() {
    setInsightsError("");
    try { setInsights(await api.studyInsights(versionId)); } catch (e) { setInsightsError(e instanceof Error ? e.message : t("sta.error")); }
  }

  return <section className={`${styles.panel} ${styles.stack}`} aria-label={t("sta.manage.title")}>
    <h3>{t("sta.manage.title")}</h3>
    {blocked ? <p className={styles.muted}>{t("sta.manage.notAllowed")}</p> : <>
    <label className={styles.tutorToggle}><input type="checkbox" checked={enabled} disabled={busy || !capability.manage} onChange={e => setEnabled(e.target.checked)} /> {t("sta.manage.enabled")}</label>
    <fieldset className={styles.tutorFieldset} disabled={busy || !enabled || !capability.manage}><legend>{t("sta.manage.modes")}</legend>
      {LECTURER_MODES.map(m => <label key={m}><input type="checkbox" checked={modes.includes(m)}
        onChange={e => setModes(list => e.target.checked ? LECTURER_MODES.filter(x => x === m || list.includes(x)) : list.filter(x => x !== m))} /> {t(`sta.mode.${m}` as MessageKey)}</label>)}
    </fieldset>
    {enabled && !modes.length && <p className="campus-note">{t("sta.manage.needMode")}</p>}
    {changed && modes.length > 0 && capability.manage && <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void save()}>{t("sta.manage.save")}</button>}
    </>}
    {message && <p role="status">{message}</p>}{error && <p role="alert">{error}</p>}
    <details onToggle={e => { if ((e.target as HTMLDetailsElement).open && !insights) void loadInsights(); }}>
      <summary>{t("sta.insights.title")}</summary>
      <p className={styles.muted}>{t("sta.insights.note", { k: insights?.min_learners ?? 5 })}</p>
      {insightsError && <p role="alert">{insightsError}</p>}
      {insights && (insights.pages.length ? <ul className={styles.tutorInsights}>{insights.pages.map(p => <li key={p.page_no}>
        <button type="button" className="campus-text-button" onClick={() => onOpenPage(p.page_no)}>{t("sta.page", { p: p.page_no })}</button>
        <span>{t("sta.insights.row", { n: p.asks, s: p.learners, u: p.unanswered })}{p.reported ? `, ${t("sta.insights.reported", { n: p.reported })}` : ""}</span></li>)}</ul> : <p>{t("sta.insights.empty")}</p>)}
      {insights && insights.asks_on_hidden_pages > 0 && <p className={styles.muted}>{t("sta.insights.hidden", { n: insights.asks_on_hidden_pages, k: insights.min_learners })}</p>}
      {insights && (insights.reports_on_hidden_pages ?? 0) > 0 && <p className={styles.muted}>{t("sta.insights.hiddenReports", { n: insights.reports_on_hidden_pages! })}</p>}
      {insights && <button type="button" className="campus-text-button" onClick={() => void loadInsights()}>{t("sta.insights.refresh")}</button>}
    </details>
  </section>;
}

/** What the confirmation dialog shows before the lecturer's change is saved. */
export function StudySettingsPreview({ value }: { value: { material_title: string; before: { enabled: boolean; modes: StudyMode[] }; after: { enabled: boolean; modes: StudyMode[] }; disclosure: string } }) {
  const t = useT();
  const line = (s: { enabled: boolean; modes: StudyMode[] }) => s.enabled
    ? `${t("sta.manage.on")}: ${s.modes.filter(m => LECTURER_MODES.includes(m)).map(m => t(`sta.mode.${m}` as MessageKey)).join(", ")}` : t("sta.manage.off");
  return <div className={styles.stack}>
    <p><strong>{value.material_title}</strong></p>
    <dl><div><dt>{t("sta.manage.before")}</dt><dd>{line(value.before)}</dd></div><div><dt>{t("sta.manage.after")}</dt><dd>{line(value.after)}</dd></div></dl>
    {value.after.enabled && <p>{value.disclosure}</p>}
  </div>;
}
