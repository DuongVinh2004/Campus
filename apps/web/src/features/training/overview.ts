// The 14 steps of plan section 1 for one term, worked out from what the office already reads (year, term, rounds,
// sections); there is no overview endpoint in plan section 6. Deadlines: year plan approved at least 6 weeks before the
// school year (QĐ 1486 Điều 6.5), timetable ready at least 4 weeks before the term (Điều 6.6).
import type { OfficeTab } from "./TrainingOffice";
import { roundState, type RoundKind, type TrainingRound, type TrainingSection, type TrainingTerm, type TrainingYear } from "@/lib/training-api";
import { vnToday } from "@/lib/vn-date";

export type StepState = "DONE" | "TODO" | "LATE" | "NA";
export interface Step { no: number; title: string; who: string; basis: string; state: StepState; due?: string; note?: string;
  /** Where the office does it; none when another role does. */
  tab?: OfficeTab;
}

const DAY = 86_400_000;
export function daysBefore(iso: string, days: number): string {
  return new Date(Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) - days * DAY).toISOString().slice(0, 10);
}

export function buildSteps(input: { year: TrainingYear | null; term: TrainingTerm | null; rounds: TrainingRound[]; sections: TrainingSection[]; today?: string }): Step[] {
  const { year, term, rounds, sections } = input;
  const today = input.today ?? vnToday();
  const live = sections.filter(s => s.status !== "CANCELLED");
  const opened = (...kinds: RoundKind[]) => rounds.some(r => kinds.includes(r.kind) && roundState(r) !== "PLANNED");
  const closed = (...kinds: RoundKind[]) => rounds.some(r => kinds.includes(r.kind) && roundState(r) === "CLOSED");
  const has = (...kinds: RoundKind[]) => rounds.some(r => kinds.includes(r.kind));
  const published = term?.status === "PUBLISHED" || term?.status === "FINALIZED";
  const state = (done: boolean, due?: string, applies = true): StepState =>
    !applies ? "NA" : done ? "DONE" : due && today > due ? "LATE" : "TODO";
  const yearDue = year ? daysBefore(year.starts_on, 42) : undefined;
  const termDue = term ? daysBefore(term.starts_on, 28) : undefined;

  return [
    { no: 1, title: "Lập kế hoạch năm học", who: "Phòng Đào tạo", basis: "Điều 6.2, 6.5", tab: "year", state: state(!!year && !!term) },
    { no: 2, title: "Trình và duyệt kế hoạch năm học", who: "Phòng Đào tạo, Ban Giám hiệu", basis: "Điều 6.5", due: yearDue, tab: "year",
      state: state(year?.status === "APPROVED", yearDue), note: "Ít nhất 6 tuần trước năm học." },
    { no: 3, title: "Quyết định học kỳ phụ, lịch học đặc thù", who: "Hiệu trưởng", basis: "Điều 6.2, 6.4",
      state: state(year?.status === "APPROVED", undefined, term?.kind === "SUMMER" || live.some(s => s.concentrated)),
      note: "Chỉ cần khi có học kỳ phụ hoặc lớp học tập trung." },
    { no: 4, title: "Mở lớp học phần theo chương trình", who: "Phòng Đào tạo", basis: "Điều 6.3", tab: "sections", state: state(live.length > 0, termDue) },
    { no: 5, title: "Xếp thời khóa biểu, lịch thi", who: "Phòng Đào tạo", basis: "Điều 6.3, 6.4, 6.6", due: termDue, tab: "timetable",
      state: state(live.length > 0 && live.every(s => (s.meetings?.length ?? 1) > 0) && published, termDue), note: "Ít nhất 4 tuần trước học kỳ." },
    { no: 6, title: "Phân công giảng viên", who: "Trưởng bộ môn", basis: "Điều 8.3", state: state(live.length > 0 && live.every(s => !!s.lecturer_subject_id), termDue),
      note: live.length ? `${live.filter(s => !!s.lecturer_subject_id).length}/${live.length} lớp đã có giảng viên.` : undefined },
    { no: 7, title: "Công bố thời khóa biểu", who: "Phòng Đào tạo", basis: "Điều 6.3, 7.1", tab: "publish", state: state(published, termDue) },
    { no: 8, title: "Mở đăng ký học phần", who: "Phòng Đào tạo, sinh viên", basis: "Điều 7.2", tab: "rounds", state: state(opened("ENROL"), undefined, term?.kind !== "SUMMER" && (term?.status !== "FINALIZED" || has("ENROL"))),
      note: term?.status === "FINALIZED" && !has("ENROL") ? "Học kỳ không có đợt đăng ký." : undefined },
    { no: 9, title: "Mở lớp theo nguyện vọng", who: "Phòng Đào tạo, sinh viên", basis: "Sổ tay sinh viên tr. 27", tab: "queues", state: state(closed("WISH_ENROL"), undefined, has("WISH_COLLECT", "WISH_ENROL")),
      note: "Chỉ khi học kỳ có đợt lấy nguyện vọng." },
    { no: 10, title: "Đóng đợt, lập danh sách chưa đăng ký và thiếu tín chỉ", who: "Phòng Đào tạo", basis: "Điều 7.3a, 19.5", tab: "rounds", state: state(closed("ENROL", "WISH_ENROL"), undefined, has("ENROL", "WISH_ENROL")),
      note: "Làm khi đóng đợt đăng ký." },
    { no: 11, title: "Chốt danh sách lớp, phát hành lịch", who: "Phòng Đào tạo", basis: "Điều 6.6", tab: "publish", state: state(term?.status === "FINALIZED", term?.starts_on) },
    { no: 12, title: "Rút bớt học phần", who: "Sinh viên, Phòng Đào tạo", basis: "Điều 7.3", tab: "queues", state: state(closed("WITHDRAW"), undefined, has("WITHDRAW")), note: "Chỉ khi học kỳ có đợt rút bớt." },
    { no: 13, title: "Điều chỉnh thời khóa biểu trong học kỳ", who: "Phòng Đào tạo", basis: "Điều 6.6", tab: "timetable", state: "NA", note: "Làm khi cần, sau khi chốt." },
    { no: 14, title: "Giảng viên xin nghỉ, dạy bù; hủy hay gộp lớp", who: "—", basis: "chưa có căn cứ", state: "NA", note: "Quy chế chưa có căn cứ nên hệ thống chưa làm." },
  ];
}

export const STEP_STATE_LABEL: Record<StepState, string> = { DONE: "Đã xong", TODO: "Chưa làm", LATE: "Trễ hạn", NA: "Không áp dụng" };
