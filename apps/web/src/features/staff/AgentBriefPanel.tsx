"use client";

import React, { useState } from "react";
import { Sparkles, X } from "lucide-react";
import { IconButton } from "@/components/shared/IconButton";
import { problemMessage, staffApi, TICKET_STATUS_LABEL, type AgentBrief, type TicketStatus } from "@/lib/campus-ops-api";
import { useAgentEnabled } from "@/lib/features";

/** The server writes a case's status as its code; an officer reads it in words. */
const inWords = (fact: string) => fact.replace(/\b(SUBMITTED|IN_REVIEW|NEED_INFO|RESOLVED|REJECTED|CANCELLED)\b/g, (code) => TICKET_STATUS_LABEL[code as TicketStatus].toLowerCase());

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
  const known = brief.rules.response_class === "grounded_answer" || brief.rules.response_class === "partial_answer";
  return (
    <section className="desk-brief" aria-label="Tóm tắt của trợ lý" data-testid="agent-brief">
      <header><h4><Sparkles size={18} aria-hidden="true" />Tóm tắt của trợ lý</h4><IconButton label="Đóng tóm tắt" onClick={() => setBrief(null)} icon={<X size={18} />} /></header>
      {brief.facts.length > 0 && <ul>{brief.facts.map((fact, index) => <li key={index}>{inWords(fact)}</li>)}</ul>}
      <h5>Quy định liên quan</h5>
      <p>{known ? brief.rules.text : brief.rules.response_class === "system_error" ? "Chưa tra được quy định lúc này. Hãy đóng tóm tắt rồi thử lại sau ít phút." : "Chưa tìm thấy quy định phù hợp trong kho tài liệu."}</p>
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
