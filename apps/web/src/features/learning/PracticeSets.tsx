"use client";

import { DoneMark } from "@/components/brand/DoneMark";
import { useT, type MessageKey } from "@/lib/i18n";
import "@/lib/i18n/learning";
import { useFeatureSwitch } from "@/lib/features";
import { useSaveOver } from "@/lib/one-key";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { LearningGateway, type LearningMaterial } from "../../lib/data/api/learning-gateway";
import { Plus, X } from "lucide-react";
import { AccessibleDialog } from "../../components/shared/AccessibleDialog";
import { IconButton } from "../../components/shared/IconButton";
import styles from "./learning.module.css";
import { ClassMastery, MyMastery, TutorBox, type TutorState } from "./TutorPanels";

const gateway = new LearningGateway();

interface Option { id: string; text: string }
interface Citation { page_no: number; quote: string }
interface StudentItem { id: string; kind: "single_choice" | "multi_choice" | "short_answer"; prompt: string; options: Option[] }
interface StaffItem extends StudentItem { answer: string[]; accepted: string[]; explanation: string; citations: Citation[]; revision: number }
interface SetRow { id: string; version_id?: string; title: string; status: "DRAFT" | "PUBLISHED" | "RETIRED"; revision: number; item_count?: number; items?: (StudentItem | StaffItem)[] }
// While the class uses the tutor, a wrong answer before the lecturer's threshold comes back without the answer and with `tutor`.
interface Result { correct: boolean; answer?: string[]; accepted?: string[]; explanation?: string; citations?: Citation[]; next_review_at: string; tutor?: TutorState }

const STATUS: Record<SetRow["status"], MessageKey> = { DRAFT: "psx.1", PUBLISHED: "psx.2", RETIRED: "psx.3" };

function message(error: unknown, t: (key: MessageKey) => string): string {
  return error instanceof Error && error.message ? error.message : t("psx.10");
}

type Ask = (versionId: string, page: number, question: string) => void;

