"use client";
import Link from "@/components/shared/PageLink";
import { useT } from "@/lib/i18n";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { useEffect, useState } from "react";
import { Brain, Plus } from "lucide-react";
import { AssistantMemoryClient, type MemoryItem, type MemoryPage, type MemoryValue, type PersonalPreview } from "@/lib/assistant-memory";
import { assistantClientId } from "@/lib/assistant-state-service";
import { useOptionalUnifiedAssistant } from "@/lib/assistant-runtime-context";
import { useStore } from "@/lib/store-context";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { AsyncState } from "@/components/AsyncState";
import { viDateTime } from "@/lib/training-api";

const client = new AssistantMemoryClient();
const buffers = new Map<string, { topic: string; text: string; kind: MemoryValue["kind"]; editing: MemoryItem | null }>();

export function MemoryCenter() {
  const t = useT();
  const runtime = useOptionalUnifiedAssistant();
  const { dataConfig } = useStore();
  // Without the assistant runtime there is nothing to sign in to: say the feature is off instead of blaming the session.
  if (!runtime) return (
    <div role="status" className="campus-empty-state">
      <Brain aria-hidden="true" />
      <h2>{t("mcx.off")}</h2>
      <p>{t("mcx.offNote")}</p>
      <Link href="/chat" className="fluent-btn-secondary">{t("mcx.offLink")}</Link>
    </div>
  );
  const actorKey = runtime?.actor && runtime.capabilities ? `${CAMPUS_API_BASE_URL}:${dataConfig?.mode}:${runtime.capabilities.tenant_id}:${runtime.actor.user_id}:${[...runtime.actor.roles].sort().join(",")}` : "";
  return actorKey && runtime ? <ActorMemory key={actorKey} actorKey={actorKey} guard={runtime.guard} /> : <div role="status" className="campus-empty-state"><Brain aria-hidden="true" /><p>{t("mcx.1")}</p></div>;
}

