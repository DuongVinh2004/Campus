// The 14 steps of plan section 1 for one term, worked out from what the office already reads (year, term, rounds,
// sections); there is no overview endpoint in plan section 6. Deadlines: year plan approved at least 6 weeks before the
// school year (QĐ 1486 Điều 6.5), timetable ready at least 4 weeks before the term (Điều 6.6).
import { roundState, type RoundKind, type TrainingRound, type TrainingSection, type TrainingTerm, type TrainingYear } from "@/lib/training-api";

export type StepState = "DONE" | "TODO" | "LATE" | "NA";
export interface Step { no: number; title: string; who: string; basis: string; state: StepState; due?: string; note?: string }

const DAY = 86_400_000;
export function daysBefore(iso: string, days: number): string {
  return new Date(Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) - days * DAY).toISOString().slice(0, 10);
}

export function buildSteps(input: { year: TrainingYear | null; term: TrainingTerm | null; rounds: TrainingRound[]; sections: TrainingSection[]; today?: string }): Step[] {
  const { year, term, rounds, sections } = input;
  const today = input.today ?? new Date().toISOString().slice(0, 10);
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
    { no: 1, title: "Lập kế hoạch năm học", who: "Phòng QLĐT", basis: "Điều 6.2, 6.5", state: state(!!year && !!term) },
    { no: 2, title: "Trình và duyệt kế hoạch năm học (≥ 6 tuần trước năm học)", who: "Phòng QLĐT, Ban giám hiệu", basis: "Điều 6.5", due: yearDue,
      state: state(year?.status === "APPROVED", yearDue) },
    { no: 3, title: "Quyết định học kỳ phụ, lịch học phần đặc thù", who: "Hiệu trưởng (Ban giám hiệu)", basis: "Điều 6.2, 6.4",
      state: state(year?.status === "APPROVED", undefined, term?.kind === "SUMMER" || live.some(s => s.concentrated)),
      note: "Chỉ cần khi có học kỳ phụ hoặc lớp học tập trung." },
    { no: 4, title: "Mở lớp học phần theo kế hoạch giảng dạy", who: "Phòng QLĐT", basis: "Điều 6.3", state: state(live.length > 0, termDue) },
    { no: 5, title: "Xếp thời khóa biểu, lịch thi (≥ 4 tuần trước học kỳ)", who: "Phòng QLĐT", basis: "Điều 6.3, 6.4, 6.6", due: termDue,
      state: state(live.length > 0 && live.every(s => (s.meetings?.length ?? 1) > 0) && published, termDue) },
    { no: 6, title: "Phân công giảng viên", who: "Trưởng bộ môn", basis: "Điều 8.3", state: state(live.length > 0 && live.every(s => !!s.lecturer_subject_id), termDue),
      note: live.length ? `${live.filter(s => !!s.lecturer_subject_id).length}/${live.length} lớp đã có giảng viên` : undefined },
    { no: 7, title: "Công bố kế hoạch học kỳ", who: "Phòng QLĐT", basis: "Điều 6.3, 7.1", state: state(published, termDue) },
    { no: 8, title: "Đăng ký môn học (ĐKMH)", who: "Sinh viên", basis: "Điều 7.2", state: state(opened("ENROL"), undefined, term?.kind !== "SUMMER") },
    { no: 9, title: "Lớp nguyện vọng (LOPNV)", who: "QLĐT, sinh viên, bộ môn", basis: "ST tr. 27", state: state(closed("WISH_ENROL"), undefined, has("WISH_COLLECT", "WISH_ENROL")) },
    { no: 10, title: "Đóng đợt, lập danh sách chưa đăng ký và dưới mức tối thiểu", who: "Phòng QLĐT", basis: "Điều 7.3a, 7.5", state: state(closed("ENROL", "WISH_ENROL"), undefined, has("ENROL", "WISH_ENROL")) },
    { no: 11, title: "Chốt danh sách lớp, phát hành lịch", who: "Phòng QLĐT", basis: "Điều 6.6", state: state(term?.status === "FINALIZED", term?.starts_on) },
    { no: 12, title: "Rút bớt học phần", who: "Sinh viên, Phòng QLĐT", basis: "Điều 7.3", state: state(closed("WITHDRAW"), undefined, has("WITHDRAW")) },
    { no: 13, title: "Điều chỉnh thời khóa biểu trong học kỳ", who: "Phòng QLĐT", basis: "Điều 6.6", state: "NA", note: "Làm khi cần, sau khi chốt." },
    { no: 14, title: "Giảng viên xin nghỉ, dạy bù; hủy hay gộp lớp", who: "—", basis: "chưa có căn cứ", state: "NA", note: "Chưa có căn cứ nên chưa làm." },
  ];
}

export const STEP_STATE_LABEL: Record<StepState, string> = { DONE: "Xong", TODO: "Chưa xong", LATE: "Trễ hạn", NA: "Không áp dụng" };
