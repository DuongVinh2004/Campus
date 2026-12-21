"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Lock, LockOpen, Search } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { adminApi, problemMessage, type AdminAccount } from "@/lib/campus-ops-api";

// Names of the UAM roles (services/api/src/campus247/domain/access_matrix.py ROLE_LABELS).
const ROLE_LABEL: Record<string, string> = {
  STUDENT: "Sinh viên", LECTURER: "Giảng viên", SUPPORT_OFFICER: "Cán bộ", KNOWLEDGE_CONTRIBUTOR: "Cộng tác viên tri thức",
  KNOWLEDGE_ADMIN: "Quản trị tri thức", SYSTEM_ADMIN: "Quản trị hệ thống",
  TRAINING_OFFICER: "Chuyên viên Phòng Quản lý đào tạo", ACADEMIC_BOARD: "Ban giám hiệu", DEPARTMENT_HEAD: "Trưởng bộ môn",
};

export function AccountsPanel() {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [query, setQuery] = useState({ q: "", role: "" });
  const [items, setItems] = useState<AdminAccount[]>([]);
  const [roles, setRoles] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [note, setNote] = useState("");
  const [state, setState] = useState<"loading" | "ready" | "error" | "hidden">("loading");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<AdminAccount | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      const page = await adminApi.accounts(query.q, query.role);
      setItems(page.items); setRoles(page.roles); setTotal(page.total); setNote(page.note); setState("ready");
    } catch (error) {
      const status = (error as { status?: number })?.status;
      if (status === 403 || status === 503 || status === 404) { setState("hidden"); return; }
      setState("error"); setMessage(problemMessage(error, "Không tải được danh sách tài khoản."));
    }
  }, [query]);

  useEffect(() => { void load(); }, [load]);
  if (state === "hidden") return null;

  const confirm = async () => {
    if (!pending) return;
    setBusy(true);
    try {
      const locking = !pending.locked;
      await adminApi.setLock(pending.subject_id, locking, reason.trim());
      setNotice(`${locking ? "Đã khóa" : "Đã mở khóa"} tài khoản ${pending.display_name}.`);
      setPending(null); setReason("");
      await load();
    } catch (error) {
      setMessage(problemMessage(error, "Không thực hiện được."));
    } finally {
      setBusy(false);
    }
  };

  const locking = pending ? !pending.locked : false;
  return (
    <section aria-labelledby="accounts-heading" className="campus-panel space-y-4" data-testid="accounts-panel">
      <div>
        <h2 id="accounts-heading" className="text-lg font-semibold text-[var(--text-primary)]">Tài khoản</h2>
        <p className="text-xs text-[var(--text-secondary)]">{note}</p>
      </div>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); setQuery({ q: q.trim(), role }); }} aria-label="Tìm tài khoản">
        <label className="text-xs font-medium text-[var(--text-secondary)]">Tên, mã hoặc tên đăng nhập
          <input value={q} onChange={(e) => setQ(e.target.value)} maxLength={80} className="campus-input mt-1 block w-64" />
        </label>
        <label className="text-xs font-medium text-[var(--text-secondary)]">Vai trò
          <select value={role} onChange={(e) => setRole(e.target.value)} className="campus-input mt-1 block">
            <option value="">Tất cả</option>
            {roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r] ?? r}</option>)}
          </select>
        </label>
        <button type="submit" className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 text-sm font-medium text-[var(--color-on-primary)]">
          <Search className="h-4 w-4" aria-hidden="true" /> Tìm
        </button>
      </form>
      {notice && <p role="status" className="text-sm text-[var(--color-status-success)]">{notice}</p>}
      {state === "error" && <p role="alert" className="text-sm text-[var(--color-danger)]">{message}</p>}
      {state === "loading" && <p role="status" className="text-sm text-[var(--text-secondary)]">Đang tải…</p>}
      {state === "ready" && (
        <>
          <p className="text-xs text-[var(--text-secondary)]">{items.length < total ? `Hiện ${items.length}/${total} tài khoản` : `${total} tài khoản`}</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[var(--border-color)] text-xs text-[var(--text-secondary)]">
                  <th scope="col" className="px-3 py-2">Họ tên</th>
                  <th scope="col" className="px-3 py-2">Vai trò</th>
                  <th scope="col" className="px-3 py-2">Mã</th>
                  <th scope="col" className="px-3 py-2">Tên đăng nhập</th>
                  <th scope="col" className="px-3 py-2">Trạng thái</th>
                  <th scope="col" className="px-3 py-2"><span className="sr-only">Thao tác</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]">
                {items.map((a) => (
                  <tr key={a.subject_id}>
                    <td className="px-3 py-2 font-medium">{a.display_name}</td>
                    <td className="px-3 py-2">{a.roles.map((r) => ROLE_LABEL[r] ?? r).join(", ")}</td>
                    <td className="px-3 py-2 text-xs">{a.code || "—"}{a.class_code ? ` · ${a.class_code}` : ""}</td>
                    <td className="px-3 py-2 text-xs">{a.username || "—"}</td>
                    <td className="px-3 py-2">
                      {a.locked
                        ? <span className="text-[var(--color-danger)]" title={a.lock_reason ?? ""}>Đã khóa</span>
                        : <span className="text-[var(--text-secondary)]">Đang hoạt động</span>}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {a.lockable && (
                        <button type="button" onClick={() => { setPending(a); setReason(""); setMessage(""); }}
                          className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-[var(--border-color)] px-2 text-xs">
                          {a.locked ? <LockOpen className="h-3.5 w-3.5" aria-hidden="true" /> : <Lock className="h-3.5 w-3.5" aria-hidden="true" />}
                          {a.locked ? "Mở khóa" : "Khóa"}<span className="sr-only"> {a.display_name}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {pending && (
        <AccessibleDialog open onClose={() => setPending(null)} labelledBy="lock-title" describedBy="lock-desc"
          className="relative w-full max-w-md rounded-xl border border-[var(--border-color)] bg-[var(--surface-card)] p-6 text-[var(--text-primary)] shadow-lg">
          <h3 id="lock-title" className="text-lg font-semibold">{locking ? "Khóa tài khoản?" : "Mở khóa tài khoản?"}</h3>
          <p id="lock-desc" className="mt-2 text-sm text-[var(--text-secondary)]">
            {locking
              ? `${pending.display_name} sẽ bị đăng xuất ngay và không đăng nhập được cho đến khi mở khóa. Dữ liệu của tài khoản được giữ nguyên.`
              : `${pending.display_name} sẽ đăng nhập lại được.`}
          </p>
          {locking && (
            <label className="mt-4 block text-sm font-medium">Lý do (bắt buộc, được ghi vào nhật ký)
              <textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} rows={3} className="campus-input mt-1 w-full" />
            </label>
          )}
          {message && <p role="alert" className="mt-2 text-sm text-[var(--color-danger)]">{message}</p>}
          <div className="mt-6 flex justify-end gap-3">
            <button type="button" className="fluent-btn-secondary" onClick={() => setPending(null)}>Hủy</button>
            <button type="button" disabled={busy || (locking && reason.trim().length < 5)} onClick={() => void confirm()}
              className={locking ? "btn-danger rounded-lg px-4 py-2 text-sm font-medium" : "fluent-btn-primary"}>
              {locking ? "Khóa tài khoản" : "Mở khóa"}
            </button>
          </div>
        </AccessibleDialog>
      )}
    </section>
  );
}
