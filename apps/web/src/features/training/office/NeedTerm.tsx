import React from "react";
import { CalendarPlus } from "lucide-react";
import type { OfficeContext } from "../TrainingOffice";

/** Every tab but two works on one term; without one the way forward is the year tab. */
export function NeedTerm({ year, onOpenTab }: Pick<OfficeContext, "year" | "onOpenTab">) {
  return (
    <div className="campus-empty-state" data-testid="empty">
      <CalendarPlus aria-hidden="true" />
      <h2>Chưa có học kỳ</h2>
      <p>{year ? "Năm học này chưa có học kỳ nào. Thêm học kỳ rồi quay lại đây." : "Tạo năm học và ít nhất một học kỳ rồi quay lại đây."}</p>
      <button type="button" className="fluent-btn-primary" onClick={() => onOpenTab("year")}>{year ? "Thêm học kỳ" : "Tạo năm học"}</button>
    </div>
  );
}