function ActorMemory({ actorKey, guard }: { actorKey: string; guard: () => Promise<unknown> }) {
  const t = useT();
  const retained = buffers.get(actorKey);
  const [page, setPage] = useState<MemoryPage | null>(null);
  const [topic, setTopic] = useState(retained?.topic || "");
  const [text, setText] = useState(retained?.text || "");
  const [kind, setKind] = useState<MemoryValue["kind"]>(retained?.kind || "preference");
  const [editing, setEditing] = useState<MemoryItem | null>(retained?.editing || null);
  const [pending, setPending] = useState<{ preview: PersonalPreview; clientId: string; label: string } | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [exported, setExported] = useState("");
  const [writing, setWriting] = useState(false);
  useEffect(() => { buffers.set(actorKey, { topic, text, kind, editing }); }, [actorKey, topic, text, kind, editing]);
  useEffect(() => { let active = true; void guard().then(() => client.read()).then(value => { if (active) setPage(value); }).catch(e => { if (active) setError(e instanceof Error ? e.message : t("mcx.2")); }); return () => { active = false; }; }, [actorKey]);
  async function run(work: () => Promise<void>) { setBusy(true); setError(""); try { await guard(); await work(); await guard(); } catch (e) { setError(e instanceof Error ? e.message : t("mcx.2")); } finally { setBusy(false); } }
  async function prepare(change: Parameters<typeof client.preview>[0], version: number) {
    const clientId = assistantClientId(), preview = await client.preview(change, version, clientId);
    const label = change.operation === "save" ? t("mcx.32", { topic: change.value.topic, text: change.value.text, d: viDateTime(change.value.valid_until) })
      : change.operation === "forget" ? t("mcx.33") : t(change.enabled ? "mcx.34" : "mcx.new_off");
    setPending({ preview, clientId, label }); setConfirmed(false);
  }
  async function readback() {
    if (!pending) return;
    const receipt = await client.receipt(pending.clientId);
    if (receipt.client_id !== pending.clientId || receipt.state !== "committed") throw new Error(t("mcx.3"));
    const next = await client.read(); await guard(); setPage(next);
    setMessage(t("mcx.35"));
    setPending(null); setConfirmed(false); setWriting(false); setEditing(null); setTopic(""); setText("");
  }
  if (!page) return error ? <AsyncState status="error" errorMessage={error} onRetry={() => void run(async () => setPage(await client.read()))} /> : <AsyncState status="loading" />;
  const on = Boolean(page.control?.payload.enabled);
  const remembered = page.items.filter(item => item.state !== "suppressed"), forgotten = page.items.filter(item => item.state === "suppressed");
  const save = (event: React.FormEvent) => {
    event.preventDefault();
    void run(() => prepare({ operation: "save", value: { kind, topic, text,
      valid_until: editing?.value?.valid_until || new Date(Date.now() + 30 * 86400000).toISOString() } }, editing?.version || 0));
  };
  return (
    <section aria-label={t("mcx.4")} className="privacy">
      {error && !pending && <div role="alert" className="campus-alert" data-tone="danger"><p>{error} {t("mcx.36")}</p></div>}
      {message && <div role="status" className="campus-alert" data-tone="success"><p>{message}</p></div>}
      <section className="campus-panel switches">
        <ul><li>
          <label htmlFor="memory-on"><strong>{t("mcx.4")}</strong><small>{t(on ? "mcx.8" : "mcx.9")}</small></label>
          <input id="memory-on" type="checkbox" role="switch" className="campus-switch" checked={on} disabled={busy || Boolean(pending)}
            onChange={() => void run(() => prepare({ operation: "control", enabled: !on }, page.control?.version || 0))} />
        </li></ul>
        <p>{t("mcx.5")}</p>
        <details className="campus-more"><summary>{t("mcx.more")}</summary><p>{t("mcx.6")}</p><p>{t("mcx.7")}</p></details>
      </section>

      <section className="campus-panel">
        <div className="panel-head">
          <h2>{t("mcx.list")}</h2>
          <button type="button" className="fluent-btn-primary" onClick={() => { setEditing(null); setWriting(true); }}><Plus size={18} aria-hidden="true" />{t("mcx.20")}</button>
        </div>
        {remembered.length === 0 ? <p>{t("mcx.none")}</p> : (
          <ul className="campus-entries">
            {remembered.map(item => (
              <li key={item.key} className="campus-entry">
                <div className="campus-entry-what">
                  <strong>{item.value?.topic || item.locked_reason}</strong>
                  {item.value && <span>{item.value.text}</span>}
                  {item.value && <small>{t("mcx.41", { d: viDateTime(item.value.valid_until) })}</small>}
                </div>
                <div className="campus-entry-actions">
                  {item.value && <button type="button" className="fluent-btn-secondary" disabled={busy || Boolean(pending)}
                    onClick={() => { setEditing(item); setTopic(item.value!.topic); setText(item.value!.text); setKind(item.value!.kind); setWriting(true); }}>{t("mcx.23")}</button>}
                  {item.state === "active" && <button type="button" className="campus-text-button" data-tone="danger" disabled={busy || Boolean(pending)}
                    onClick={() => void run(() => prepare({ operation: "forget", key: item.key }, item.version))}>{t("mcx.24")}</button>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {page.next_cursor && <button type="button" className="fluent-btn-secondary" disabled={busy}
          onClick={() => void run(async () => { const next = await client.read(page.next_cursor!); setPage({ ...next, items: [...page.items, ...next.items] }); })}>{t("mcx.25")}</button>}
        {forgotten.length > 0 && <details className="campus-more"><summary>{t("mcx.22", { n: forgotten.length })}</summary>
          <ul className="campus-entries">{forgotten.map(item => <li key={item.key} className="campus-entry" data-muted><div className="campus-entry-what"><small>{viDateTime(item.updated_at)}</small></div></li>)}</ul></details>}
        <button type="button" className="campus-text-button" disabled={busy}
          onClick={() => void run(async () => setExported(JSON.stringify(await client.exportPage(), null, 2)))}>{t("mcx.26")}</button>
        {exported && <pre className="memory-export" tabIndex={0}>{exported}</pre>}
      </section>

      {writing && !pending && (
        <AccessibleDialog closeOnBackdrop={false} open onClose={() => setWriting(false)} preventClose={busy} labelledBy="memory-form-title" className="campus-sheet">
          <form className="campus-form" onSubmit={save}>
            <div className="campus-sheet-head"><h2 id="memory-form-title">{t(editing ? "mcx.19" : "mcx.20")}</h2></div>
            <div className="campus-field"><label htmlFor="memory-kind">{t("mcx.13")}</label>
              <select id="memory-kind" value={kind} disabled={Boolean(editing)} onChange={e => setKind(e.target.value as MemoryValue["kind"])}>
                <option value="preference">{t("mcx.14")}</option>
                <option value="goal">{t("mcx.15")}</option>
                <option value="confirmed_fact">{t("mcx.16")}</option>
              </select></div>
            <div className="campus-field"><label htmlFor="memory-topic">{t("mcx.topic")}</label>
              <input id="memory-topic" required maxLength={100} value={topic} disabled={Boolean(editing)} onChange={e => setTopic(e.target.value)} /></div>
            <div className="campus-field"><label htmlFor="memory-text">{t("mcx.17")}</label>
              <textarea id="memory-text" required maxLength={1000} rows={4} value={text} onChange={e => setText(e.target.value)} />
              <small>{t("mcx.18")}</small></div>
            {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error}</p></div>}
            <div className="campus-sheet-foot">
              <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => setWriting(false)}>{t("mcx.21")}</button>
              <button type="submit" className="fluent-btn-primary" disabled={busy}>{t("mcx.39")}</button>
            </div>
          </form>
        </AccessibleDialog>
      )}

      {pending && (
        <AccessibleDialog open onClose={() => setPending(null)} preventClose={busy} labelledBy="memory-confirm-title" className="campus-sheet confirm-card">
          <h2 id="memory-confirm-title">{t("mcx.27")}</h2>
          <div className="confirm-text"><p>{pending.label}</p>
            {error && <div role="alert" className="campus-alert" data-tone="danger"><p>{error} {t("mcx.36")}</p></div>}
            <label className="campus-check"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} /><span>{t("mcx.28")}</span></label>
            <small>{t("mcx.42", { d: viDateTime(pending.preview.expires_at) })}</small></div>
          <div className="campus-sheet-foot">
            <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => setPending(null)}>{t("mcx.31")}</button>
            {error && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={() => void run(readback)}>{t("mcx.30")}</button>}
            <button type="button" className="fluent-btn-primary" disabled={!confirmed || busy}
              onClick={() => void run(async () => { await client.confirm(pending.preview); await readback(); })}>{t("mcx.29")}</button>
          </div>
        </AccessibleDialog>
      )}
    </section>
  );
}
