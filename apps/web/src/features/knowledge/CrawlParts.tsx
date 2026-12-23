"use client";

import React, { useEffect, useRef, useState } from "react";
import { CheckedForm, Field } from "@/components/shared/fields";
import type { CrawlSource } from "./KnowledgeCrawl";

/** Decisions of a crawl run beyond the ones the page has always known. */
export const MORE_DECISIONS: Record<string, { text: string; tone: string }> = {
  NEEDS_PERSON: { text: "Cần thêm bằng tay", tone: "warning" }, DUPLICATE: { text: "Trùng nội dung", tone: "neutral" }, NOT_REACHED: { text: "Chưa đọc tới", tone: "neutral" },
};

export type CrawlSettings = Pick<CrawlSource, "seed_urls" | "include" | "exclude" | "max_depth" | "max_pages" | "interval_hours">;

const lines = (value: FormDataEntryValue | null) => String(value || "").split(/\r?\n/).map(item => item.trim()).filter(Boolean);

/** A first trial run nearly always shows that the addresses or patterns need a change; without this form the source had to be made again. */
export function CrawlSourceSettings({ source, busy, onSave }: { source: CrawlSource; busy: boolean; onSave: (settings: CrawlSettings) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  // The button and the form take each other's place: without this the keyboard focus would fall back to the top of the page.
  const used = useRef(false), button = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (used.current && !open) button.current?.focus(); }, [open]);
  const show = (next: boolean) => { used.current = true; setOpen(next); };
  if (!open) return <button ref={button} type="button" className="campus-text-button" disabled={busy} aria-expanded={false} onClick={() => show(true)}>Sửa cấu hình</button>;

  async function save(data: FormData) {
    const saved = await onSave({ seed_urls: lines(data.get("seed_urls")), include: lines(data.get("include")), exclude: lines(data.get("exclude")),
      max_depth: Number(data.get("max_depth")), max_pages: Number(data.get("max_pages")), interval_hours: Number(data.get("interval_hours")) });
    if (saved) show(false);  // what was typed stays when the server refuses it
  }
  return (
    <div className="campus-entry-form">
      <CheckedForm className="kb-wide" label={`Sửa cấu hình ${source.name}`} submit="Lưu cấu hình" busy={busy} onClose={() => show(false)} onSubmit={data => void save(data)}
        note="Đổi địa chỉ hoặc mẫu lọc thì nguồn trở lại chạy thử, để bạn xem báo cáo trước khi bật lấy tài liệu.">
        <Field label="Địa chỉ bắt đầu" hint="Mỗi dòng một địa chỉ." wide><textarea name="seed_urls" rows={2} required defaultValue={source.seed_urls.join("\n")} /></Field>
        <Field label="Chỉ lấy địa chỉ khớp mẫu" hint="Mỗi dòng một mẫu. Để trống là lấy tất cả."><textarea name="include" rows={2} defaultValue={source.include.join("\n")} /></Field>
        <Field label="Bỏ qua địa chỉ khớp mẫu" hint="Mỗi dòng một mẫu."><textarea name="exclude" rows={2} defaultValue={source.exclude.join("\n")} /></Field>
        <Field label="Đi sâu tối đa (số lần bấm)"><input name="max_depth" type="number" inputMode="numeric" min={0} max={4} required defaultValue={source.max_depth} data-need="Đi sâu tối đa (0 đến 4)" /></Field>
        <Field label="Số trang tối đa mỗi lượt"><input name="max_pages" type="number" inputMode="numeric" min={1} max={1000} required defaultValue={source.max_pages} data-need="Số trang tối đa mỗi lượt (1 đến 1000)" /></Field>
        <Field label="Chạy lại sau mỗi (giờ)" hint="24 giờ là mỗi ngày một lần."><input name="interval_hours" type="number" inputMode="numeric" min={1} max={720} required defaultValue={source.interval_hours} data-need="Chạy lại sau mỗi (1 đến 720 giờ)" /></Field>
      </CheckedForm>
    </div>
  );
}
