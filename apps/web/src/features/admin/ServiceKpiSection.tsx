"use client";

import React from "react";
import { CalendarClock, Clock, RotateCcw, Star } from "lucide-react";
import type { ServiceKpis } from "@/lib/campus-ops-api";

// Every figure shows its numerator and denominator (SLA_CATALOG §7); an empty series says so instead of showing 0 %.
function Card({ title, icon, value, detail, testId }: { title: string; icon: React.ReactNode; value: string; detail: string; testId: string }) {
  return (
    <div data-testid={testId} className="campus-panel">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-[var(--text-secondary)]">{title}</span>
        {icon}
      </div>
      <p className="mt-2 text-3xl font-bold tracking-tight text-[var(--text-primary)] tabular-nums">{value}</p>
      <p className="mt-2 text-xs text-[var(--text-secondary)]">{detail}</p>
    </div>
  );
}

export function ServiceKpiSection({ kpis }: { kpis: ServiceKpis }) {
  const sla = kpis.sla_on_time;
  const csat = kpis.csat;
  const first = kpis.first_response_hours_median;
  const calendar = kpis.calendar;
  const iconClass = "h-5 w-5 text-[var(--color-primary)]";
  return (
    <section aria-labelledby="kpi-heading" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="kpi-heading" className="text-lg font-semibold text-[var(--text-primary)]">Chất lượng dịch vụ</h2>
        <p className="text-xs text-[var(--text-secondary)]">{kpis.note}</p>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card testId="kpi-sla" title="Đúng hạn xử lý" icon={<Clock className={iconClass} aria-hidden="true" />}
          value={sla.rate === null ? "—" : `${Math.round(sla.rate * 1000) / 10}%`}
          detail={sla.denominator ? `${sla.numerator}/${sla.denominator} hồ sơ đã đóng đúng hạn` : "Chưa có hồ sơ đã đóng"} />
        <Card testId="kpi-csat" title="Mức hài lòng" icon={<Star className={iconClass} aria-hidden="true" />}
          value={csat.average === null ? "—" : `${csat.average.toFixed(2)} / 5`}
          detail={csat.count ? `Dựa trên ${csat.count} lượt đánh giá của sinh viên` : "Chưa có lượt đánh giá nào"} />
        <Card testId="kpi-first-response" title="Phản hồi đầu tiên (trung vị)" icon={<CalendarClock className={iconClass} aria-hidden="true" />}
          value={first.value === null ? "—" : `${first.value} giờ`}
          detail={first.cases ? `Tính trên ${first.cases} hồ sơ đã có phản hồi của cán bộ` : "Chưa có hồ sơ được phản hồi"} />
        <Card testId="kpi-reopened" title="Hồ sơ mở lại" icon={<RotateCcw className={iconClass} aria-hidden="true" />}
          value={String(kpis.reopened_cases)} detail="Sinh viên báo chưa giải quyết xong" />
      </div>
      {csat.count > 0 && (
        <div className="campus-panel" aria-label="Phân bố điểm hài lòng">
          <ul className="flex flex-wrap gap-4 text-sm">
            {["5", "4", "3", "2", "1"].map((score) => (
              <li key={score} className="tabular-nums text-[var(--text-secondary)]">
                <span className="font-semibold text-[var(--text-primary)]">{score}★</span>: {csat.distribution[score] ?? 0}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="campus-panel text-sm" data-testid="kpi-calendar">
        <h3 className="font-semibold text-[var(--text-primary)]">Lịch làm việc dùng cho hạn xử lý</h3>
        {calendar ? (
          <div className="mt-2 space-y-1 text-[var(--text-secondary)]">
            <p>
              {calendar.resolution_working_days} ngày làm việc ·{" "}
              {calendar.approved ? "đã được duyệt" : "lịch mô phỏng, chưa được đơn vị nào duyệt"} (phiên bản {calendar.version})
            </p>
            <p>
              Giờ làm việc:{" "}
              {Array.from(new Set(calendar.weekly_windows.map((w) => w.label))).join(", ")},{" "}
              {Array.from(new Set(calendar.weekly_windows.map((w) => `${w.start}–${w.end}`))).join(" và ")}
            </p>
            <p>
              Ngày nghỉ đã khai: {calendar.holidays.length ? calendar.holidays.map((h) => `${h.date.split("-").reverse().join("/")} (${h.name})`).join("; ") : "chưa có"}
            </p>
            {calendar.notes && <p className="text-xs">{calendar.notes}</p>}
          </div>
        ) : (
          <p className="mt-2 text-[var(--text-secondary)]">Chưa cấu hình lịch làm việc: hạn xử lý đang tính theo 7 ngày lịch.</p>
        )}
      </div>
    </section>
  );
}
