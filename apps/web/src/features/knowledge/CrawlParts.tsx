"use client";

import React, { useEffect, useRef, useState } from "react";
import type { CrawlSource } from "./KnowledgeCrawl";

// Parts of the "Nguồn tự động" page that are the same whatever the page around them looks like.

/** Decisions of a crawl run beyond the ones the page has always known. */
export const MORE_DECISIONS = {
  NEEDS_PERSON: "Cần thêm bằng tay", DUPLICATE: "Trùng nội dung", NOT_REACHED: "Chưa đọc tới",
} as const;

export type CrawlSettings = Pick<CrawlSource, "seed_urls" | "include" | "exclude" | "max_depth" | "max_pages" | "interval_hours">;

const lines = (value: FormDataEntryValue | null) => String(value || "").split(/\r?\n/).map(item => item.trim()).filter(Boolean);

/** A first trial run nearly always shows that the addresses or patterns need a change; without this form the source had to be made again. */
export function CrawlSourceSettings({ source, busy, onSave }: { source: CrawlSource; busy: boolean; onSave: (settings: CrawlSettings) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  // The button and the form take each other's place: without this the keyboard focus would fall back to the top of the page.
  const used = useRef(false), button = useRef<HTMLButtonElement>(null), first = useRef<HTMLTextAreaElement>(null);
  const show = (next: boolean) => { used.current = true; setOpen(next); };
  useEffect(() => { if (used.current) (open ? first.current : button.current)?.focus(); }, [open]);
  if (!open) return <button ref={button} type="button" className="fluent-btn-secondary" disabled={busy} aria-expanded={false} onClick={() => show(true)}>Sửa cấu hình</button>;

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const saved = await onSave({ seed_urls: lines(data.get("seed_urls")), include: lines(data.get("include")), exclude: lines(data.get("exclude")),
      max_depth: Number(data.get("max_depth")), max_pages: Number(data.get("max_pages")), interval_hours: Number(data.get("interval_hours")) });
    if (saved) show(false);  // what was typed stays when the server refuses it
  }
  return <form className="grid w-full gap-3 rounded-lg border border-[var(--border-color)] p-3 md:grid-cols-2" aria-label={`Sửa cấu hình ${source.name}`} onSubmit={save}>
    <label className="md:col-span-2">Địa chỉ gốc (mỗi dòng một địa chỉ)<textarea ref={first} name="seed_urls" className="fluent-input w-full" rows={2} required defaultValue={source.seed_urls.join("\n")} /></label>
    <label>Chỉ lấy địa chỉ khớp<textarea name="include" className="fluent-input w-full" rows={2} defaultValue={source.include.join("\n")} /></label>
    <label>Bỏ qua địa chỉ khớp<textarea name="exclude" className="fluent-input w-full" rows={2} defaultValue={source.exclude.join("\n")} /></label>
    <label>Độ sâu tối đa<input name="max_depth" type="number" min={0} max={4} required defaultValue={source.max_depth} className="fluent-input w-full" /></label>
    <label>Số trang tối đa mỗi lượt<input name="max_pages" type="number" min={1} max={1000} required defaultValue={source.max_pages} className="fluent-input w-full" /></label>
    <label>Chạy lại mỗi (giờ)<input name="interval_hours" type="number" min={1} max={720} required defaultValue={source.interval_hours} className="fluent-input w-full" /></label>
    <p className="text-xs md:col-span-2">Đổi địa chỉ hoặc mẫu lọc thì nguồn trở lại chạy thử, để bạn xem báo cáo trước khi bật nạp lại.</p>
    <div className="flex flex-wrap gap-2 md:col-span-2">
      <button type="submit" className="fluent-btn-primary" disabled={busy}>Lưu cấu hình</button>
      <button type="button" className="fluent-btn-secondary" onClick={() => show(false)}>Đóng</button>
    </div>
  </form>;
}