function StudentSession({ set, onDone, onAsk }: { set: SetRow; onDone: () => void; onAsk?: Ask }) {
  const t = useT();
  const [items, setItems] = useState<StudentItem[] | null>(null);
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [score, setScore] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    gateway.request<SetRow>(`/practice-sets/${set.id}/session`)
      .then((row) => { if (!cancelled) setItems((row.items ?? []) as StudentItem[]); })
      .catch((caught) => { if (!cancelled) setError(message(caught, t)); });
    return () => { cancelled = true; };
  }, [set.id]);

  if (error) return <p role="alert">{error}</p>;
  if (!items) return <p role="status">{t("psx.11")}</p>;
  if (items.length === 0) return <div className={styles.stack}><p>{t("psx.12")}</p><div className={styles.row}><button type="button" onClick={onDone}>{t("psx.13")}</button></div></div>;
  if (index >= items.length) {
    return <div className="campus-done" data-testid="practice-summary"><DoneMark size={60} /><p>{t("psx.5", { n: items.length, s: score })}</p><button type="button" onClick={onDone}>{t("psx.13")}</button></div>;
  }
  const item = items[index];

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = item.kind === "short_answer" ? { text } : { choices: picked };
      const reply = await gateway.write<Result>(`/practice-items/${item.id}/attempts`, body);
      setResult(reply);
      setScore((value) => value + (reply.correct ? 1 : 0));
    } catch (caught) {
      setError(message(caught, t));
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setResult(null);
    setPicked([]);
    setText("");
    setIndex((value) => value + 1);
  }

  function retry() {
    setResult(null);
    setPicked([]);
    setText("");
  }

  const toggle = (id: string) => setPicked((current) => item.kind === "single_choice" ? [id] : current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
  const ready = item.kind === "short_answer" ? text.trim().length > 0 : picked.length > 0;
  return (
    <form onSubmit={(event) => void submit(event)} className={styles.stack} data-testid="practice-question">
      <p className={styles.muted}>{t("psx.6", { i: index + 1, n: items.length })}</p>
      <div className={styles.progress} aria-hidden="true"><i style={{ width: `${((index + (result && !result.tutor ? 1 : 0)) / items.length) * 100}%` }} /></div>
      <p className={styles.question}>{item.prompt}</p>
      {item.kind === "short_answer" ? (
        <label>{t("psx.14")}<input value={text} disabled={!!result} maxLength={500} onChange={(event) => setText(event.target.value)} /></label>
      ) : (
        <fieldset disabled={!!result}>
          <legend>{item.kind === "single_choice" ? t("psx.15") : t("psx.16")}</legend>
          {item.options.map((option) => (
            <label key={option.id}>
              <input type={item.kind === "single_choice" ? "radio" : "checkbox"} name="choice" checked={picked.includes(option.id)} onChange={() => toggle(option.id)} />
              {option.text}
            </label>
          ))}
        </fieldset>
      )}
      {error && <p role="alert">{error}</p>}
      {!result ? <div className={styles.row}><button type="submit" disabled={!ready || busy}>{t("psx.17")}</button><button type="button" onClick={onDone}>{t("psx.43")}</button></div> : result.tutor ? (
        <TutorBox itemId={item.id} tutor={result.tutor} onRetry={retry} />
      ) : (
        <div data-testid="practice-result" className={styles.result} data-correct={result.correct} role="status">
          <strong>{result.correct ? t("psx.18") : t("psx.19")}</strong>
          {item.kind === "short_answer" ? <p>{t("psx.7", { a: (result.accepted ?? []).join("; ") })}</p>
            : <p>{t("psx.8", { a: item.options.filter((o) => (result.answer ?? []).includes(o.id)).map((o) => o.text).join("; ") })}</p>}
          {result.explanation && <p>{result.explanation}</p>}
          {(result.citations ?? []).map((citation) => <blockquote key={`${citation.page_no}:${citation.quote}`}>{t("ldx.53", { p: citation.page_no })}: {citation.quote}</blockquote>)}
          <div className={styles.row}><button type="button" className={styles.primary} onClick={next}>{index + 1 < items.length ? t("psx.20") : t("psx.21")}</button>
          {onAsk && set.version_id && <button type="button" onClick={() => onAsk(set.version_id!, result.citations?.[0]?.page_no ?? 1, t("psx.askText", { q: item.prompt }))}>{t("psx.ask")}</button>}</div>
        </div>
      )}
    </form>
  );
}

interface Choice { text: string; right: boolean }
const blankChoices: Choice[] = [{ text: "", right: true }, { text: "", right: false }];

