"use client";

import React, { useEffect, useState } from "react";
import Link from "@/components/shared/PageLink";
import { FileText, ListChecks } from "lucide-react";
import { FeatureGate } from "../../lib/features";
import { policyApi, POLICY_PREFILL_KEY, type PolicyMatch } from "../../lib/policy-api";
import { useShellRole } from "../../lib/shell-actor";
import { proceduresApi, type ProcedureText } from "../../lib/procedures-api";
import { EXTRACTED_KEY, PENDING_KEY } from "../procedures/ProcedureRunner";

function PolicyCard({ text }: { text: string }) {
  const [match, setMatch] = useState<PolicyMatch | null>(null);
  useEffect(() => {
    let alive = true;
    policyApi.match(text).then(m => { if (alive) setMatch(m); }).catch(() => { if (alive) setMatch(null); });
    return () => { alive = false; };
  }, [text]);
  if (!match?.topic) return null;
  const remember = () => {
    try { window.sessionStorage.setItem(POLICY_PREFILL_KEY, JSON.stringify({ topic: match.topic, values: match.values })); } catch { /* optional */ }
  };
  return (
    <aside aria-label="Kiểm tra điều kiện" className="chat-next">
      <ListChecks size={20} aria-hidden="true" />
      <div>
        <strong>Kiểm tra điều kiện: {match.label}</strong>
        <p>Nhập số liệu của bạn để biết có đạt theo quy chế hay không.{match.evidence.length > 0 && <> Đã điền sẵn {match.evidence.map(e => `“${e.snippet}”`).join(", ")} từ câu hỏi, bạn kiểm tra lại nhé.</>}</p>
      </div>
      <Link href="/policy/simulator" onClick={remember} className="fluent-btn-secondary">Mở trình kiểm tra</Link>
    </aside>
  );
}

function ProcedureCard({ text }: { text: string }) {
  const [found, setFound] = useState<ProcedureText | null>(null);
  const [title, setTitle] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    proceduresApi.fromText(text).then(r => {
      if (!alive) return;
      setFound(r);
      if (r.procedure_id && r.extracted.length > 0) {
        try { window.sessionStorage.setItem(PENDING_KEY(r.procedure_id), JSON.stringify(Object.fromEntries(r.extracted.map(e => [e.field, e.value])))); } catch { /* optional */ }
      }
      setTitle(r.suggestions.find(s => s.procedure_id === r.procedure_id)?.title ?? null);
    }).catch(() => { if (alive) setFound(null); });
    return () => { alive = false; };
  }, [text]);
  if (found?.elsewhere) return (
    <aside aria-label="Nơi làm việc này" className="chat-next">
      <FileText size={20} aria-hidden="true" />
      <div><strong>{found.elsewhere.title}</strong><p>Chọn lớp, mở mục đơn xin nghỉ rồi gửi cho giảng viên. Đây không phải thủ tục nghỉ học tạm thời.</p></div>
      <Link href={found.elsewhere.href} className="fluent-btn-secondary">Mở trang lớp</Link>
    </aside>
  );
  if (!found || !found.procedure_id) return null;

  const begin = async () => {
    setBusy(true); setError(null);
    try {
      const run = await proceduresApi.start(found.procedure_id as string);
      const extracted = Object.fromEntries(found.extracted.map(e => [e.field, e.value]));
      try { window.sessionStorage.setItem(EXTRACTED_KEY(run.id), JSON.stringify(extracted)); } catch { /* optional */ }
      window.location.assign(`/services/procedures?run=${encodeURIComponent(run.id)}`);
    } catch (e) { setError(e instanceof Error ? e.message : "Không bắt đầu được."); setBusy(false); }
  };
  return (
    <aside aria-label="Làm thủ tục cùng trợ lý" className="chat-next">
      <FileText size={20} aria-hidden="true" />
      <div>
        <strong>Làm thủ tục: {title ?? found.procedure_id}</strong>
        <p>Trợ lý giúp bạn điền và kiểm tra điều kiện. Hồ sơ chỉ được gửi sau khi bạn xem lại và bấm “Gửi hồ sơ”.</p>
        {error && <p role="alert" className="campus-field-error">{error}</p>}
      </div>
      <button type="button" className="fluent-btn-primary" onClick={() => void begin()} disabled={busy}>{busy ? "Đang mở…" : "Bắt đầu cùng trợ lý"}</button>
    </aside>
  );
}

/** Cards shown under a student's own question when it looks like a policy check or a procedure. Each card sits behind its feature flag. */
export function ChatSuggestionCards({ text }: { text: string }) {
  const role = useShellRole();
  const question = text.trim();
  if (question.length < 8 || question.length > 1000) return null;
  return (
    <div className="chat-suggestions">
      <FeatureGate feature="policy.simulator"><PolicyCard text={question} /></FeatureGate>
      {/* Only a student can start a procedure; the API refuses the others. */}
      {(!role || role === "student") && <FeatureGate feature="agent.procedures"><ProcedureCard text={question} /></FeatureGate>}
    </div>
  );
}
