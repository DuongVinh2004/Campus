"use client";

import React, { useState } from "react";
import { CheckedForm, Field } from "@/components/shared/fields";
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
  const [action, setAction] = useState<GapAction>(defaultAction);
  const [note, setNote] = useState("");
  const [release, setRelease] = useState("");
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true); setError(null);
    try {
      await onSave({ action, note: note.trim(), release_ref: action === "RESOLVED" ? release.trim() : "" });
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
      setError("Không đọc được bản phát hành đang chạy. Hãy nhập mã.");
    } finally {
      setFinding(false);
    }
  }

  return (
    <div className="campus-entry-form" data-testid="gap-decision-form">
      <CheckedForm label="Ghi nhận xử lý" submit={busy ? "Đang ghi…" : "Ghi nhận"} busy={busy} onClose={onCancel} onSubmit={() => void save()}>
        <Field label="Quyết định"><select value={action} onChange={event => setAction(event.target.value as GapAction)}>
          {ACTIONS.map(value => <option key={value} value={value}>{ACTION_LABEL[value]}</option>)}</select></Field>
        {action === "RESOLVED" && (
          <div className="kb-release-pick">
            <Field label="Bản phát hành đã trả lời được"><input value={release} required onChange={event => setRelease(event.target.value)} maxLength={100} placeholder="Mã bản phát hành" /></Field>
            <button type="button" className="campus-text-button" disabled={finding} onClick={() => void useServingRelease()}>{finding ? "Đang đọc…" : "Dùng bản đang chạy"}</button>
          </div>
        )}
        <Field label="Ghi chú" wide hint="Chỉ quản trị tri thức đọc được. Người báo chỉ thấy quyết định."><textarea value={note} required data-min={1} onChange={event => setNote(event.target.value)} rows={2} maxLength={500} /></Field>
      </CheckedForm>
      {error && <p role="alert" className="campus-alert" data-tone="danger">{error}</p>}
    </div>
  );
}