/** One question of a draft: a new one, or `item` to correct. A set that is out for the class is no longer changed. */
function ItemForm({ set, item, onSaved, onClose }: { set: SetRow; item?: StaffItem; onSaved: (revision: number) => void; onClose?: () => void }) {
  const t = useT();
  const [kind, setKind] = useState<StudentItem["kind"]>(item?.kind ?? "single_choice");
  const [prompt, setPrompt] = useState(item?.prompt ?? "");
  const [choices, setChoices] = useState<Choice[]>(() => item?.options.length ? item.options.map((option) => ({ text: option.text, right: item.answer.includes(option.id) })) : blankChoices);
  const [answer, setAnswer] = useState(item?.accepted.join("\n") ?? "");
  const [explanation, setExplanation] = useState(item?.explanation ?? "");
  const [page, setPage] = useState(String(item?.citations[0]?.page_no ?? 1));
  const [quote, setQuote] = useState(item?.citations[0]?.quote ?? "");
  const saveOver = useSaveOver<{ id: string; set_revision: number }>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const filled = choices.map((choice) => ({ ...choice, text: choice.text.trim() })).filter((choice) => choice.text)
        .map((choice, i) => ({ ...choice, id: String.fromCharCode(97 + i) }));
      if (kind !== "short_answer" && (filled.length < 2 || !filled.some((choice) => choice.right))) throw new Error(t("psx.47"));
      const body = {
        ...(item && { item_id: item.id }), kind, prompt, explanation,
        options: kind === "short_answer" ? [] : filled.map(({ id, text }) => ({ id, text })),
        answer: kind === "short_answer" ? [] : filled.filter((choice) => choice.right).map((choice) => choice.id),
        accepted: kind === "short_answer" ? answer.split(/[|\n]/).map((part) => part.trim()).filter(Boolean) : [],
        citations: [{ page_no: Number(page), quote }, ...(item?.citations.slice(1) ?? [])],
      };
      const saved = await saveOver(item?.id ?? "new", body, before => gateway.write<{ id: string; set_revision: number }>(`/practice-sets/${set.id}/items`,
        { ...(before && { item_id: before.id }), ...body, revision: before?.set_revision ?? set.revision }, "PUT"));
      setPrompt(""); setChoices(blankChoices); setAnswer(""); setExplanation(""); setQuote("");
      onSaved(saved.set_revision);
    } catch (caught) {
      setError(message(caught, t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void save(event)} data-ask className={styles.stack} aria-label={item ? t("psx.52", { q: item.prompt }) : t("psx.22")}>
      <div className={styles.form}><label>{t("psx.23")}
        <select value={kind} onChange={(event) => {
          const next = event.target.value as StudentItem["kind"];
          setKind(next);
          if (next === "single_choice") setChoices((current) => { const right = current.findIndex((choice) => choice.right); return current.map((choice, i) => ({ ...choice, right: i === Math.max(0, right) })); });
        }}>
          <option value="single_choice">{t("psx.24")}</option><option value="multi_choice">{t("psx.25")}</option><option value="short_answer">{t("psx.26")}</option>
        </select>
      </label>
      <label>{t("psx.32")}<input type="number" min={1} max={500} value={page} onChange={(event) => setPage(event.target.value)} required /></label></div>
      <label>{t("psx.27")}<input value={prompt} maxLength={500} onChange={(event) => setPrompt(event.target.value)} required /></label>
      {kind === "short_answer" ? <label>{t("psx.29")}<textarea rows={2} value={answer} onChange={(event) => setAnswer(event.target.value)} required /></label>
        : <fieldset className={styles.answers}><legend>{kind === "single_choice" ? t("psx.28") : t("psx.30")}</legend>
          {choices.map((choice, i) => <div key={i}>
            <input type={kind === "single_choice" ? "radio" : "checkbox"} name="right" aria-label={t("psx.48", { n: i + 1 })} checked={choice.right}
              onChange={(event) => setChoices((current) => current.map((row, at) => at === i ? { ...row, right: event.target.checked } : kind === "single_choice" ? { ...row, right: false } : row))} />
            <input aria-label={t("psx.49", { n: i + 1 })} placeholder={t("psx.49", { n: i + 1 })} value={choice.text}
              onChange={(event) => setChoices((current) => current.map((row, at) => at === i ? { ...row, text: event.target.value } : row))} />
            {choices.length > 2 && <IconButton label={t("psx.50", { n: i + 1 })} icon={<X size={18} />} onClick={() => setChoices((current) => current.filter((_, at) => at !== i))} />}
          </div>)}
          {choices.length < 6 && <button type="button" className="campus-text-button" style={{ justifySelf: "start" }} onClick={() => setChoices((current) => [...current, { text: "", right: false }])}><Plus size={18} aria-hidden="true" /> {t("psx.51")}</button>}
        </fieldset>}
      <label>{t("psx.31")}<input value={explanation} maxLength={1000} onChange={(event) => setExplanation(event.target.value)} /></label>
      <label>{t("psx.33")}<textarea value={quote} onChange={(event) => setQuote(event.target.value)} minLength={12} required /></label>
      {error && <p role="alert">{error}</p>}
      <div className={styles.row}><button type="submit" disabled={busy}>{busy ? t("psx.34") : item ? t("psx.53") : t("psx.22")}</button>
        {onClose && <button type="button" disabled={busy} onClick={onClose}>{t("psx.54")}</button>}</div>
    </form>
  );
}

type Draft = Omit<StaffItem, "id" | "revision">;

