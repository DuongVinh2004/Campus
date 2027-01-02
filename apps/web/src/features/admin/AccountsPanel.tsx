"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Search, Users } from "lucide-react";
import { PersonMark } from "@/components/brand/PersonMark";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { adminApi, problemMessage, type AdminAccount } from "@/lib/campus-ops-api";
import { ROLE_LABEL } from "@/lib/role-labels";
import { useFeature } from "@/lib/features";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { AccountDialog, AddAccounts, type AccountWork } from "./AccountEditor";
import { SignInLog } from "./SignInLog";


export function AccountsPanel({ onShowLog }: { onShowLog?: (subjectId: string, name: string) => void }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [items, setItems] = useState<AdminAccount[] | null>(null);
  const [roles, setRoles] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [note, setNote] = useState("");
  const [failure, setFailure] = useState<{ kind: "none" | "error"; text: string } | null>(null);
  const [pending, setPending] = useState<AdminAccount | null>(null);
  const [notice, setNotice] = useState("");
  const [work, setWork] = useState<AccountWork | null>(null);
  // UAM account.manage: only the system administrator; the other administrator sees the list.
  const manages = useFeature("account.management") && shellAllows(useShellActor(), ["SYSTEM_ADMIN"]) !== false;
  const latest = useRef(0);
  // Any account brings the roles and departments to choose from: one seen earlier serves while a search finds nobody.
  const [anyone, setAnyone] = useState("");

  const load = useCallback(async () => {
    const request = ++latest.current;
    try {
      const page = await adminApi.accounts(query, role);
      if (request !== latest.current) return;
      if (page.items[0]) setAnyone(page.items[0].subject_id);
      setItems(page.items); setRoles(page.roles); setTotal(page.total); setNote(page.note); setFailure(null);
    } catch (error) {
      if (request !== latest.current) return;
      const { status, code } = (error ?? {}) as { status?: number; code?: string };
      if (status === 403 || status === 404 || code === "ACCOUNTS_UNAVAILABLE") setFailure({ kind: "none", text: status === 403 ? "Tài khoản của bạn không xem được danh sách này." : "Máy chủ này chưa nối với danh bạ tài khoản." });
      else setFailure({ kind: "error", text: problemMessage(error, "Không tải được danh sách tài khoản.") });
    }
  }, [query, role]);

  useEffect(() => { const timer = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(timer); }, [q]);
  useEffect(() => { void load(); }, [load]);

  if (failure && !items) {
    return (
      <div role={failure.kind === "error" ? "alert" : "status"} className="campus-panel campus-empty-state" data-tone={failure.kind === "error" ? "danger" : undefined} data-testid="accounts-panel">
        {failure.kind === "error" ? <AlertTriangle aria-hidden="true" /> : <Users aria-hidden="true" />}
        <h2>{failure.kind === "error" ? "Chưa tải được tài khoản" : "Chưa có danh sách tài khoản"}</h2>
        <p>{failure.text}</p>
        {failure.kind === "error" && <button type="button" className="fluent-btn-secondary" onClick={() => void load()}>Thử lại</button>}
      </div>
    );
  }

  return (
    <section aria-label="Tài khoản" className="adm" data-testid="accounts-panel">
      {note && <p className="campus-data-note">{note}</p>}
      <div className="adm-filters">
        <div className="campus-field">
          <label htmlFor="account-q">Tìm tài khoản</label>
          <span className="desk-search"><Search size={18} aria-hidden="true" /><input id="account-q" type="search" value={q} onChange={(event) => setQ(event.target.value)} maxLength={80} placeholder="Tên, mã hoặc tên đăng nhập" /></span>
        </div>
        <div className="campus-field">
          <label htmlFor="account-role">Vai trò</label>
          <select id="account-role" value={role} onChange={(event) => setRole(event.target.value)}>
            <option value="">Tất cả</option>
            {roles.map((key) => <option key={key} value={key}>{ROLE_LABEL[key] ?? key}</option>)}
          </select>
        </div>
        {manages && anyone && <AddAccounts onWork={setWork} />}
      </div>
      {notice && <p role="status" className="case-ok"><CheckCircle2 size={18} aria-hidden="true" />{notice}</p>}
      {failure && <p role="alert" className="campus-field-error">{failure.text}</p>}
      <div className="campus-panel adm-accounts">
        {!items ? (
          <div role="status"><span className="sr-only">Đang tải tài khoản…</span>{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</div>
        ) : items.length === 0 ? <p className="case-none">{query || role ? "Không có tài khoản nào khớp." : "Chưa có tài khoản nào."}</p> : (
          <>
            <table className="campus-table adm-table">
              <caption>{items.length < total ? `${items.length} tài khoản đầu trong ${total}. Tìm theo tên để thấy tài khoản khác.` : `${total} tài khoản`}</caption>
              <thead><tr><th scope="col">Họ tên</th><th scope="col">Vai trò</th><th scope="col">Mã và lớp</th><th scope="col">Tên đăng nhập</th><th scope="col"><span className="sr-only">Thao tác</span></th></tr></thead>
              <tbody>
                {items.map((account) => (
                  <tr key={account.subject_id}>
                    <th scope="row"><span className="person"><PersonMark name={account.display_name} /><span>{account.display_name}{account.locked && <span className="campus-pill" data-tone="danger">Đã khóa</span>}{account.locked && account.lock_reason && <small>Lý do: {account.lock_reason}</small>}</span></span></th>
                    <td>{account.roles.map((key) => ROLE_LABEL[key] ?? key).join(", ")}</td>
                    <td>{[account.code, account.class_code].filter(Boolean).join(", ")}</td>
                    <td>{account.username}</td>
                    <td>
                      <div>
                        {manages && <button type="button" className="campus-text-button" onClick={() => { setWork({ kind: "open", subjectId: account.subject_id, name: account.display_name }); setNotice(""); }}>Sửa<span className="sr-only"> tài khoản {account.display_name}</span></button>}
                        {onShowLog && <button type="button" className="campus-text-button" onClick={() => onShowLog(account.subject_id, account.display_name)}>Nhật ký<span className="sr-only"> của {account.display_name}</span></button>}
                        {account.lockable && <button type="button" className="campus-text-button" data-tone={account.locked ? undefined : "danger"} onClick={() => { setPending(account); setNotice(""); }}>{account.locked ? "Mở khóa" : "Khóa"}<span className="sr-only"> {account.display_name}</span></button>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
      <SignInLog />
      {work && <AccountDialog key={work.kind === "open" ? work.subjectId : work.kind} work={work} anyone={anyone} onClose={() => setWork(null)} onDone={() => void load()} />}
      {pending && <LockDialog key={pending.subject_id} account={pending} onClose={() => setPending(null)} onDone={async (text) => { setPending(null); setNotice(text); await load(); }} />}
    </section>
  );
}

function LockDialog({ account, onClose, onDone }: { account: AdminAccount; onClose: () => void; onDone: (text: string) => Promise<void> }) {
  const locking = !account.locked;
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (locking && reason.trim().length < 5) { setError("Ghi lý do khóa (ít nhất 5 ký tự)."); return; }
    try {
      setBusy(true);
      setError("");
      await adminApi.setLock(account.subject_id, locking, reason.trim());
      await onDone(`${locking ? "Đã khóa" : "Đã mở khóa"} tài khoản ${account.display_name}.`);
    } catch (err) {
      setError(problemMessage(err, "Không thực hiện được."));
      setBusy(false);
    }
  };
  return (
    <AccessibleDialog closeOnBackdrop={false} open onClose={onClose} preventClose={busy} labelledBy="lock-title" describedBy="lock-desc" className="campus-sheet">
      <form onSubmit={(event) => void submit(event)} noValidate>
        <div className="campus-sheet-head"><h2 id="lock-title">{locking ? "Khóa tài khoản này?" : "Mở khóa tài khoản này?"}</h2></div>
        <p id="lock-desc" className="campus-sheet-lead">
          <strong>{account.display_name}</strong> {locking ? "sẽ bị đăng xuất ngay và không đăng nhập được cho đến khi mở khóa. Dữ liệu của tài khoản được giữ nguyên." : "sẽ đăng nhập lại được."}
        </p>
        {locking && (
          <div className="campus-field">
            <label htmlFor="lock-reason">Lý do khóa</label>
            <textarea id="lock-reason" data-autofocus value={reason} onChange={(event) => { setReason(event.target.value); setError(""); }} maxLength={300} rows={3} aria-invalid={Boolean(error) || undefined} />
            <small>Lý do được ghi vào nhật ký.</small>
          </div>
        )}
        {error && <p role="alert" className="campus-field-error">{error}</p>}
        <div className="campus-sheet-foot">
          <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={onClose}>Quay lại</button>
          <button type="submit" className={locking ? "btn-danger" : "fluent-btn-primary"} disabled={busy}>{busy ? "Đang lưu…" : locking ? "Khóa tài khoản" : "Mở khóa"}</button>
        </div>
      </form>
    </AccessibleDialog>
  );
}
