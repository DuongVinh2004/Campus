"use client";

import React, { useState } from "react";
import { Sparkles, X } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { problemMessage, staffApi, TICKET_STATUS_LABEL, type AgentBrief, type TicketStatus } from "@/lib/campus-ops-api";
import { useAgentEnabled } from "@/lib/features";
import { readableLocator } from "@/features/chat/locator";

/** The server writes a case's status as its code; an officer reads it in words. */
const inWords = (fact: string) => fact.replace(/\b(SUBMITTED|IN_REVIEW|NEED_INFO|RESOLVED|REJECTED|CANCELLED)\b/g, (code) => TICKET_STATUS_LABEL[code as TicketStatus].toLowerCase());

/** The server sends the sources in the order of their marks ([CIT-002], [CIT-005]…): they read as [1], [2]… of the list below the text. */
function numbered(text: string): string {
  const marks = [...new Set(text.match(/\[CIT-\d+\]/g) ?? [])].sort();
  return text.replace(/\[CIT-\d+\]/g, (mark) => `[${marks.indexOf(mark) + 1}]`);
}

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
  if (!brief) {
    return (
      <div className="desk-brief-ask" data-testid="agent-brief">
        <button type="button" className="fluent-btn-secondary" onClick={() => void load()} disabled={busy} data-testid="agent-brief-load">
          <Sparkles size={18} aria-hidden="true" />{busy ? "Đang tóm tắt…" : "Tóm tắt hồ sơ và gợi ý trả lời"}
        </button>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
      </div>
    );
  }
  // An answer, or why there is none right now: the server knows whether to come back in minutes or tomorrow.
  const said = ["grounded_answer", "partial_answer", "system_error"].includes(brief.rules.response_class);
  return (
    <section className="desk-brief" aria-label="Tóm tắt của trợ lý" data-testid="agent-brief">
      <header><h4><Sparkles size={18} aria-hidden="true" />Tóm tắt của trợ lý</h4><IconButton label="Đóng tóm tắt" onClick={() => setBrief(null)} icon={<X size={18} />} /></header>
      {brief.facts.length > 0 && <ul>{brief.facts.map((fact, index) => <li key={index}>{inWords(fact)}</li>)}</ul>}
      <h5>Quy định liên quan</h5>
      <p>{said ? numbered(brief.rules.text) : "Chưa tìm thấy quy định phù hợp trong kho tài liệu."}</p>
      {said && brief.rules.citations.length > 0 && (
        <ol aria-label="Nguồn">{brief.rules.citations.map((source, index) => {
          const place = source.locator ? readableLocator(source.locator, source.source_title) : "";
          return <li key={index}>{source.source_title}{place && `, ${place}`}</li>;
        })}</ol>
      )}
      {brief.draft_reply && (
        <>
          <h5>Bản nháp trả lời</h5>
          <blockquote>{brief.draft_reply}</blockquote>
          <button type="button" data-testid="agent-brief-use" className="fluent-btn-secondary" onClick={() => { onUseDraft(brief.draft_reply ?? ""); setBrief(null); }}>Đưa bản nháp vào ô trả lời</button>
        </>
      )}
      <small>{brief.note}</small>
    </section>
  );
}
