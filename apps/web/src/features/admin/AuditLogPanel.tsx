"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Download, Search } from "lucide-react";
import { adminApi, auditActionLabel, problemMessage, type AuditEntry, type AuditFilters } from "@/lib/campus-ops-api";
import { DetailList } from "@/components/shared/DetailList";

const VN = "Asia/Ho_Chi_Minh";
const when = (iso: string) => {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString("vi-VN", { timeZone: VN, hour12: false });
};
// The date inputs are local days; the API takes instants. Midnight in Vietnam is 17:00 UTC of the day before.
const dayStart = (day: string) => (day ? `${day}T00:00:00+07:00` : "");
const dayAfter = (day: string) => {
  if (!day) return "";
  const d = new Date(`${day}T00:00:00+07:00`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString();
};

export function AuditLogPanel() {
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [fromDay, setFromDay] = useState("");
  const [toDay, setToDay] = useState("");
  const [filters, setFilters] = useState<AuditFilters>({});
  const [items, setItems] = useState<AuditEntry[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error" | "forbidden">("loading");
  const [message, setMessage] = useState("");
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(async (active: AuditFilters, before?: number) => {
    if (!before) setState("loading");
    try {
      const page = await adminApi.audit(active, before);
      setItems((prev) => (before ? [...prev, ...page.items] : page.items));
      setActions(page.actions);
      setNext(page.next_before_id);
      setState("ready");
    } catch (error) {
      const status = (error as { status?: number })?.status;
      setState(status === 403 ? "forbidden" : "error");
      setMessage(problemMessage(error, "Không tải được nhật ký kiểm toán."));
    }
  }, []);

  useEffect(() => { void load(filters); }, [filters, load]);

  if (state === "forbidden") return null; // the overview panel above already says the page is for administrators

  const apply = (event: React.FormEvent) => {
    event.preventDefault();
    setFilters({ action, actor: actor.trim(), from: dayStart(fromDay), to: dayAfter(toDay) });
  };

  return (
    <section aria-labelledby="audit-heading" className="campus-panel space-y-4" data-testid="audit-log-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="audit-heading" className="text-lg font-semibold text-[var(--text-primary)]">Nhật ký kiểm toán</h2>
          <p className="text-xs text-[var(--text-secondary)]">Mọi thao tác ghi trên hồ sơ, phòng, lịch, mẫu trả lời và tài khoản. Không sửa hay xóa được.</p>
        </div>
        <a href={adminApi.auditCsvHref(filters)} download
          className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[var(--border-color)] px-3 py-2 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--surface-subtle)]">
          <Download className="h-4 w-4" aria-hidden="true" /> Xuất CSV (tối đa 5.000 dòng)
        </a>
      </div>
      <form onSubmit={apply} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5" aria-label="Lọc nhật ký">
        <label className="text-xs font-medium text-[var(--text-secondary)]">Hành động
          <select value={action} onChange={(e) => setAction(e.target.value)} className="campus-input mt-1 w-full">
            <option value="">Tất cả</option>
            {actions.map((a) => <option key={a} value={a}>{auditActionLabel(a)}</option>)}
          </select>
        </label>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Mã người thực hiện
          <input value={actor} onChange={(e) => setActor(e.target.value)} maxLength={80} className="campus-input mt-1 w-full" placeholder="Mã tài khoản" />
        </label>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Từ ngày
          <input type="date" value={fromDay} onChange={(e) => setFromDay(e.target.value)} className="campus-input mt-1 w-full" />
        </label>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Đến ngày
          <input type="date" value={toDay} onChange={(e) => setToDay(e.target.value)} className="campus-input mt-1 w-full" />
        </label>
        <div className="flex items-end">
          <button type="submit" className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 text-sm font-medium text-[var(--color-on-primary)]">
            <Search className="h-4 w-4" aria-hidden="true" /> Lọc
          </button>
        </div>
      </form>
      {state === "loading" && <p role="status" className="text-sm text-[var(--text-secondary)]">Đang tải nhật ký…</p>}
      {state === "error" && <p role="alert" className="text-sm text-[var(--color-danger)]">{message}</p>}
      {state === "ready" && items.length === 0 && <p className="text-sm text-[var(--text-secondary)]">Không có thao tác nào khớp bộ lọc.</p>}
      {items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[var(--border-color)] text-xs text-[var(--text-secondary)]">
                <th scope="col" className="px-3 py-2">Thời gian</th>
                <th scope="col" className="px-3 py-2">Người thực hiện</th>
                <th scope="col" className="px-3 py-2">Hành động</th>
                <th scope="col" className="px-3 py-2">Đối tượng</th>
                <th scope="col" className="px-3 py-2"><span className="sr-only">Chi tiết</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]">
              {items.map((item) => (
                <React.Fragment key={item.id}>
                  <tr>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-[var(--text-secondary)]">{when(item.at)}</td>
                    <td className="px-3 py-2"><button type="button" className="text-left underline-offset-2 hover:underline" title="Lọc theo người này"
                      onClick={() => { setActor(item.actor_id); setFilters((f) => ({ ...f, actor: item.actor_id })); }}><span className="sr-only">Lọc theo </span>{item.actor}</button></td>
                    <td className="px-3 py-2 font-medium">{auditActionLabel(item.action)}</td>
                    <td className="break-all px-3 py-2 text-xs text-[var(--text-secondary)]">{item.resource}</td>
                    <td className="px-3 py-2 text-right">
                      <button type="button" aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? null : item.id)}
                        className="min-h-9 rounded px-2 text-xs underline">{open === item.id ? "Ẩn" : "Chi tiết"}<span className="sr-only"> {auditActionLabel(item.action)}{item.resource && item.resource !== "—" ? ` ${item.resource}` : ""} · {when(item.at)}</span></button>
                    </td>
                  </tr>
                  {open === item.id && (
                    <tr><td colSpan={5} className="bg-[var(--surface-subtle)] px-3 py-2">
                      <DetailList data={{ ma_nguoi_thuc_hien: item.actor_id, ma_doi_tuong: item.resource_id, ...(item.detail || {}) }} />
                    </td></tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {next && (
        <button type="button" onClick={() => void load(filters, next)} className="min-h-11 rounded-lg px-3 text-sm underline">Tải thêm</button>
      )}
    </section>
  );
}
