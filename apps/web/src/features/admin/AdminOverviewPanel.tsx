"use client";

import React, { useCallback, useState } from "react";
import Link from "@/components/shared/PageLink";
import { AlertTriangle, Building2, CalendarCheck, CalendarDays, FolderOpen, Lock, RefreshCw } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import { IconButton } from "@/components/shared/IconButton";
import { isOpenStatus } from "@/features/tickets/CaseStatus";
import { adminApi, ApiClientError, auditActionLabel, problemMessage, TICKET_STATUS_LABEL, type AdminOverview, type TicketStatus } from "@/lib/campus-ops-api";
import { useT } from "@/lib/i18n";
import { shellAllows, useShellActor } from "@/lib/shell-actor";
import { TICKET_TONE } from "@/lib/ticket-labels";
import { usePolling } from "@/lib/use-polling";
import { clock, whenText } from "@/lib/vn-date";
import { ServiceKpiSection } from "./ServiceKpiSection";

const RECENT = 6;
export const number = (value: number) => value.toLocaleString("vi-VN");

/** The state of the services today: cases, rooms, how well cases are served and what was done last. */
export function AdminOverviewPanel({ onShowLog }: { onShowLog?: () => void }) {
  const t = useT();
  const [data, setData] = useState<AdminOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [readAt, setReadAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await adminApi.overview());
      setReadAt(new Date().toISOString());
      setError(null);
      setForbidden(false);
    } catch (err) {
      const status = err instanceof ApiClientError ? err.status ?? err.problem?.status : (err as { status?: number } | null)?.status;
      if (status === 403) setForbidden(true);
      else setError(problemMessage(err, "Không thể tải dữ liệu tổng quan."));
    } finally {
      setLoading(false);
    }
  }, []);
  usePolling(load, 60000, [load]);

  if (forbidden) {
    return (
      <div data-testid="admin-overview" role="alert" className="campus-panel campus-empty-state" data-tone="warning">
        <Lock aria-hidden="true" />
        <h2>Bạn chưa có quyền xem</h2>
        <p>Chỉ quản trị viên mới xem được trang này.</p>
      </div>
    );
  }
  if (!data) {
    return error ? (
      <div data-testid="admin-overview" role="alert" className="campus-panel campus-empty-state" data-tone="danger">
        <AlertTriangle aria-hidden="true" />
        <h2>Chưa tải được số liệu</h2>
        <p>{error}</p>
        <button type="button" className="fluent-btn-secondary" onClick={() => void load()}>Thử lại</button>
      </div>
    ) : (
      <div data-testid="admin-overview" role="status" className="adm">
        <span className="sr-only">Đang tải…</span>
        <div className="campus-figures" aria-hidden="true">{[0, 1, 2, 3].map((i) => <span key={i} className="campus-skeleton adm-skeleton" />)}</div>
        <span className="campus-skeleton adm-skeleton" data-tall aria-hidden="true" />
      </div>
    );
  }

  const statuses = Object.keys(TICKET_STATUS_LABEL) as TicketStatus[];
  const count = (status: TicketStatus) => data.tickets.by_status[status] ?? 0;
  const open = statuses.filter(isOpenStatus).reduce((sum, status) => sum + count(status), 0);
  const maintenance = data.rooms.by_status?.MAINTENANCE ?? 0;
  const { CONFIRMED: confirmed = 0, CANCELLED: cancelled = 0 } = data.bookings.by_status;

  return (
    <div data-testid="admin-overview" className="adm">
      <div className="adm-bar">
        {data.data_sources?.note && <p className="campus-data-note">{data.data_sources.note}</p>}
        <p className="adm-fresh">
          {readAt && <span>Cập nhật lúc {clock(readAt)}</span>}
          <IconButton data-testid="admin-refresh" label="Tải lại" variant="outline" disabled={loading} onClick={() => void load()} icon={<RefreshCw size={18} />} />
        </p>
      </div>
      {error && <p role="alert" className="campus-alert" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" /><span>{error} Số liệu dưới đây là của lần tải trước.</span></p>}

      <div className="campus-figures">
        <CasesFigure>
          <span>Hồ sơ đang mở</span><AreaIcon icon={FolderOpen} area="tickets" size={18} />
          <strong>{number(open)}</strong>
          <small>trong tổng số {number(data.tickets.total)} hồ sơ</small>
          {data.tickets.overdue > 0 ? <small data-tone="danger">{number(data.tickets.overdue)} hồ sơ quá hạn</small> : <small>Không có hồ sơ quá hạn</small>}
        </CasesFigure>
        <Link plain href="/rooms" data-testid="admin-stat-bookings" className="campus-figure adm-link">
          <span>Lượt đặt phòng sắp tới</span><AreaIcon icon={CalendarCheck} area="schedule" size={18} />
          <strong>{number(data.bookings.upcoming)}</strong>
          <small>từ trước đến nay: {number(confirmed)} lượt, {number(cancelled)} lượt đã hủy</small>
        </Link>
        <div data-testid="admin-stat-rooms" className="campus-figure">
          <span>Phòng học</span><AreaIcon icon={Building2} area="rooms" size={18} />
          <strong>{number(data.rooms.total)}</strong>
          <small>{maintenance > 0 ? `${number(maintenance)} phòng đang bảo trì` : "Tất cả phòng đang hoạt động"}</small>
        </div>
        <div className="campus-figure">
          <span>Buổi học và thi trong lịch</span><AreaIcon icon={CalendarDays} area="classes" size={18} />
          <strong>{number(data.schedule_entries)}</strong>
          <small>lịch của mọi lớp và giảng viên</small>
        </div>
      </div>

      <div className="adm-pair">
        <section className="campus-panel" aria-labelledby="adm-status">
          <h2 id="adm-status">Hồ sơ theo trạng thái</h2>
          <ul className="adm-bars">
            {statuses.map((status) => {
              const share = data.tickets.total > 0 ? Math.round((count(status) / data.tickets.total) * 100) : 0;
              return (
                <li key={status}>
                  <span>{TICKET_STATUS_LABEL[status]}</span>
                  <strong>{number(count(status))} <small>{share}%</small></strong>
                  <span role="img" aria-label={`${TICKET_STATUS_LABEL[status]}: ${count(status)} (${share}%)`} className="adm-track" data-tone={TICKET_TONE[status] ?? "muted"}>{count(status) > 0 && <i style={{ width: `${share}%` }} />}</span>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="campus-panel" aria-labelledby="adm-recent">
          <h2 id="adm-recent">Thao tác gần đây</h2>
          <div data-testid="admin-audit-table">
            {data.recent_audit.length === 0 ? <p className="case-none">Chưa có thao tác nào gần đây</p> : (
              <ul className="adm-recent">
                {data.recent_audit.slice(0, RECENT).map((item, index) => (
                  <li key={`${item.at}-${index}`}>
                    <strong>{auditActionLabel(item.action)}{" "}{item.resource && item.resource !== "—" && !UUID.test(item.resource) && <span>{item.resource}</span>}</strong>
                    <small><span>{item.actor}</span><time dateTime={item.at}>{whenText(item.at, t)}</time></small>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {onShowLog && data.recent_audit.length > 0 && <button type="button" className="campus-text-button adm-all" onClick={onShowLog}>Xem toàn bộ nhật ký</button>}
        </section>
      </div>

      {data.kpis && <ServiceKpiSection kpis={data.kpis} />}
    </div>
  );
}

/** An internal record number says nothing to a reader; it stays in the details of the log. */
export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-/i;

/** The figure of the cases leads to the queue only for those whom the queue lets in; for the others it is a figure. */
function CasesFigure({ children }: { children: React.ReactNode }) {
  const actor = useShellActor();
  if (actor?.loaded && shellAllows(actor, ["SUPPORT_OFFICER", "SYSTEM_ADMIN"]) === false) return <div data-testid="admin-stat-tickets" className="campus-figure">{children}</div>;
  return <Link plain href="/staff" data-testid="admin-stat-tickets" className="campus-figure adm-link">{children}</Link>;
}
