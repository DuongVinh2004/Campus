"use client";

import React, { useRef, useState } from "react";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field, FilePick } from "@/components/shared/fields";
import type { Source } from "./platform-model";

export type UploadDraft = { title: string; owner_unit: string; canonical_uri: string; effective_from: string; source_id: string };
const EMPTY: UploadDraft = { title: "", owner_unit: "", canonical_uri: "", effective_from: "", source_id: "" };
export const MAX_UPLOAD = 50 * 1024 * 1024;

/** A file with everything known about it. The request key stays the same until a field changes, so sending again cannot store it twice. */
export function UploadForm({ sources, busy, onUpload }: {
  sources: Source[]; busy: boolean; onUpload: (draft: UploadDraft, file: File, key: string) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState(EMPTY);
  const [file, setFile] = useState<File | null>(null);
  const key = useRef<string | null>(null);
  const set = (name: keyof UploadDraft) => (event: { target: { value: string } }) => setDraft(old => ({ ...old, [name]: event.target.value }));

  async function send() {
    if (!file) return;
    key.current ||= crypto.randomUUID();
    if (!await onUpload(draft, file, key.current)) return;
    key.current = null; setDraft(EMPTY); setFile(null);
  }

  return (
    <CheckedForm className="kb-wide" label="Tải tệp kèm đủ thông tin" submit={busy ? "Đang gửi…" : "Gửi tài liệu"} busy={busy} onEdit={() => { key.current = null; }} onSubmit={() => void send()}
      note="Tài liệu áp dụng cho sinh viên toàn trường. Chưa rõ ngày hiệu lực thì vẫn gửi được, nhưng chưa phát hành được.">
      <Field label="Tên tài liệu"><input value={draft.title} onChange={set("title")} required data-min={3} maxLength={300} data-need="Tên tài liệu (ít nhất 3 ký tự)" /></Field>
      <Field label="Đơn vị ban hành"><input value={draft.owner_unit} onChange={set("owner_unit")} required data-min={2} maxLength={160} /></Field>
      <Field label="Địa chỉ trang gốc"><input type="url" value={draft.canonical_uri} onChange={set("canonical_uri")} required pattern="https://.*" placeholder="https://…huce.edu.vn/…" data-need="Địa chỉ trang gốc (bắt đầu bằng https://)" /></Field>
      <Field label="Bắt đầu hiệu lực"><DateInput type="datetime-local" value={draft.effective_from} onChange={set("effective_from")} /></Field>
      <Field label="Đây là"><select value={draft.source_id} onChange={set("source_id")}>
        <option value="">Tài liệu mới</option>{sources.map(s => <option key={s.id} value={s.id}>Bản mới của: {s.title}</option>)}</select></Field>
      <FilePick label="Tệp PDF hoặc TXT" name="file" accept=".pdf,.txt" hint="Tối đa 50 MB. Tệp chữ dùng bảng mã UTF-8." required file={file} onFile={setFile} />
    </CheckedForm>
  );
}
