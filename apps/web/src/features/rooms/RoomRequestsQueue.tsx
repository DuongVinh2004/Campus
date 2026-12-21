"use client";

// Teaching-room requests waiting for approval (UAM room.approve: SUPPORT_OFFICER, SYSTEM_ADMIN). When the app shell
// knows the roles, the list is only requested for those roles; without a shell the API decides (403 renders nothing). Nobody approves their own request (the API says
// so per row with can_decide), and a rejection needs a reason that the requester is shown.
import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { ApiClientError } from "../../lib/api/client";
import { roomsApi, type RoomRequest } from "../../lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { useConfirm } from "@/components/shared/ConfirmProvider";

const APPROVER_ROLES = ["SUPPORT_OFFICER", "SYSTEM_ADMIN"] as const;

function when(iso: string): string {
  return new Date(iso).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit",
                                                day: "2-digit", month: "2-digit", year: "numeric" });
}

// onSettled: called once the queue's place on the page is known (not an approver, or the first list loaded), so a page
// can hold what sits below it until then instead of letting the queue push it down (audit N7).
export function RoomRequestsQueue({ onDecided, onSettled }: { onDecided?: () => void; onSettled?: () => void }) {
  const t = useT();
  const actor = useShellActor();
  const mayApprove = shellAllows(actor, APPROVER_ROLES);
  const [items, setItems] = useState<RoomRequest[] | null>(null);
  const [allowed, setAllowed] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      setItems((await roomsApi.requests("PENDING")).items);
    } catch (err) {
      if (err instanceof ApiClientError && (err.status === 403 || err.status === 401)) setAllowed(false);
      else setError(err instanceof ApiClientError ? err.message : String(err));
    }
  }, []);

  // Shell still loading the roles: wait. Shell says the person may not approve: do not ask the API at all.
  const waiting = actor !== null && mayApprove === undefined;
  useEffect(() => { if (!waiting && mayApprove !== false) void load(); }, [load, waiting, mayApprove]);
  const settled = mayApprove === false || !allowed || items !== null || error !== null;
  useEffect(() => { if (settled) onSettled?.(); }, [settled, onSettled]);

  const decide = async (r: RoomRequest, decision: "APPROVE" | "REJECT") => {
    const id = r.id;
    const ok = await confirm({
      title: decision === "APPROVE" ? "Duyệt yêu cầu mượn phòng?" : "Từ chối yêu cầu mượn phòng?",
      description: decision === "APPROVE"
        ? "Phòng sẽ được giữ cho người yêu cầu và họ nhận được thông báo."
        : "Người yêu cầu sẽ thấy lý do từ chối trong thông báo.",
      details: [
        { label: "Mã", value: r.code },
        { label: "Phòng", value: `${r.room_name} (${r.room_code})` },
        { label: "Thời gian", value: `${when(r.starts_at)}–${when(r.ends_at).slice(0, 5)}` },
        { label: "Người yêu cầu", value: r.owner_display ?? "" },
        ...(decision === "REJECT" ? [{ label: "Lý do", value: reason.trim() }] : []),
      ],
      confirmLabel: decision === "APPROVE" ? "Duyệt" : "Từ chối",
      destructive: decision === "REJECT",
    });
    if (!ok) return;
    setBusyId(id);
    setError(null);
    try {
      await roomsApi.decide(id, decision, decision === "REJECT" ? reason : "");
      setRejecting(null);
      setReason("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      await load();
      onDecided?.();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  if (!allowed || mayApprove === false || waiting) return null;
  return (
    <section className="campus-panel space-y-3" aria-labelledby="room-requests-title" data-testid="room-requests">
      <div>
        <h2 id="room-requests-title" className="text-base font-semibold text-[var(--text-primary)]">{t("rooms4.11")}</h2>
        <p className="text-xs text-[var(--text-secondary)]">{t("rooms4.12")}</p>
      </div>
      {error && <div role="alert" className="campus-alert text-xs" data-tone="danger">{error}</div>}
      {items === null && !error && <p className="text-sm text-[var(--text-secondary)]">{t("rooms4.21")}</p>}
      {items !== null && items.length === 0 && <p className="text-sm text-[var(--text-secondary)]">{t("rooms4.13")}</p>}
      {items !== null && items.length > 0 && (
        <ul className="divide-y divide-[var(--border-color)]">
          {items.map((r) => (
            <li key={r.id} className="space-y-2 py-3" data-testid={`room-request-${r.code}`}>
              <div className="min-w-0 space-y-0.5 text-xs">
                <p className="text-sm font-semibold text-[var(--text-primary)]">
                  {r.room_name} ({r.room_code}) · {when(r.starts_at)}–{when(r.ends_at).slice(0, 5)}
                </p>
                <p className="text-[var(--text-secondary)]">{t("rooms4.14", { name: r.owner_display ?? "" })} · {r.code}</p>
                <p className="italic text-[var(--text-secondary)] break-words">{t("rooms3.11", { purpose: r.purpose, n: r.attendees })}</p>
                {(r.conflicts?.length ?? 0) > 0 && (
                  <p className="text-[var(--color-danger)]">{t("rooms4.19", { items: r.conflicts!.map((c) => c.label).join("; ") })}</p>
                )}
              </div>
              {r.can_decide === false ? (
                <p className="text-xs text-[var(--text-secondary)]">{t("rooms4.20")}</p>
              ) : rejecting === r.id ? (
                <div className="flex flex-col gap-2 sm:flex-row">
                  <label className="sr-only" htmlFor={`reject-${r.id}`}>{t("rooms4.17")}</label>
                  <input id={`reject-${r.id}`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300}
                         placeholder={t("rooms4.17")} className="campus-input min-h-[40px] flex-1 text-sm" />
                  <button type="button" disabled={busyId === r.id || reason.trim().length < 3} onClick={() => void decide(r, "REJECT")}
                          className="min-h-[40px] rounded-lg bg-[var(--color-danger)] px-3 text-xs font-semibold text-[var(--color-on-primary)] disabled:opacity-50">
                    {t("rooms4.18")}
                  </button>
                  <button type="button" onClick={() => { setRejecting(null); setReason(""); }} className="fluent-btn-secondary text-xs">
                    {t("rooms4.22")}
                  </button>
                </div>
              ) : (
                <div className="flex gap-2">
                  <button type="button" disabled={busyId === r.id || (r.conflicts?.length ?? 0) > 0} onClick={() => void decide(r, "APPROVE")}
                          data-testid={`room-request-approve-${r.code}`}
                          className="inline-flex min-h-[40px] items-center gap-1 rounded-lg bg-[var(--color-primary)] px-3 text-xs font-semibold text-[var(--color-on-primary)] disabled:opacity-50">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />{t("rooms4.15")}
                  </button>
                  <button type="button" disabled={busyId === r.id} onClick={() => setRejecting(r.id)}
                          className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-[var(--color-danger-border)] bg-[var(--color-danger-subtle)] px-3 text-xs font-semibold text-[var(--color-danger)]">
                    <XCircle className="h-3.5 w-3.5" aria-hidden="true" />{t("rooms4.16")}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
