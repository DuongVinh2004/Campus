"use client";

import React, { useState } from "react";
import { Sparkles } from "lucide-react";
import { problemMessage, staffApi, type AgentBrief } from "@/lib/campus-ops-api";
import { useAgentEnabled } from "@/lib/features";

/** AG5: case brief for the officer. Nothing is sent: "Dùng bản nháp" only fills the reply box the officer submits. */
export function AgentBriefPanel({ ticketId, onUseDraft }: { ticketId: string; onUseDraft: (text: string) => void }) {
  const [brief, setBrief] = useState<AgentBrief | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const enabled = useAgentEnabled("staff_brief");

  async function load() {
    setBusy(true);
    setError("");
    try {
      setBrief(await staffApi.agentBrief(ticketId));
    } catch (err) {
      setError(problemMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (!enabled) return null;
  return <section className="space-y-2 rounded-lg border border-[var(--border-color)] p-3" aria-label="Trợ lý hồ sơ" data-testid="agent-brief">
    <button type="button" onClick={() => void load()} disabled={busy} data-testid="agent-brief-load"
      className="min-h-[44px] px-3 py-2 rounded-lg border border-[var(--border-color)] text-sm inline-flex items-center gap-2 disabled:opacity-50">
      <Sparkles className="h-4 w-4 shrink-0" aria-hidden="true" />
      {busy ? "Đang tóm tắt…" : brief ? "Tóm tắt lại" : "Trợ lý tóm tắt hồ sơ"}
    </button>
    {error && <p role="alert" className="text-sm">{error}</p>}
    {brief && <div className="space-y-2 text-sm">
      <ul className="list-disc pl-5">{brief.facts.map((fact, i) => <li key={i}>{fact}</li>)}</ul>
      <div>
        <p className="font-semibold">Quy định liên quan</p>
        <p className="whitespace-pre-line">{brief.rules.response_class === "grounded_answer" || brief.rules.response_class === "partial_answer"
          ? brief.rules.text : "Chưa tìm thấy quy định phù hợp trong kho tài liệu."}</p>
      </div>
      {brief.draft_reply && <div className="space-y-1">
        <p className="font-semibold">Bản nháp phản hồi</p>
        <p className="whitespace-pre-line rounded border border-dashed border-[var(--border-color)] p-2">{brief.draft_reply}</p>
        <button type="button" data-testid="agent-brief-use" onClick={() => onUseDraft(brief.draft_reply ?? "")}
          className="min-h-[44px] px-3 py-2 rounded-lg border border-[var(--border-color)] text-sm">Dùng bản nháp</button>
      </div>}
      <p className="text-xs text-[var(--text-secondary)]">{brief.note}</p>
    </div>}
  </section>;
}
