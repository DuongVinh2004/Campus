// Course registration for students (docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 6, "Sinh viên"). Shapes follow
// TrainingService.registration_current / my_withdrawals / my_wishes and the enrol.* / withdrawal.create / wish.create
// actions. Writes go through the same preview -> confirm flow as the training office (training-api.ts).
import { useEffect, useState } from "react";
import {
  items, trainingRequest, writeAction,
  type Flag, type Period, type RoundKind, type TrainingRound, type TrainingSection, type TrainingTerm, type Withdrawal, type WithdrawalStatus,
} from "./training-api";

export interface RegistrationEnrolment {
  id: string; section_id: string; section_code: string; course_code: string; course_name: string; credits: number;
  counts_toward_credits?: Flag; status: "ACTIVE" | "CANCELLED" | "WITHDRAWN"; enrol_source?: "STUDENT" | "CLASS_IMPORT" | "WISH";
  withdrawal_status?: WithdrawalStatus | null; withdrawal_id?: string | null;
}
/** Credit limits of the student's programme for one term (QĐ 1486 Điều 7.3): average, minimum, maximum. */
export interface CreditLimits { average: number; minimum: number; maximum: number; basis?: string }
/** A place in the line for a full class; `position` counts from 1. */
export interface WaitingPlace { id: string; section_id: string; section_code: string; course_code: string; course_name: string; position: number | null; created_at?: string }
export interface RegistrationTerm extends TrainingTerm {
  sections: TrainingSection[];
  enrolments: RegistrationEnrolment[];
  /** Clock times of the term's period set (GET /v1/registration/current: terms[].periods). */
  periods?: Period[];
  /** Active credits that count toward the programme (certificate courses excluded, Điều 3). */
  credits: number;
  /** Set while the training office has stopped the student's registration for this term over a late fee. */
  hold?: { note: string; since: string; basis: string } | null;
  /** The full classes this student waits for, one for a course at most. */
  queue?: WaitingPlace[];
}
export interface RegistrationCurrent {
  student_code: string;
  class_code?: string | null;
  program: { id: string; program_code: string; cohort: string; name?: string; simulated?: Flag } | null;
  limits: CreditLimits | null;
  terms: RegistrationTerm[];
}
export interface RegistrationWish { id: string; term_id: string; course_code: string; course_name?: string | null; status: "OPEN" | "FULFILLED" | "DECLINED"; created_at?: string }

const R = "/v1/registration";

export const registrationApi = {
  current: () => trainingRequest<RegistrationCurrent>("GET", `${R}/current`),
  /** "Lưu đăng ký": one to ten sections of one term at once. */
  enrol: (sectionIds: string[]) => writeAction("POST", `${R}/enrolments`, { section_ids: sectionIds }),
  cancel: (enrolmentId: string) => writeAction("DELETE", `${R}/enrolments/${encodeURIComponent(enrolmentId)}`),
  /** Out of one class and into another of the same course, in one confirmation. */
  swap: (enrolmentId: string, sectionId: string) => writeAction("POST", `${R}/enrolments/${encodeURIComponent(enrolmentId)}:swap`, { section_id: sectionId }),
  /** The line for a full class: the server puts the first one in it as soon as a seat is free. */
  wait: (sectionId: string) => writeAction("POST", `${R}/queue`, { section_id: sectionId }),
  stopWaiting: (placeId: string) => writeAction("DELETE", `${R}/queue/${encodeURIComponent(placeId)}`),
  withdrawals: async () => items(await trainingRequest<Withdrawal[] | { items: Withdrawal[] }>("GET", `${R}/withdrawals`)),
  requestWithdrawal: (enrolmentId: string, reason: string) => writeAction("POST", `${R}/withdrawals`, { enrolment_id: enrolmentId, reason }),
  /** Takes back a request the office has not decided yet. */
  retractWithdrawal: (withdrawalId: string) => writeAction("DELETE", `${R}/withdrawals/${encodeURIComponent(withdrawalId)}`),
  wishes: async () => items(await trainingRequest<RegistrationWish[] | { items: RegistrationWish[] }>("GET", `${R}/wishes`)),
  wish: (termId: string, courseCode: string) => writeAction("POST", `${R}/wishes`, { term_id: termId, course_code: courseCode }),
  retractWish: (wishId: string) => writeAction("DELETE", `${R}/wishes/${encodeURIComponent(wishId)}`),
};

/** The rounds of a term that are open right now (by the API's `is_open`, else opened and not closed). */
export function openRounds(rounds: TrainingRound[] | undefined, ...kinds: RoundKind[]): TrainingRound[] {
  return (rounds ?? []).filter(r => (r.is_open ?? (!!r.opened_at && !r.closed_at)) && (!kinds.length || kinds.includes(r.kind)));
}

/** Any round open in any term of the student's current view. */
export function anyRoundOpen(current: RegistrationCurrent | null | undefined): boolean {
  return (current?.terms ?? []).some(t => openRounds(t.rounds).length > 0);
}

/**
 * Whether the student menu offers "Đăng ký học phần": only while a round is open (registration, wishes, wish classes or
 * withdrawal). Asks once when `enabled`; any failure (feature off, not a student) keeps the entry hidden.
 */
export function useRegistrationOpen(enabled: boolean): boolean {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!enabled) { setOpen(false); return; }
    let active = true;
    registrationApi.current()
      .then(current => { if (active) setOpen(anyRoundOpen(current)); })
      .catch(() => { if (active) setOpen(false); });
    return () => { active = false; };
  }, [enabled]);
  return open;
}
