"use client";

import React, { useId, useState } from "react";
import { ApiClientError } from "../../lib/api/client";
import { answerQualityApi, type GapAction } from "../../lib/answer-quality-api";
import { ACTION_LABEL } from "./gap-reasons";

const ACTIONS = Object.keys(ACTION_LABEL) as GapAction[];

/** What a manager did about a gap. "Đã xử lý" names the release that answers it, filled in from the serving release on request. */
export function GapDecisionForm({ defaultAction = "NEEDS_SOURCE", onSave, onCancel }: {
  defaultAction?: GapAction;
  onSave: (body: { action: GapAction; note: string; release_ref: string }) => Promise<unknown>;
  onCancel: () => void;
}) {
  const id = useId();
  const [action, setAction] = useState<GapAction>(defaultAction);
  const [note, setNote] = useState("");
  const [release, setRelease] = useState("");
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = note.trim().length > 0 && (action !== "RESOLVED" || release.trim().length > 0);

  async function save() {
    if (!valid || busy) return;
    setBusy(true); setError(null);
    try {
      await onSave({ action, note: note.trim(), release_ref: release.trim() });
    } catch (caught) {
      setError(caught instanceof ApiClientError ? caught.message : "Không ghi nhận được. Hãy thử lại.");
      setBusy(false);
    }
  }

  async function useServingRelease() {
    setFinding(true); setError(null);
    try {
      const current = await answerQualityApi.currentRelease();
      if (current) setRelease(current);
      else setError("Chưa có bản phát hành nào đang chạy.");
    } catch {
      setError("Không đọc được bản phát hành đang chạy; hãy nhập mã.");
    } finally {
      setFinding(false);
    }
  }

  return (
    <div className="space-y-2.5 pt-1" data-testid="gap-decision-form">
      <label className="block text-sm font-medium text-[var(--text-primary)]" htmlFor={`${id}-action`}>Quyết định</label>
      <select id={`${id}-action`} value={action} onChange={(event) => setAction(event.target.value as GapAction)} className="fluent-input text-sm">
        {ACTIONS.map((value) => <option key={value} value={value}>{ACTION_LABEL[value]}</option>)}
      </select>
      <label className="block text-sm font-medium text-[var(--text-primary)]" htmlFor={`${id}-note`}>Ghi chú (tối đa 500 ký tự)</label>
      <textarea id={`${id}-note`} value={note} onChange={(event) => setNote(event.target.value)} rows={2} maxLength={500} className="fluent-input w-full text-sm" />
      {action === "RESOLVED" ? (
        <>
          <label className="block text-sm font-medium text-[var(--text-primary)]" htmlFor={`${id}-release`}>Mã bản phát hành đã thay đổi</label>
          <div className="flex flex-wrap gap-2">
            <input id={`${id}-release`} value={release} onChange={(event) => setRelease(event.target.value)} maxLength={100} className="fluent-input min-w-0 flex-1 font-mono text-sm" />
            <button type="button" className="fluent-btn-secondary text-xs" disabled={finding} onClick={() => void useServingRelease()}>
              {finding ? "Đang đọc…" : "Dùng bản đang chạy"}
            </button>
          </div>
        </>
      ) : null}
      {error ? <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p> : null}
      <div className="flex gap-2">
        <button type="button" disabled={!valid || busy} onClick={() => void save()} className="fluent-btn-primary">{busy ? "Đang ghi…" : "Ghi nhận"}</button>
        <button type="button" onClick={onCancel} className="fluent-btn-secondary">Hủy</button>
      </div>
    </div>
  );
}
