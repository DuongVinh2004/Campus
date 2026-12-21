"use client";

import { useT, type MessageKey } from "@/lib/i18n";
import { useCallback, useEffect, useState } from "react";
import { fieldLabel } from "@/lib/ticket-labels";
import {
  AlertCircle,
  Ban,
  CheckCircle2,
  Clock,
  FileText,
  Paperclip,
  Send,
  Star,
  XCircle,
} from "lucide-react";
import {
  ATTACHMENT_ACCEPT,
  ATTACHMENT_MAX_BYTES,
  attachmentHref,
  problemMessage,
  ticketsApi,
  uploadTicketAttachment,
  type Ticket,
  type TicketDetail,
  type TicketStatus,
} from "@/lib/campus-ops-api";
import { useConfirm } from "@/components/shared/ConfirmProvider";

interface SubmittedTicketsProps {
  initialId?: string | null;
  refreshToken?: number;
  headingLevel?: 1 | 2;
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

const STATUS_KEY: Record<string, MessageKey> = {
  SUBMITTED: "ticket.status.SUBMITTED",
  IN_REVIEW: "ticket.status.IN_REVIEW",
  NEED_INFO: "ticket.status.NEED_INFO",
  RESOLVED: "ticket.status.RESOLVED",
  REJECTED: "ticket.status.REJECTED",
  CANCELLED: "ticket.status.CANCELLED",
};

function StatusBadge({ status }: { status: TicketStatus }) {
  const t = useT();
  const label = STATUS_KEY[status] ? t(STATUS_KEY[status]) : status;

  let icon = <Send className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
  let tone: "info" | "warning" | "success" | "danger" | "neutral" = "info";
  if (status === "IN_REVIEW") {
    icon = <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    tone = "info";
  } else if (status === "NEED_INFO") {
    icon = <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    tone = "warning";
  } else if (status === "RESOLVED") {
    icon = <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    tone = "success";
  } else if (status === "REJECTED") {
    icon = <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    tone = "danger";
  } else if (status === "CANCELLED") {
    icon = <Ban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />;
    tone = "neutral";
  }

  return (
    <span className="campus-pill" data-tone={tone}>
      {icon}
      <span>{label}</span>
    </span>
  );
}

export function SubmittedTickets({
  initialId = null,
  refreshToken = 0,
  headingLevel = 1,
}: SubmittedTicketsProps) {
  const t = useT();
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(initialId ?? null);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [replyText, setReplyText] = useState("");
  const [replySubmitting, setReplySubmitting] = useState(false);
  const [replyError, setReplyError] = useState<string | null>(null);

  const [cancelOpen, setCancelOpen] = useState(false);
  const confirm = useConfirm();
  const [cancelReason, setCancelReason] = useState("");
  const [cancelSubmitting, setCancelSubmitting] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const [reopenText, setReopenText] = useState("");
  const [reopenSubmitting, setReopenSubmitting] = useState(false);
  const [reopenError, setReopenError] = useState<string | null>(null);

  const [uploading, setUploading] = useState(false);
  const [fileMessage, setFileMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [nudgeBusy, setNudgeBusy] = useState(false);
  const [nudgeMessage, setNudgeMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [score, setScore] = useState(0);
  const [ratingComment, setRatingComment] = useState("");
  const [ratingBusy, setRatingBusy] = useState(false);
  const [ratingError, setRatingError] = useState<string | null>(null);

  const fetchTickets = useCallback(async () => {
    try {
      setListError(null);
      const res = await ticketsApi.mine();
      setTickets(res.items || []);
    } catch (err) {
      setListError(problemMessage(err));
    } finally {
      setLoadingList(false);
    }
  }, []);

  const fetchDetail = useCallback(async (id: string) => {
    try {
      setLoadingDetail(true);
      setDetailError(null);
      const data = await ticketsApi.detail(id);
      setDetail(data);
    } catch (err) {
      setDetailError(problemMessage(err));
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    fetchTickets();
    const interval = setInterval(fetchTickets, 30000);
    return () => clearInterval(interval);
  }, [fetchTickets, refreshToken]);

  useEffect(() => {
    if (initialId) {
      setSelectedId(initialId);
    }
  }, [initialId]);

  useEffect(() => {
    if (selectedId) {
      fetchDetail(selectedId);
      setCancelOpen(false);
      setReplyText("");
      setReplyError(null);
      setCancelError(null);
      setReopenText("");
      setReopenError(null);
      setFileMessage(null);
      setNudgeMessage(null);
      setScore(0);
      setRatingComment("");
      setRatingError(null);
    } else {
      setDetail(null);
    }
  }, [selectedId, fetchDetail]);

  const handleReplySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !replyText.trim() || replyText.length > 2000) return;
    if (!(await confirm({ title: "Gửi phản hồi?", description: "Cán bộ xử lý sẽ nhận được nội dung này.",
      details: [{ label: "Hồ sơ", value: `${detail.code} · ${detail.title}` }], confirmLabel: "Gửi" }))) return;

    try {
      setReplySubmitting(true);
      setReplyError(null);
      const updated = await ticketsApi.reply(detail.id, replyText.trim());
      setDetail(updated);
      setReplyText("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      fetchTickets();
    } catch (err) {
      setReplyError(problemMessage(err));
    } finally {
      setReplySubmitting(false);
    }
  };

  const handleCancelSubmit = async () => {
    if (!detail) return;
    if (!(await confirm({ title: "Hủy hồ sơ?", description: "Hồ sơ sẽ dừng xử lý. Muốn làm lại bạn phải gửi hồ sơ mới.",
      details: [{ label: "Hồ sơ", value: `${detail.code} · ${detail.title}` }, ...(cancelReason.trim() ? [{ label: "Lý do", value: cancelReason.trim() }] : [])],
      confirmLabel: "Hủy hồ sơ", cancelLabel: "Giữ hồ sơ", destructive: true }))) return;

    try {
      setCancelSubmitting(true);
      setCancelError(null);
      const updated = await ticketsApi.cancel(detail.id, cancelReason.trim());
      setDetail(updated);
      setCancelOpen(false);
      setCancelReason("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      fetchTickets();
    } catch (err) {
      setCancelError(problemMessage(err));
    } finally {
      setCancelSubmitting(false);
    }
  };

  const handleReopenSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || reopenText.trim().length < 5) return;
    if (!(await confirm({ title: "Mở lại hồ sơ?", description: "Hồ sơ sẽ quay lại hàng đợi của cán bộ cùng lý do bạn ghi.",
      details: [{ label: "Hồ sơ", value: `${detail.code} · ${detail.title}` }], confirmLabel: "Mở lại" }))) return;
    try {
      setReopenSubmitting(true);
      setReopenError(null);
      const updated = await ticketsApi.reopen(detail.id, reopenText.trim());
      setDetail(updated);
      setReopenText("");
      window.dispatchEvent(new Event("campus:notifications-changed"));
      fetchTickets();
    } catch (err) {
      setReopenError(problemMessage(err));
    } finally {
      setReopenSubmitting(false);
    }
  };

  const handleFile = async (file?: File) => {
    if (!detail || !file) return;
    if (file.size > ATTACHMENT_MAX_BYTES) {
      setFileMessage({ ok: false, text: t("stx.50") });
      return;
    }
    try {
      setUploading(true);
      setFileMessage(null);
      await uploadTicketAttachment(detail.id, file);
      setFileMessage({ ok: true, text: t("stx.51", { name: file.name }) });
      await fetchDetail(detail.id);
      fetchTickets();
    } catch (err) {
      setFileMessage({ ok: false, text: err instanceof Error ? err.message : problemMessage(err) });
    } finally {
      setUploading(false);
    }
  };

  const handleNudge = async () => {
    if (!detail) return;
    try {
      setNudgeBusy(true);
      setNudgeMessage(null);
      setDetail(await ticketsApi.nudge(detail.id));
      setNudgeMessage({ ok: true, text: t("stx.54") });
      fetchTickets();
    } catch (err) {
      setNudgeMessage({ ok: false, text: problemMessage(err) });
    } finally {
      setNudgeBusy(false);
    }
  };

  const handleRate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || score < 1) return;
    try {
      setRatingBusy(true);
      setRatingError(null);
      setDetail(await ticketsApi.rate(detail.id, score, ratingComment.trim()));
    } catch (err) {
      setRatingError(problemMessage(err));
    } finally {
      setRatingBusy(false);
    }
  };