/** Questions a model proposes from the lecture. Taking one is the save of any question; the others are forgotten. */
function DraftedItems({ set, pages, onSaved }: { set: SetRow; pages: number; onSaved: (revision: number) => void }) {
  const t = useT();
  const [from, setFrom] = useState("1"), [to, setTo] = useState(String(pages));
  const [drafts, setDrafts] = useState<Draft[] | null>(null), [dropped, setDropped] = useState(0);
  const [busy, setBusy] = useState<"" | "drafting" | "saving">(""), [error, setError] = useState<string | null>(null);

  async function go(event: FormEvent) {
    event.preventDefault();
    setBusy("drafting"); setError(null);
    try {
      const reply = await gateway.write<{ items: Draft[]; dropped: number }>(`/practice-sets/${set.id}/draft-questions`, { first_page: Number(from), last_page: Number(to) });
      // Those not yet taken or left out stay; the same question is not listed twice.
      setDrafts((current) => { const kept = current ?? []; return [...kept, ...reply.items.filter((d) => !kept.some((k) => k.prompt === d.prompt))]; });
      setDropped(reply.dropped);
    } catch (caught) { setError(message(caught, t)); } finally { setBusy(""); }
  }
  async function take(draft: Draft) {
    setBusy("saving"); setError(null);
    try {
      const saved = await gateway.write<{ set_revision: number }>(`/practice-sets/${set.id}/items`, { revision: set.revision, kind: draft.kind, prompt: draft.prompt, options: draft.options,
        answer: draft.answer, accepted: draft.accepted, explanation: draft.explanation, citations: draft.citations }, "PUT");
      setDrafts((current) => (current ?? []).filter((d) => d !== draft));
      onSaved(saved.set_revision);
    } catch (caught) { setError(message(caught, t)); } finally { setBusy(""); }
  }

  return <details><summary>{t("psx.draft")}</summary><div className={styles.stack}>
    <p className={styles.muted}>{t("psx.draftHelp")}</p>
    {drafts && drafts.length > 0 && <ol className={styles.practiceItems} data-testid="practice-drafts">{drafts.map((draft) => <li key={draft.prompt}>
      <span>{draft.prompt}</span>
      {draft.options.length > 0 && <ul>{draft.options.map((option) => <li key={option.id}>{option.text}</li>)}</ul>}
      <small>{t("psx.draftAnswer", { a: draft.kind === "short_answer" ? draft.accepted.join("; ") : draft.options.filter((option) => draft.answer.includes(option.id)).map((option) => option.text).join("; ") })}</small>
      {draft.explanation && <small>{draft.explanation}</small>}
      {draft.citations.map((c) => <blockquote key={c.quote}>{t("ldx.53", { p: c.page_no })}: {c.quote}</blockquote>)}
      <div className={styles.row}><button type="button" disabled={!!busy} aria-label={t("psx.draftTakeItem", { q: draft.prompt })} onClick={() => void take(draft)}>{t("psx.draftTake")}</button>
        <button type="button" className="campus-text-button" disabled={!!busy} aria-label={t("psx.draftLeaveItem", { q: draft.prompt })} onClick={() => setDrafts(drafts.filter((d) => d !== draft))}>{t("psx.draftLeave")}</button></div>
    </li>)}</ol>}
    {drafts && !busy && drafts.length === 0 && <p role="status">{t("psx.draftNone")}</p>}
    {drafts && !busy && dropped > 0 && <p className={styles.muted}>{t("psx.draftDropped", { n: dropped })}</p>}
    {error && <p role="alert">{error}</p>}
    <form className={styles.row} style={{ alignItems: "flex-end" }} onSubmit={(event) => void go(event)} aria-label={t("psx.draft")}>
      <label>{t("psx.draftFrom")} <input type="number" min={1} max={pages} value={from} required onChange={(event) => setFrom(event.target.value)} /></label>
      <label>{t("psx.draftTo")} <input type="number" min={Number(from) || 1} max={pages} value={to} required onChange={(event) => setTo(event.target.value)} /></label>
      <button type="submit" disabled={!!busy}>{busy === "drafting" ? t("psx.draftBusy") : drafts?.length ? t("psx.draftAgain") : t("psx.draftGo")}</button>
    </form>
  </div></details>;
}

