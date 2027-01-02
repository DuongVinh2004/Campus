"use client";

// /overview (Vietnamese only): the week in numbers for the academic board. Counts only; a number of students from 1 to 4 reads "dưới 5".
import React from "react";
import { CalendarSync, FileClock, Presentation, UserCheck } from "lucide-react";
import { AreaIcon } from "@/components/brand/page-mark";
import { overviewApi, type BoardWeek as Week, type PeopleCount } from "@/lib/study-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { termName } from "@/lib/training-api";
import { dayMonth, fullDate } from "@/lib/vn-date";
import { Empty, Facts, Forbidden, Loading, LoadError, RecordsNote, useLoad } from "./shared";

const WHO = "Ban giám hiệu và Phòng Đào tạo";
const people = (n: PeopleCount) => n.count !== null ? String(n.count) : n.fewer_than !== null ? `dưới ${n.fewer_than}` : "không ghi số";

export function BoardWeek() {
  const gate = roleGate(useShellActor(), ["ACADEMIC_BOARD", "TRAINING_OFFICER"]);
  const week = useLoad(gate === "call" ? "board-week" : null, overviewApi.week);
  if (gate === "deny" || week.forbidden) return <Forbidden who={WHO} />;
  if (week.error) return <LoadError message={week.error} onRetry={week.reload} />;
  if (!week.data) return <Loading label="Đang tổng hợp số liệu…" />;
  return <div className="tr-office rec"><Numbers data={week.data} /><RecordsNote /></div>;
}

function Numbers({ data }: { data: Week }) {
  const { totals, exams, warnings, cases } = data;
  const states = Object.entries(data.sheet_states);
  return (
    <>
      <section className="campus-panel rec-panel" aria-label="Dạy và học trong tuần">
        <div className="campus-panel-head"><h2>Tuần {dayMonth(`${data.from}T12:00:00+07:00`)} đến {fullDate(`${data.to}T12:00:00+07:00`)}</h2>{data.term && <span>{termName({ name: data.term.name, year_code: data.term.year_code })}</span>}</div>
        <div className="campus-figures">
          <div className="campus-figure"><span>Buổi học đã dạy</span><AreaIcon icon={Presentation} area="classes" size={18} /><strong>{totals.held}/{totals.planned}</strong><small>{totals.cancelled > 0 ? `${totals.cancelled} buổi nghỉ trong tuần` : "không có buổi nghỉ"}</small></div>
          <div className="campus-figure"><span>Buổi nghỉ chưa bù</span><AreaIcon icon={CalendarSync} area="teaching" size={18} /><strong>{data.to_make_up}</strong><small>từ đầu học kỳ</small></div>
          {data.attendance && <div className="campus-figure"><span>Buổi chưa điểm danh</span><AreaIcon icon={UserCheck} area="advising" size={18} /><strong>{totals.not_taken}</strong><small>từ đầu học kỳ</small></div>}
          {data.grades && <div className="campus-figure"><span>Bảng điểm quá hạn</span><AreaIcon icon={FileClock} area="grades" size={18} /><strong>{totals.overdue}</strong><small>trong {totals.classes} lớp</small></div>}
        </div>
      </section>
      <section className="campus-panel rec-panel" aria-label="Theo bộ môn">
        <h2>Theo bộ môn</h2>
        {data.departments.length === 0 ? <Empty>Học kỳ này chưa có lớp nào.</Empty> : (
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Bộ môn</th><th scope="col" data-num>Lớp</th><th scope="col" data-num>Đã dạy tuần này</th>{data.attendance && <th scope="col" data-num>Chưa điểm danh</th>}{data.grades && <th scope="col">Bảng điểm</th>}</tr></thead>
            <tbody>{data.departments.map(row => (
              <tr key={row.department_name}><th scope="row">{row.department_name}</th><td data-label="Lớp" data-num>{row.classes}</td><td data-label="Đã dạy tuần này" data-num>{row.held}/{row.planned}</td>
                {data.attendance && <td data-label="Chưa điểm danh" data-num>{row.not_taken}</td>}
                {data.grades && <td data-label="Bảng điểm">{states.filter(([key]) => row.sheets[key]).map(([key, label]) => `${label.toLowerCase()} ${row.sheets[key]}`).join(", ") || "Chưa có"}{row.overdue > 0 && <small className="campus-warn">{row.overdue} lớp quá hạn</small>}</td>}</tr>
            ))}</tbody>
          </table>
        )}
      </section>
      {(cases || exams) && <div className="rec-week">
      {cases && <section className="campus-panel rec-panel" aria-label="Hồ sơ thủ tục"><h2>Hồ sơ thủ tục</h2><Facts numbers items={[{ label: "Quá hạn", value: cases.overdue, tone: cases.overdue > 0 ? "danger" : undefined }, { label: "Đang xử lý", value: cases.open }, { label: "Gửi trong 7 ngày qua", value: cases.new_in_7_days }]} /></section>}
      {exams && <section className="campus-panel rec-panel" aria-label="Thi"><h2>Thi trong {exams.days} ngày tới</h2><Facts numbers items={[{ label: "Kỳ thi", value: exams.coming }, { label: "Chưa công bố danh sách", value: exams.without_list }, { label: "Đơn hoãn thi đang chờ", value: people(exams.deferrals_waiting) }]} /></section>}
      </div>}
      {warnings && <section className="campus-panel rec-panel" aria-label="Điều kiện cảnh báo học tập"><h2>Điều kiện cảnh báo học tập</h2>
        <Facts numbers wide items={[{ label: "Sinh viên chạm điều kiện", value: people(warnings.touched) }, { label: "Không chạm điều kiện", value: people(warnings.clear) }, { label: "Chưa đủ kết quả để xét", value: people(warnings.waiting) }, { label: "Chưa đối chiếu được với quy chế", value: people(warnings.unknown) }]} />
        <p className="campus-note">Theo {warnings.basis}, tính từ kết quả đã công bố ở đây. Đây không phải số quyết định cảnh báo. Nhóm dưới 5 sinh viên không ghi số cụ thể; “không ghi số” là để không suy ra được nhóm đó.</p></section>}

    </>
  );
}