  const isOpen = (status: TicketStatus) => status !== "RESOLVED" && status !== "REJECTED" && status !== "CANCELLED";

  return (
    <div className="campus-page min-w-0 space-y-6">
      <header className="campus-page-heading">
        <div data-eyebrow={t("stx.1")}>
          {headingLevel === 2 ? (
            <h2 className="text-xl font-bold tracking-tight text-[var(--text-primary)]">{t("stx.2")}</h2>
          ) : (
            <h1 className="text-2xl font-semibold">{t("stx.2")}</h1>
          )}
          <p>{t("stx.3")}</p>
        </div>
      </header>

      <section className="campus-panel border-[var(--border-color)] bg-[var(--surface-subtle)] p-4 text-sm text-[var(--text-secondary)]">
        {t("stx.4")}
      </section>

      {loadingList && (
        <div
          role="status"
          className="campus-panel p-8 text-center text-sm text-[var(--text-secondary)]"
        >
          {t("stx.5")}
        </div>
      )}

      {!loadingList && listError && (
        <div role="alert" className="campus-panel p-6 text-center">
          <p className="text-sm text-[var(--color-danger)] mb-3">{listError}</p>
          <button
            type="button"
            onClick={fetchTickets}
            className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
          >
            {t("stx.6")}
          </button>
        </div>
      )}

      {!loadingList && !listError && tickets.length === 0 && (
        <div className="campus-empty-state">
          <FileText className="h-10 w-10 text-[var(--color-primary)]" aria-hidden="true" />
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            {t("stx.7")}
          </h2>
          <p>{t("stx.8")}</p>
        </div>
      )}

      {!loadingList && !listError && tickets.length > 0 && (
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
          {/* Ticket list */}
          <section
            data-testid="submitted-tickets"
            className="space-y-3 lg:col-span-5"
            aria-label={t("stx.9")}
          >
            {tickets.map((row) => {
              const isSelected = row.id === selectedId;
              return (
                <div
                  key={row.id}
                  data-testid={`submitted-ticket-${row.id}`}
                  onClick={() => setSelectedId(row.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedId(row.id);
                    }
                  }}
                  tabIndex={0}
                  role="button"
                  aria-pressed={isSelected}
                  className={`campus-panel cursor-pointer p-4 transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)] ${
                    isSelected
                      ? "border-[var(--color-primary)] bg-[var(--color-primary-light)]"
                      : "hover:border-[var(--border-color)]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-[var(--color-primary)]">
                      {row.code}
                    </span>
                    <span className="flex flex-wrap items-center gap-1.5">
                      {row.overdue && isOpen(row.status) && (
                        <span data-testid={`ticket-overdue-${row.id}`} className="campus-pill" data-tone="danger">
                          <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                          <span>{t("stx.44")}</span>
                        </span>
                      )}
                      <StatusBadge status={row.status} />
                    </span>
                  </div>
                  <h2 className="mt-2 text-base font-semibold text-[var(--text-primary)] break-words">
                    {row.title}
                  </h2>
                  <p className="mt-1 text-xs text-[var(--text-secondary)]">
                    {row.service_label}
                  </p>
                  {row.assignee_display && (
                    <p className="mt-2 text-xs text-[var(--text-secondary)]">
                      {t("stx.10")}{" "}
                      <span className="font-medium text-[var(--text-primary)]">
                        {row.assignee_display}
                      </span>
                    </p>
                  )}
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-color)] pt-2 text-xs text-[var(--text-secondary)]">
                    <span>{t("stx.36")} {formatDate(row.created_at)}</span>
                    <span>{t("stx.13")} {formatDate(row.updated_at)}</span>
                  </div>
                </div>
              );
            })}
          </section>

          {/* Ticket detail */}
          <section className="lg:col-span-7">
            {!selectedId ? (
              <div className="campus-panel p-8 text-center text-sm text-[var(--text-secondary)]">
                {t("stx.11")}
              </div>
            ) : loadingDetail ? (
              <div
                data-testid="ticket-detail"
                className="campus-panel p-8 text-center text-sm text-[var(--text-secondary)]"
                role="status"
              >
                {t("stx.5")}
              </div>
            ) : detailError ? (
              <div
                data-testid="ticket-detail"
                role="alert"
                className="campus-panel p-6 text-center"
              >
                <p className="text-sm text-[var(--color-danger)] mb-3">{detailError}</p>
                <button
                  type="button"
                  onClick={() => fetchDetail(selectedId)}
                  className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                >
                  {t("stx.6")}
                </button>
              </div>
            ) : detail ? (
              <article
                data-testid="ticket-detail"
                className="campus-panel space-y-6 p-6"
              >
                <div className="border-b border-[var(--border-color)] pb-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-sm font-semibold text-[var(--color-primary)]">
                      {detail.code}
                    </span>
                    <StatusBadge status={detail.status} />
                  </div>
                  <h2 className="mt-2 text-xl font-bold text-[var(--text-primary)] break-words">
                    {detail.title}
                  </h2>
                  <p className="mt-1 text-sm text-[var(--text-secondary)]">
                    {detail.service_label}
                  </p>

                  <div className="mt-4 grid grid-cols-1 gap-2 text-xs text-[var(--text-secondary)] sm:grid-cols-2">
                    <div>
                      {t("stx.12")}{" "}
                      <span className="font-medium text-[var(--text-primary)]">
                        {formatDate(detail.created_at)}
                      </span>
                    </div>
                    <div>
                      {t("stx.13")}{" "}
                      <span className="font-medium text-[var(--text-primary)]">
                        {formatDate(detail.updated_at)}
                      </span>
                    </div>
                    {detail.assignee_display && (
                      <div className="sm:col-span-2">
                        {t("stx.10")}{" "}
                        <span className="font-medium text-[var(--text-primary)]">
                          {detail.assignee_display}
                        </span>
                      </div>
                    )}
                  </div>

                  {detail.due_at && (
                    <div className="mt-3 flex items-center gap-2 text-xs text-[var(--text-secondary)]">
                      <span>
                        {t("stx.14")}{" "}
                        <span className="font-medium text-[var(--text-primary)]">
                          {formatDate(detail.due_at)}
                        </span>
                      </span>
                      {detail.overdue && (
                        <span className="rounded border border-[var(--border-color)] bg-[var(--surface-subtle)] px-2 py-0.5 text-xs font-semibold text-[var(--color-primary)]">
                          {t("stx.15")}
                        </span>
                      )}
                    </div>
                  )}
                  {detail.due_at && detail.sla_basis && detail.sla_basis !== "WORKING_DAYS_APPROVED" && isOpen(detail.status) && (
                    <p data-testid="ticket-due-provisional" className="mt-1 text-xs text-[var(--text-secondary)]">
                      {t("stx.45")}
                    </p>
                  )}
                  {detail.sla_paused && (
                    <p data-testid="ticket-sla-paused" className="mt-2 text-xs text-[var(--text-secondary)]">
                      {t("stx.38")}
                    </p>
                  )}
                </div>

                {/* Summary */}
                <div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    {t("stx.16")}
                  </h3>
                  <p className="mt-2 text-sm text-[var(--text-secondary)] whitespace-pre-wrap break-words">
                    {detail.summary}
                  </p>
                </div>

                {/* Fields */}
                {detail.fields && Object.keys(detail.fields).length > 0 && (
                  <div>
                    <h3 className="mb-2 text-sm font-semibold text-[var(--text-primary)]">
                      {t("stx.17")}
                    </h3>
                    <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {Object.entries(detail.fields).map(([k, v]) => (
                        <div
                          key={k}
                          className="rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-3"
                        >
                          <dt className="text-xs text-[var(--text-secondary)] break-words">
                            {fieldLabel(k)}
                          </dt>
                          <dd className="mt-1 text-sm font-medium text-[var(--text-primary)] break-words">
                            {v}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}

                {/* Events Timeline */}
                <div>
                  <h3 className="mb-3 text-sm font-semibold text-[var(--text-primary)]">
                    {t("stx.18")}
                  </h3>
                  {(() => {
                    const publicEvents = (detail.events || []).filter(
                      (e) => e.visibility === "PUBLIC"
                    );
                    if (publicEvents.length === 0) {
                      return (
                        <p className="text-sm text-[var(--text-secondary)] italic">
                          {t("stx.19")}
                        </p>
                      );
                    }
                    return (
                      <ol className="relative ml-2 space-y-4 border-l border-[var(--border-color)] pl-4">
                        {publicEvents.map((ev) => {
                          const senderLabel = ev.is_mine ? t("stx.20") : ev.actor_kind === "student" ? t("stx.21") : ev.actor_kind === "system" ? t("stx.22") : t("stx.23");
                          return (
                            <li key={ev.id} className="relative">
                              <div className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border border-[var(--border-color)] bg-[var(--surface-card)]" />
                              <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                                <span className="font-semibold text-[var(--text-primary)]">
                                  {senderLabel}
                                </span>
                                {ev.actor_display && ev.actor_display !== senderLabel && (
                                  <span>({ev.actor_display})</span>
                                )}
                                <span>·</span>
                                <time>{formatDate(ev.created_at)}</time>
                              </div>
                              <p className="mt-1 text-sm text-[var(--text-primary)] whitespace-pre-wrap break-words">
                                {ev.body}
                              </p>
                            </li>
                          );
                        })}
                      </ol>
                    );
                  })()}
                </div>

                {/* Attachments */}
                {(detail.attachments?.length || detail.allowed_actions?.includes("attach")) ? (
                  <div data-testid="ticket-attachments" className="space-y-3">
                    <h3 className="text-sm font-semibold text-[var(--text-primary)]">{t("stx.46")}</h3>
                    {detail.attachments && detail.attachments.length > 0 ? (
                      <ul className="space-y-2">
                        {detail.attachments.map((a) => (
                          <li key={a.id} className="flex flex-wrap items-center gap-2 text-sm">
                            <Paperclip className="h-4 w-4 shrink-0 text-[var(--text-secondary)]" aria-hidden="true" />
                            <a href={attachmentHref(a.download_url)} target="_blank" rel="noopener noreferrer"
                              className="break-all font-medium text-[var(--color-primary)] underline-offset-2 hover:underline">
                              {a.filename}
                            </a>
                            <span className="text-xs text-[var(--text-secondary)]">
                              {Math.max(1, Math.round(a.byte_size / 1024))} KB · {a.uploader_display} · {formatDate(a.created_at)}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-sm italic text-[var(--text-secondary)]">{t("stx.47")}</p>
                    )}
                    {detail.allowed_actions?.includes("attach") && (
                      <div className="space-y-1">
                        <label htmlFor="ticket-attach-input" className="block text-xs text-[var(--text-secondary)]">{t("stx.48")}</label>
                        <input id="ticket-attach-input" data-testid="ticket-attach-input" type="file" accept={ATTACHMENT_ACCEPT}
                          disabled={uploading} onChange={(e) => { void handleFile(e.target.files?.[0]); e.target.value = ""; }}
                          className="block w-full text-sm" />
                        {uploading && <p role="status" className="text-xs text-[var(--text-secondary)]">{t("stx.49")}</p>}
                        {fileMessage && (
                          <p role={fileMessage.ok ? "status" : "alert"}
                            className={`text-xs ${fileMessage.ok ? "text-[var(--text-secondary)]" : "text-[var(--color-danger)]"}`}>
                            {fileMessage.text}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                ) : null}

                {detail.allowed_actions?.includes("nudge") && (
                  <div className="space-y-2 rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-4">
                    <p className="text-sm text-[var(--text-primary)]">{t("stx.52")}</p>
                    <button type="button" data-testid="ticket-nudge" disabled={nudgeBusy} onClick={handleNudge}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--surface-subtle)] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]">
                      {t("stx.53")}
                    </button>
                  </div>
                )}
                {nudgeMessage && (
                  <p role={nudgeMessage.ok ? "status" : "alert"}
                    className={`text-sm ${nudgeMessage.ok ? "text-[var(--text-secondary)]" : "text-[var(--color-danger)]"}`}>
                    {nudgeMessage.text}
                  </p>
                )}

                {detail.rating && (
                  <p data-testid="ticket-rating" className="text-sm text-[var(--text-secondary)]">
                    {t("stx.59", { score: detail.rating.score })}
                  </p>
                )}
                {detail.allowed_actions?.includes("rate") && (
                  <form onSubmit={handleRate} data-testid="ticket-rating-form" className="space-y-3 border-t border-[var(--border-color)] pt-4">
                    <h3 className="text-sm font-semibold text-[var(--text-primary)]">{t("stx.55")}</h3>
                    <fieldset>
                      <legend className="text-xs text-[var(--text-secondary)]">{t("stx.56")}</legend>
                      <div className="mt-1 flex gap-1">
                        {[1, 2, 3, 4, 5].map((n) => (
                          <label key={n} className="cursor-pointer">
                            <input type="radio" name="ticket-score" value={n} checked={score === n} onChange={() => setScore(n)} className="sr-only peer" />
                            <span className="sr-only">{t("stx.60", { score: n })}</span>
                            <Star aria-hidden="true"
                              className={`h-7 w-7 rounded peer-focus-visible:outline-2 peer-focus-visible:outline-[var(--color-focus)] ${n <= score ? "fill-[var(--color-primary)] text-[var(--color-primary)]" : "text-[var(--text-secondary)]"}`} />
                          </label>
                        ))}
                      </div>
                    </fieldset>
                    <label className="block text-xs text-[var(--text-secondary)]">
                      {t("stx.57")}
                      <textarea value={ratingComment} onChange={(e) => setRatingComment(e.target.value)} maxLength={600} rows={2}
                        className="mt-1 w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] p-3 text-sm text-[var(--text-primary)]" />
                    </label>
                    {ratingError && <p role="alert" className="text-sm text-[var(--color-danger)]">{ratingError}</p>}
                    <button type="submit" data-testid="ticket-rating-submit" disabled={ratingBusy || score < 1}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[var(--color-primary)] px-5 py-2 text-sm font-medium text-[var(--color-on-primary,white)] disabled:opacity-50">
                      {t("stx.58")}
                    </button>
                  </form>
                )}

                {detail.allowed_actions?.includes("reopen") && (
                  <form onSubmit={handleReopenSubmit} className="space-y-3 border-t border-[var(--border-color)] pt-4">
                    <h3 className="text-sm font-semibold text-[var(--text-primary)]">{t("stx.39")}</h3>
                    <p className="text-xs text-[var(--text-secondary)]">{t("stx.41")}</p>
                    {reopenError && (
                      <div role="alert" className="text-sm text-[var(--color-danger)]">
                        {reopenError}
                      </div>
                    )}
                    <label className="sr-only" htmlFor="ticket-reopen-input">{t("stx.39")}</label>
                    <textarea
                      id="ticket-reopen-input"
                      data-testid="ticket-reopen-input"
                      value={reopenText}
                      onChange={(e) => setReopenText(e.target.value)}
                      maxLength={2000}
                      rows={3}
                      placeholder={t("stx.42")}
                      className="w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] p-3 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                    />
                    <button
                      type="submit"
                      data-testid="ticket-reopen-submit"
                      disabled={reopenSubmitting || reopenText.trim().length < 5}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:bg-[var(--surface-subtle)] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                    >
                      {reopenSubmitting ? t("stx.43") : t("stx.40")}
                    </button>
                  </form>
                )}

                {/* Actions */}
                {detail.allowed_actions &&
                  (detail.allowed_actions.includes("reply") ||
                    detail.allowed_actions.includes("cancel")) && (
                    <div className="space-y-4 border-t border-[var(--border-color)] pt-4">
                      {detail.allowed_actions.includes("reply") && (
                        <form onSubmit={handleReplySubmit} className="space-y-3">
                          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                            {t("stx.24")}
                          </h3>

                          {detail.status === "NEED_INFO" && (
                            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--color-primary-light)] p-3 text-sm font-medium text-[var(--color-primary)]">
                              {t("stx.25")}
                            </div>
                          )}

                          {replyError && (
                            <div role="alert" className="text-sm text-[var(--color-danger)]">
                              {replyError}
                            </div>
                          )}

                          <textarea
                            data-testid="ticket-reply-input"
                            value={replyText}
                            onChange={(e) => setReplyText(e.target.value)}
                            maxLength={2000}
                            rows={3}
                            placeholder={t("stx.26")}
                            className="w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] p-3 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                          />
                          <div className="flex items-center justify-between">
                            <span className="text-xs text-[var(--text-secondary)]">
                              {t("stx.37", { n: replyText.length })}
                            </span>
                            <button
                              type="submit"
                              data-testid="ticket-reply-submit"
                              disabled={
                                replySubmitting ||
                                !replyText.trim() ||
                                replyText.length > 2000
                              }
                              className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[var(--color-primary)] px-5 py-2 text-sm font-medium text-[var(--color-on-primary,white)] transition-opacity hover:opacity-90 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                            >
                              {replySubmitting ? t("stx.27") : t("stx.28")}
                            </button>
                          </div>
                        </form>
                      )}

                      {detail.allowed_actions.includes("cancel") && (
                        <div className="border-t border-[var(--border-color)] pt-4">
                          {!cancelOpen ? (
                            <button
                              type="button"
                              data-testid="ticket-cancel-button"
                              onClick={() => setCancelOpen(true)}
                              className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                            >
                              {t("stx.29")}
                            </button>
                          ) : (
                            <div className="rounded-lg border border-[var(--border-color)] bg-[var(--surface-subtle)] p-4 space-y-3">
                              <h4 className="text-sm font-semibold text-[var(--text-primary)]">
                                {t("stx.30")}
                              </h4>
                              <p className="text-xs text-[var(--text-secondary)]">
                                {t("stx.31")}
                              </p>
                              {cancelError && (
                                <div role="alert" className="text-sm text-[var(--color-danger)]">
                                  {cancelError}
                                </div>
                              )}
                              <input
                                type="text"
                                value={cancelReason}
                                onChange={(e) => setCancelReason(e.target.value)}
                                placeholder={t("stx.32")}
                                className="w-full rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] p-2.5 text-sm text-[var(--text-primary)] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
                              />
                              <div className="flex flex-wrap items-center gap-2 pt-1">
                                <button
                                  type="button"
                                  data-testid="ticket-cancel-confirm"
                                  disabled={cancelSubmitting}
                                  onClick={handleCancelSubmit}
                                  className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[var(--color-primary)] px-5 py-2 text-sm font-medium text-[var(--color-on-primary,white)] transition-opacity hover:opacity-90 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                                >
                                  {cancelSubmitting ? t("stx.33") : t("stx.34")}
                                </button>
                                <button
                                  type="button"
                                  disabled={cancelSubmitting}
                                  onClick={() => {
                                    setCancelOpen(false);
                                    setCancelError(null);
                                  }}
                                  className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[var(--border-color)] bg-[var(--surface-card)] px-5 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:bg-[var(--surface-subtle)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-focus)]"
                                >
                                  {t("stx.35")}
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
              </article>
            ) : null}
          </section>
        </div>
      )}
    </div>
  );
}