function StaffSet({ summary, onChanged, draftPages }: { summary: SetRow; onChanged: () => void; /** Pages of the lecture when AI may draft from it. */ draftPages?: number }) {
  const t = useT();
  const [set, setSet] = useState<SetRow>(summary);
  const [editing, setEditing] = useState<string>();
  const [retiring, setRetiring] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    try { setSet(await gateway.request<SetRow>(`/practice-sets/${summary.id}`)); setError(null); }
    catch (caught) { setError(message(caught, t)); }
  }, [summary.id]);
  useEffect(() => { void reload(); }, [reload]);

  async function act(path: string) {
    setBusy(true);
    setError(null);
    try {
      await gateway.write(path, { revision: set.revision });
      setRetiring(false);
      await reload();
      onChanged();
    } catch (caught) {
      setError(message(caught, t));
    } finally {
      setBusy(false);
    }
  }

  const items = (set.items ?? []) as StaffItem[];
  return (
    <li className={styles.material} data-testid={`practice-set-${set.id}`}>
      <div className={styles.row}><strong>{set.title}</strong><span className="campus-pill" data-tone={set.status === "PUBLISHED" ? "success" : undefined}>{t(STATUS[set.status])}</span><span className={styles.muted}>{t("psx.4", { n: items.length })}</span></div>
      {items.length > 0 && <ol className={styles.practiceItems}>{items.map((item) => <li key={item.id}>
        {editing === item.id ? <ItemForm set={set} item={item} onClose={() => setEditing(undefined)} onSaved={(revision) => { setSet((current) => ({ ...current, revision })); setEditing(undefined); void reload(); }} /> : <>
          <span>{item.prompt}</span>
          <small>{t("psx.55", { a: item.kind === "short_answer" ? item.accepted.join("; ") : item.options.filter((option) => item.answer.includes(option.id)).map((option) => option.text).join("; "), p: item.citations.map((c) => c.page_no).join(", ") })}</small>
          {set.status === "DRAFT" && <div className={styles.row}><button type="button" className="campus-text-button" aria-label={t("psx.52", { q: item.prompt })} onClick={() => setEditing(item.id)}>{t("psx.56")}</button>
          <button type="button" className="campus-text-button" disabled={busy} aria-label={t("psx.removeItem", { q: item.prompt })} onClick={() => void act(`/practice-items/${item.id}/removal`)}>{t("psx.remove")}</button></div>}
        </>}
      </li>)}</ol>}
      {error && <p role="alert">{error}</p>}
      {set.status === "DRAFT" && (
        <>
          <details open={items.length === 0 || undefined}><summary>{t("psx.22")}</summary>
            <ItemForm set={set} onSaved={(revision) => { setSet((current) => ({ ...current, revision })); void reload(); }} />
          </details>
          {draftPages && <DraftedItems set={set} pages={draftPages} onSaved={(revision) => { setSet((current) => ({ ...current, revision })); void reload(); }} />}
          {items.length > 0 ? <button type="button" className={styles.primary} disabled={busy} onClick={() => void act(`/practice-sets/${set.id}/publication`)}>{t("psx.35")}</button> : <p className={styles.muted}>{t("psx.44")}</p>}
        </>
      )}
      {set.status === "PUBLISHED" && <div className={styles.row}><button type="button" disabled={busy} onClick={() => setRetiring(true)}>{t("psx.retire")}</button></div>}
      <AccessibleDialog open={retiring} onClose={() => setRetiring(false)} preventClose={busy} labelledBy={`retire-${set.id}`} className={`campus-sheet ${styles.dialog}`}>
        <h2 id={`retire-${set.id}`}>{t("psx.retireTitle", { s: set.title })}</h2>
        <p>{t("psx.retireHelp")}</p>
        {error && <p role="alert">{error}</p>}
        <div className="campus-sheet-foot"><button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => setRetiring(false)}>{t("psx.54")}</button>
          <button type="button" className="fluent-btn-primary" disabled={busy} onClick={() => void act(`/practice-sets/${set.id}/retirement`)}>{t("psx.retire")}</button></div>
      </AccessibleDialog>
    </li>
  );
}

