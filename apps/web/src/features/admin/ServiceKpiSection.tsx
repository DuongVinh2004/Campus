"use client";

import React from "react";
import { AlertTriangle } from "lucide-react";
import type { ServiceKpis } from "@/lib/campus-ops-api";

const decimal = (value: number, digits: number) => value.toLocaleString("vi-VN", { maximumFractionDigits: digits });
const viDate = (date: string) => date.split("-").reverse().join("/");

// Every figure shows its numerator and denominator (SLA_CATALOG §7); an empty series says so instead of showing 0 %.
function Figure({ title, value, detail, testId, late = false }: { title: string; value: string | null; detail: string; testId: string; late?: boolean }) {
  return (
    <div data-testid={testId} className="campus-figure" data-empty={value === null || undefined} data-tone={late ? "danger" : undefined}>
      <span>{title}</span>
      <strong>{value ?? "Chưa có"}</strong>
      <small>{detail}</small>
    </div>
  );
}

const WEEK = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
/** "từ Thứ Hai đến Thứ Sáu" for days in a row, "trong Thứ Hai, Thứ Tư" otherwise. */
export function dayRange(days: string[]): string {
  const at = days.map((day) => WEEK.indexOf(day));
  return days.length > 2 && at.every((day, i) => day >= 0 && (i === 0 || day === at[i - 1] + 1)) ? `từ ${days[0]} đến ${days[days.length - 1]}` : `trong ${days.join(", ")}`;
}

export function ServiceKpiSection({ kpis }: { kpis: ServiceKpis }) {
  const { sla_on_time: sla, csat, first_response_hours_median: first, calendar } = kpis;
  const days = calendar ? dayRange(Array.from(new Set(calendar.weekly_windows.map((w) => w.label)))) : "";
  const hours = calendar ? Array.from(new Set(calendar.weekly_windows.map((w) => `${w.start} – ${w.end}`))).join(" và ") : "";
  return (
    <section aria-labelledby="kpi-heading" className="adm-kpis">
      <h2 id="kpi-heading">Chất lượng phục vụ</h2>
      <p>{kpis.note}</p>
      <div className="campus-figures">
        <Figure testId="kpi-sla" title="Đúng hạn" value={sla.rate === null ? null : `${decimal(sla.rate * 100, 1)}%`}
          detail={sla.denominator ? `${sla.numerator} trong ${sla.denominator} hồ sơ đã đóng` : "Chưa có hồ sơ đã đóng"} />
        {/* Beside it, never in its small print: cases that are late but still open are not in that share. */}
        <Figure testId="kpi-past-due" title="Đang quá hạn" value={String(kpis.open_past_due ?? 0)} late={!!kpis.open_past_due} detail="hồ sơ chưa đóng mà đã qua hạn xử lý" />
        <Figure testId="kpi-first-response" title="Chờ trả lời lần đầu" value={first.value === null ? null : `${decimal(first.value, 1)} giờ`}
          detail={first.cases ? `một nửa trong ${first.cases} hồ sơ được trả lời nhanh hơn mức này` : "Chưa có hồ sơ được phản hồi"} />
        <Figure testId="kpi-csat" title="Mức hài lòng" value={csat.average === null ? null : `${decimal(csat.average, 2)} / 5`}
          detail={csat.count ? `từ ${csat.count} lượt đánh giá: ${["5", "4", "3", "2", "1"].filter((score) => csat.distribution[score]).map((score) => `${csat.distribution[score]} lượt ${score} sao`).join(", ")}` : "Chưa có lượt đánh giá nào"} />
        <Figure testId="kpi-reopened" title="Hồ sơ phải mở lại" value={String(kpis.reopened_cases)} detail="vì sinh viên báo chưa giải quyết xong" />
      </div>
      <div className="campus-panel adm-calendar" data-testid="kpi-calendar">
        <h2>Hạn xử lý được tính thế nào</h2>
        {calendar ? (
          <>
            <p>Mỗi hồ sơ có <strong>{calendar.resolution_working_days} ngày làm việc</strong>, tính {days}, {hours}.</p>
            {!calendar.approved && <p className="campus-alert" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" /><span>Lịch làm việc này là lịch mô phỏng, chưa được đơn vị nào duyệt.</span></p>}
            <details className="campus-more">
              <summary>Ngày nghỉ và căn cứ</summary>
              {calendar.holidays.length > 0 ? <ul className="adm-holidays">{calendar.holidays.map((day) => <li key={day.date}><time dateTime={day.date}>{viDate(day.date)}</time><span>{day.name}</span></li>)}</ul> : <p>Chưa khai ngày nghỉ nào.</p>}
              {calendar.notes && <p>{calendar.notes}</p>}
              <p>Phiên bản {calendar.version}</p>
            </details>
          </>
        ) : <p>Chưa cấu hình lịch làm việc: hạn xử lý đang tính theo 7 ngày lịch.</p>}
      </div>
    </section>
  );
}