export function SessionPracticeSets({ sessionId, materials, canManage, actorId, offeringId, onAsk }: { sessionId: string; materials: LearningMaterial[]; canManage: boolean; actorId: string; offeringId?: string; onAsk?: Ask }) {
  const t = useT();
  const [sets, setSets] = useState<SetRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [versionId, setVersionId] = useState("");
  const [active, setActive] = useState<SetRow | null>(null);
  const versions = materials.filter((m) => m.visibility === "VISIBLE" && m.current_published_version_id).map((m) => ({ id: m.current_published_version_id as string, title: m.title }));

  /** The lecture of a set while its AI tutor may be asked. */
  const has = useFeatureSwitch();
  const assisted = (id?: string) => has("learning.study_assistant") ? materials.flatMap((m) => m.versions ?? []).find((v) => v.id === id && v.capabilities?.study_assistant?.available) : undefined;

  const load = useCallback(async () => {
    try { setSets(await gateway.list<SetRow>(`/sessions/${sessionId}/practice-sets`)); setError(null); }
    catch (caught) { setError(message(caught, t)); }
  }, [sessionId]);
  useEffect(() => { void load(); }, [load, actorId]);

  async function create(event: FormEvent) {
    event.preventDefault();
    try {
      await gateway.write(`/sessions/${sessionId}/practice-sets`, { version_id: versionId || versions[0]?.id, title });
      setTitle("");
      await load();
    } catch (caught) { setError(message(caught, t)); }
  }

  // A student sees this card only when there is something to practise.
  if (!canManage && !error && !sets?.length) return offeringId ? <MyMastery offeringId={offeringId} /> : null;
  if (active) return <section aria-label={t("psx.36")}><h3>{active.title}</h3><StudentSession set={active} onDone={() => setActive(null)} onAsk={assisted(active.version_id) ? onAsk : undefined} /></section>;
  return (<>
    <section aria-labelledby={`practice-${sessionId}`} className={styles.stack} data-testid="practice-sets">
      <h3 id={`practice-${sessionId}`}>{t("psx.37")}</h3>
      {error && <p role="alert">{error}</p>}
      {!sets ? <p role="status">{t("psx.38")}</p> : sets.length === 0 ? <p className={styles.muted}>{t("psx.39")}</p> : canManage ? (
        <ul className={styles.list}>{sets.map((row) => <StaffSet key={row.id} summary={row} onChanged={() => void load()} draftPages={assisted(row.version_id)?.page_count} />)}</ul>
      ) : (
        <ul className="campus-entries">{sets.map((row) => <li key={row.id} className="campus-entry"><span className="campus-entry-what"><strong>{row.title}</strong><span>{t("psx.9", { n: row.item_count ?? 0 })}</span></span> <button type="button" className={styles.primary} onClick={() => setActive(row)}>{t("psx.36")}</button></li>)}</ul>
      )}
      {canManage && (versions.length === 0 ? <p className={styles.muted}>{t("psx.45")}</p> : (
        <details open={sets?.length === 0 || undefined}><summary>{t("psx.40")}</summary>
        <form className={styles.stack} onSubmit={(event) => void create(event)} aria-label={t("psx.40")}>
          <div className={styles.form}>
          <label>{t("psx.41")}<input value={title} maxLength={160} onChange={(event) => setTitle(event.target.value)} required /></label>
          <label>{t("psx.42")}
            <select value={versionId} onChange={(event) => setVersionId(event.target.value)}>
              {versions.map((version) => <option key={version.id} value={version.id}>{version.title}</option>)}
            </select>
          </label>
          </div>
          <div className={styles.row}><button type="submit">{t("psx.46")}</button></div>
        </form></details>
      ))}
    </section>
    {offeringId && (canManage ? <ClassMastery offeringId={offeringId} documents={versions} /> : <MyMastery offeringId={offeringId} />)}
  </>);
}
