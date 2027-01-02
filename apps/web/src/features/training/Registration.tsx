"use client";

// Sinh viên, /registration (plan section 7; QĐ 1486 Điều 7; ST tr. 26-27): the credit total against its limits, the
// student's classes, the sections offered to the programme and cohort grouped by course, a basket previewed on the week,
// "Lưu đăng ký" (preview, confirm card, Idempotency-Key), cancelling, changing class and waiting for a full class within the round,
// withdrawal requests in the withdrawal round and wishes in the wish round. The rules run on the server; a BLOCK finding (credits above the maximum,
// full section, clash...) refuses the save and is shown with its clause.
import Link from "next/link";
import React, { useEffect, useMemo, useState } from "react";
import { CalendarCheck, CircleCheck, Info, Search } from "lucide-react";
import { leaveBy } from "@/components/shared/unsaved";
import {
  ROUND_KIND_LABEL, WEEKDAY_LABEL, WITHDRAWAL_STATUS_LABEL, WISH_STATUS_LABEL, roundLate, termName, viDate,
  type Meeting, type TrainingSection,
} from "@/lib/training-api";
import { openRounds, registrationApi, type CreditLimits, type RegistrationEnrolment, type RegistrationTerm, type RegistrationWish, type WaitingPlace } from "@/lib/registration-api";
import { Empty, Forbidden, Loading, LoadError, NOTE_MIN, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";
import { Code } from "@/components/shared/Code";
import { WeekGrid, type GridEntry } from "./WeekGrid";

const counted = (e: { counts_toward_credits?: boolean | number }) => e.counts_toward_credits === undefined || !!e.counts_toward_credits;
const credits = (n: number) => n.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
const wishName = (w: RegistrationWish) => w.course_name ? `${w.course_name} (${w.course_code})` : w.course_code;
const CREDIT_STATE = {
  above: { tone: "danger", label: "Vượt mức tối đa", note: "Bạn sẽ không lưu được cho tới khi bỏ bớt lớp." },
  below: { tone: "warning", label: "Dưới mức tối thiểu", note: "Vẫn lưu được, nhưng khi đóng đợt bạn sẽ có tên trong danh sách cần xử lý." },
  ok: { tone: "success", label: "Trong giới hạn", note: "" },
};

/** The credits of the term against the minimum and the maximum of the programme; `adding` is what the basket holds. */
export function CreditBar({ current, adding = 0, limits }: { current: number; adding?: number; limits: CreditLimits | null }) {
  const total = current + adding;
  const scale = Math.max(limits?.maximum ?? 0, total) || 1;
  const state = !limits ? null : total > limits.maximum ? "above" : total < limits.minimum ? "below" : "ok";
  const at = (n: number) => `${Math.min(100, (n / scale) * 100)}%`;
  return (
    <section className="campus-panel reg-credits" aria-label="Tín chỉ đăng ký" data-testid="credit-bar" data-state={state ?? undefined}>
      <div className="reg-credits-head">
        <p><strong>{credits(total)}</strong> tín chỉ</p>
        {state && <span className="campus-pill" data-tone={CREDIT_STATE[state].tone}>{CREDIT_STATE[state].label}</span>}
      </div>
      {adding > 0 && <p className="reg-credits-adding">Đã lưu {credits(current)}, đang chọn thêm {credits(adding)}</p>}
      {limits ? (
        <>
          <div role="meter" aria-label="Số tín chỉ so với giới hạn" aria-valuemin={0} aria-valuemax={limits.maximum} aria-valuenow={total}
            aria-valuetext={`${credits(total)} trên tối đa ${credits(limits.maximum)} tín chỉ`} className="reg-meter">
            <span style={{ width: at(current) }} /><span data-adding style={{ width: at(adding) }} /><i style={{ left: at(limits.minimum) }} />
          </div>
          <p className="reg-credits-foot">Tối thiểu {credits(limits.minimum)}, tối đa {credits(limits.maximum)} tín chỉ{limits.basis && ` (${limits.basis})`}. {CREDIT_STATE[state!].note}</p>
        </>
      ) : <p className="reg-credits-foot">Chưa xác định được chương trình đào tạo nên chưa có giới hạn tín chỉ.</p>}
    </section>
  );
}

/** Two meetings share a weekday, a period and a week. */
export function meetingsClash(a: Meeting, b: Meeting): boolean {
  return a.weekday === b.weekday && a.period_from <= b.period_to && b.period_from <= a.period_to && a.weeks.some(w => b.weeks.includes(w));
}

export function Registration() {
  const current = useLoad("registration", () => registrationApi.current());
  const [termId, setTermId] = useState("");
  const terms = current.data?.terms ?? [];
  useEffect(() => {
    if (terms.length && !terms.some(t => t.id === termId)) setTermId((terms.find(t => openRounds(t.rounds).length) ?? terms[0]).id);
  }, [terms, termId]);

  if (current.forbidden) return <Forbidden who="sinh viên" />;
  // Only the first read replaces the page: after a save the list stays on screen while it is read again.
  if (current.loading && !current.data) return <Loading label="Đang tải đăng ký học phần…" />;
  if (current.error) return <LoadError message={current.error} onRetry={current.reload} />;
  const data = current.data!;
  const term = terms.find(t => t.id === termId);
  return (
    <div className="reg">
      <div className="reg-who">
        <p>{data.program ? `${data.program.name || `${data.program.program_code} ${data.program.cohort}`}` : "Chưa xác định chương trình đào tạo"}{data.class_code ? `, lớp ${data.class_code}` : ""}</p>
        {terms.length > 1 && (
          <label className="campus-field"><span>Học kỳ</span>
            <select value={termId} onChange={e => { const id = e.target.value; void leaveBy(() => setTermId(id)); }}>
              {terms.map(t => <option key={t.id} value={t.id}>{termName(t)}</option>)}</select></label>
        )}
      </div>
      {terms.length === 0 ? <Empty title="Chưa có học kỳ nào mở đăng ký" action={<Link href="/announcements" className="fluent-btn-secondary">Xem thông báo</Link>}>Phòng Đào tạo báo ngày mở đăng ký trong mục Thông báo.</Empty>
        : term && <TermRegistration key={term.id} term={term} limits={data.limits} onChanged={current.reload} />}
      <SimulatedNote />
    </div>
  );
}

function TermRegistration({ term, limits, onChanged }: { term: RegistrationTerm; limits: CreditLimits | null; onChanged: () => void }) {
  const write = useTrainingWrite();
  const [basket, setBasket] = useState<string[]>([]);
  const [filter, setFilter] = useState({ q: "", seats: false, noClash: false });
  const [withdrawing, setWithdrawing] = useState<{ id: string; reason: string; error?: string } | null>(null);
  const [changing, setChanging] = useState(""); // the enrolment whose other classes are shown
  const [wishCourse, setWishCourse] = useState("");
  const wishes = useLoad(`wishes:${term.id}`, () => registrationApi.wishes());

  const open = openRounds(term.rounds);
  const enrolOpen = open.some(r => r.kind === "ENROL" || r.kind === "WISH_ENROL");
  const withdrawOpen = open.some(r => r.kind === "WITHDRAW");
  const wishOpen = open.some(r => r.kind === "WISH_COLLECT");
  // The rows run from tiết 1 to the last period any section of the term uses; the clock times come from the term's own
  // period table (terms[].periods of the registration read). Without a table the rows carry no times.
  const lastPeriod = Math.max(0, ...term.sections.flatMap(x => (x.meetings ?? []).map(m => m.period_to)));
  const table = term.periods ?? [];
  const clock = (value?: string) => (value ?? "").slice(0, 5);
  const periods = Array.from({ length: lastPeriod }, (_, index) => {
    const known = table.find(p => p.no === index + 1);
    return { no: index + 1, starts: clock(known?.starts), ends: clock(known?.ends) };
  });
  const time = (m: Pick<Meeting, "period_from" | "period_to">) => {
    const starts = periods[m.period_from - 1]?.starts, ends = periods[m.period_to - 1]?.ends;
    return starts && ends ? `${starts} – ${ends}` : m.period_from === m.period_to ? `tiết ${m.period_from}` : `tiết ${m.period_from}–${m.period_to}`;
  };
  const slot = (m: Meeting) => `${WEEKDAY_LABEL[m.weekday]}, ${time(m)}, phòng ${m.room_code}`;
  // One line per weekly meeting: two of them on one line read as a single long slot.
  const slots = (s?: TrainingSection) => s?.meetings?.length ? s.meetings.map(m => <span key={m.id} className="reg-slot">{slot(m)}</span>) : "Chưa có lịch học";
  const sectionsById = useMemo(() => Object.fromEntries(term.sections.map(s => [s.id, s])), [term.sections]);
  const active = term.enrolments.filter(e => e.status === "ACTIVE");
  const ended = term.enrolments.filter(e => e.status !== "ACTIVE");
  const mineCourses = new Set(active.map(e => e.course_code));
  const mineMeetings = active.flatMap(e => sectionsById[e.section_id]?.meetings ?? []);
  const chosen = basket.map(id => sectionsById[id]).filter((s): s is TrainingSection => !!s);
  const adding = chosen.reduce((n, s) => n + (s.credits ?? 0), 0);
  const clashes = (s: TrainingSection) => (s.meetings ?? []).some(m => mineMeetings.some(x => meetingsClash(m, x))
    || chosen.filter(c => c.id !== s.id).some(c => (c.meetings ?? []).some(x => meetingsClash(m, x))));

  const queue = term.queue ?? [];
  const waitsFor = (s: TrainingSection) => queue.find(q => q.course_code === s.course_code);
  const othersOf = (e: RegistrationEnrolment) => term.sections.filter(s => s.course_code === e.course_code && s.id !== e.section_id);
  const swapClashes = (e: RegistrationEnrolment, s: TrainingSection) => (s.meetings ?? []).some(m => active.some(x => x.id !== e.id
    && (sectionsById[x.section_id]?.meetings ?? []).some(y => meetingsClash(m, y))));

  const mine = term.sections.filter(s => !mineCourses.has(s.course_code));
  const offered = mine.filter(s => (!filter.q || `${s.course_code} ${s.course_name} ${s.section_code} ${s.lecturer_name || ""}`.toLowerCase().includes(filter.q.trim().toLowerCase()))
    && (!filter.seats || (s.seats_left ?? 1) > 0) && (!filter.noClash || !clashes(s)));
  // One class per course is what a student picks, so the classes of a course stand together.
  const courses = [...new Set(offered.map(s => s.course_code))].map(code => offered.filter(s => s.course_code === code));

  const entries: GridEntry[] = [
    ...active.flatMap(e => (sectionsById[e.section_id]?.meetings ?? []).map(m => ({ id: `${e.id}-${m.id}`, weekday: m.weekday, period_from: m.period_from,
      period_to: m.period_to, title: e.course_name, subtitle: m.room_code }))),
    ...chosen.flatMap(s => (s.meetings ?? []).map(m => ({ id: `new-${s.id}-${m.id}`, weekday: m.weekday, period_from: m.period_from, period_to: m.period_to,
      title: s.course_name ?? s.course_code, subtitle: `${m.room_code} · đang chọn`, candidate: true,
      findings: clashes(s) ? [{ code: "STUDENT_CLASH", level: "BLOCK" as const, message: "Trùng giờ với lớp khác của bạn.", basis: "QĐ 1486 Điều 7.2" }] : [] }))),
  ];

  const toggle = (s: TrainingSection) => setBasket(b => b.includes(s.id) ? b.filter(x => x !== s.id)
    : [...b.filter(x => sectionsById[x]?.course_code !== s.course_code), s.id].slice(0, 10));

  const save = async () => {
    // The server's own preview names every class and the credits after saving, so the card adds nothing to it.
    const done = await write.run(registrationApi.enrol(basket), { title: "Lưu đăng ký?", confirmLabel: "Lưu đăng ký" });
    if (done) { setBasket(now => now.filter(id => !basket.includes(id))); onChanged(); } // a class chosen meanwhile stays chosen
  };
  const cancel = async (e: RegistrationEnrolment) => {
    const done = await write.run(registrationApi.cancel(e.id), {
      title: `Hủy đăng ký ${e.course_name}?`, confirmLabel: "Hủy đăng ký", destructive: true,
      details: [{ label: "Lớp", value: e.section_code }, { label: "Tín chỉ", value: credits(e.credits) }],
    });
    if (done) onChanged();
  };
  const swap = async (e: RegistrationEnrolment, s: TrainingSection) => {
    const done = await write.run(registrationApi.swap(e.id, s.id), { title: `Đổi lớp ${e.course_name}?`, confirmLabel: "Đổi lớp" });
    if (done) { setChanging(""); onChanged(); }
  };
  const wait = async (s: TrainingSection) => {
    const done = await write.run(registrationApi.wait(s.id), { title: `Chờ chỗ lớp ${s.section_code}?`, confirmLabel: "Vào danh sách chờ" });
    if (done) { setChanging(""); onChanged(); }
  };
  const stopWaiting = async (q: WaitingPlace) => {
    const done = await write.run(registrationApi.stopWaiting(q.id), { title: `Thôi chờ lớp ${q.section_code}?`, confirmLabel: "Thôi chờ", destructive: true });
    if (done) onChanged();
  };
  const withdraw = async (event: React.FormEvent, e: RegistrationEnrolment) => {
    event.preventDefault();
    const reason = withdrawing?.reason.trim() ?? "";
    if (reason.length < NOTE_MIN) { setWithdrawing({ id: e.id, reason, error: `Hãy viết lý do, ít nhất ${NOTE_MIN} ký tự.` }); return; }
    const done = await write.run(registrationApi.requestWithdrawal(e.id, reason), {
      title: `Xin rút bớt ${e.course_name}?`, confirmLabel: "Gửi yêu cầu",
      details: [{ label: "Lớp", value: e.section_code }, { label: "Lý do", value: reason }],
    });
    if (done) { setWithdrawing(null); onChanged(); }
  };
  const retract = async (e: RegistrationEnrolment) => {
    const done = await write.run(registrationApi.retractWithdrawal(e.withdrawal_id!), {
      title: `Rút lại yêu cầu rút ${e.course_name}?`, confirmLabel: "Rút lại yêu cầu", details: [{ label: "Lớp", value: e.section_code }],
    });
    if (done) onChanged();
  };
  const retractWish = async (w: RegistrationWish) => {
    const done = await write.run(registrationApi.retractWish(w.id), {
      title: "Rút lại nguyện vọng?", confirmLabel: "Rút lại nguyện vọng", details: [{ label: "Học phần", value: wishName(w) }],
    });
    if (done) wishes.reload();
  };
  const wish = async (event: React.FormEvent) => {
    event.preventDefault();
    const code = wishCourse.trim().toUpperCase();
    if (!code) return;
    const done = await write.run(registrationApi.wish(term.id, code), {
      title: "Gửi nguyện vọng mở lớp?", confirmLabel: "Gửi nguyện vọng", details: [{ label: "Học phần", value: code }, { label: "Học kỳ", value: termName(term) }],
    });
    if (done) { setWishCourse(""); wishes.reload(); }
  };

  const seats = (s: TrainingSection) => s.seats_left == null ? `Sức chứa ${s.capacity}` : s.seats_left <= 0 ? `Hết chỗ (${s.capacity})${s.waiting ? `, ${s.waiting} người chờ` : ""}` : `Còn ${s.seats_left}/${s.capacity} chỗ`;
  /** What a student can do with a full class: wait for it, unless they already wait for one of this course. */
  const fullClass = (s: TrainingSection) => {
    const place = waitsFor(s);
    if (place) return <span className="campus-pill" data-tone={place.section_id === s.id ? "warning" : "neutral"}>{place.section_id === s.id ? `Đang chờ, thứ ${place.position ?? "?"}` : "Hết chỗ"}</span>;
    return <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => wait(s)}>Chờ chỗ<span className="sr-only"> lớp {s.section_code}</span></button>;
  };
  const myWishes = (wishes.data ?? []).filter(w => w.term_id === term.id);
  const done = enrolOpen && active.length > 0 && mine.length === 0; // nothing left to choose
  const notice = open.find(r => r.notice?.text)?.notice?.text;

  return (
    <>
      {open.length ? (
        <div className="campus-alert reg-round" data-tone="info"><CalendarCheck size={18} aria-hidden="true" /><div>
          {open.map(r => <p key={r.id}><strong>{ROUND_KIND_LABEL[r.kind]}</strong> {roundLate(r) ? <>vẫn đang mở. Kế hoạch là đến hết ngày {viDate(r.planned_to)}, nên đợt có thể đóng bất cứ lúc nào.</>
            : <>đang mở, dự kiến đến hết ngày {viDate(r.planned_to)}.</>}</p>)}
          {notice && <p>{notice}</p>}
        </div></div>
      ) : <div role="note" className="campus-alert reg-round"><Info size={18} aria-hidden="true" /><p>Hiện không có đợt nào đang mở cho {termName(term)}. Bạn vẫn xem được các lớp đã đăng ký.</p></div>}
      {term.hold && (
        <div className="campus-alert reg-round" data-tone="warning" role="note" aria-label="Đang dừng đăng ký"><Info size={18} aria-hidden="true" /><div>
          <p><strong>Bạn chưa đăng ký được {termName(term)}</strong> vì học phí nộp muộn so với thời hạn ({term.hold.basis}).</p>
          <p>Lời nhắn của phòng: {term.hold.note}</p>
        </div></div>
      )}
      <div className="reg-columns" data-done={done || undefined}>
        <aside className="reg-side" aria-label="Đăng ký của bạn">
          <CreditBar current={term.credits} adding={adding} limits={limits} />
          <WriteOutcome error={write.error} findings={write.findings} />

          <section className="campus-panel" aria-label="Lớp đã đăng ký">
            <h2>Lớp đã đăng ký{active.length > 0 && <> <small>{active.length} lớp</small></>}</h2>
            {done && <p className="reg-done"><CircleCheck size={18} aria-hidden="true" />Bạn đã đăng ký tất cả học phần đang mở cho ngành và khóa của mình.</p>}
            {active.length === 0 ? <p className="reg-none" data-testid="empty">Bạn chưa đăng ký lớp nào trong {termName(term)}.</p> : (
              <ul className="campus-entries">
                {active.map(e => (
                  <li key={e.id} className="campus-entry" aria-label={e.section_code}>
                    <div className="campus-entry-what">
                      <strong>{e.course_name}</strong>
                      <span>{slots(sectionsById[e.section_id])}</span>
                      <small><Code>{e.section_code}</Code>, {e.credits} tín chỉ{counted(e) ? "" : " (không tính vào tổng)"}</small>
                    </div>
                    {e.withdrawal_status && <span className="campus-pill" data-tone={e.withdrawal_status === "PENDING" ? "warning" : "neutral"}>Rút bớt: {WITHDRAWAL_STATUS_LABEL[e.withdrawal_status].toLowerCase()}</span>}
                    <div className="campus-entry-actions">
                      {e.withdrawal_status === "PENDING" && e.withdrawal_id
                        && <button type="button" className="campus-text-button" disabled={write.busy} onClick={() => retract(e)}>Rút lại yêu cầu<span className="sr-only"> {e.course_name}</span></button>}
                      {enrolOpen && othersOf(e).length > 0 && <button type="button" className="campus-text-button" aria-expanded={changing === e.id} onClick={() => setChanging(changing === e.id ? "" : e.id)}>Đổi lớp<span className="sr-only"> {e.course_name}</span></button>}
                      {enrolOpen && <button type="button" className="campus-text-button" data-tone="danger" disabled={write.busy} onClick={() => cancel(e)}>Hủy đăng ký<span className="sr-only"> {e.course_name}</span></button>}
                      {withdrawOpen && e.withdrawal_status !== "PENDING" && withdrawing?.id !== e.id
                        && <button type="button" className="fluent-btn-secondary" onClick={() => void leaveBy(() => setWithdrawing({ id: e.id, reason: "" }))}>Xin rút bớt<span className="sr-only"> {e.course_name}</span></button>}
                    </div>
                    {changing === e.id && enrolOpen && (
                      <section className="reg-course reg-others" aria-label={`Lớp khác của ${e.course_name}`}>
                        <ul>{othersOf(e).map(s => (
                          <li key={s.id} aria-label={s.section_code}>
                            <div>
                              <strong>{slots(s)}</strong>
                              <span>{[s.section_code, s.lecturer_name || "Chưa có giảng viên", seats(s)].join(" · ")}</span>
                              {swapClashes(e, s) && <span data-tone="danger">Trùng giờ với lớp khác của bạn</span>}
                            </div>
                            {(s.seats_left ?? 1) <= 0 ? fullClass(s)
                              : <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => swap(e, s)}>Đổi sang lớp này<span className="sr-only"> {s.section_code}</span></button>}
                          </li>
                        ))}</ul>
                      </section>
                    )}
                    {withdrawing?.id === e.id && (
                      <form className="campus-entry-form" onSubmit={event => void withdraw(event, e)}>
                        <div className="campus-field">
                          <label htmlFor={`why-${e.id}`}>Lý do rút {e.course_name}</label>
                          <textarea id={`why-${e.id}`} rows={2} autoFocus maxLength={1000} value={withdrawing.reason} aria-invalid={withdrawing.error ? true : undefined} aria-describedby={`why-${e.id}-note`}
                            onChange={ev => setWithdrawing({ id: e.id, reason: ev.target.value })} />
                          {withdrawing.error ? <p id={`why-${e.id}-note`} role="alert" className="campus-field-error">{withdrawing.error}</p>
                            : <small id={`why-${e.id}-note`}>Phòng Đào tạo đọc lý do này để xét yêu cầu.</small>}
                        </div>
                        <div className="campus-entry-actions">
                          <button type="button" className="fluent-btn-secondary" onClick={() => setWithdrawing(null)}>Đóng</button>
                          <button type="submit" className="fluent-btn-primary" disabled={write.busy}>Gửi yêu cầu</button>
                        </div>
                      </form>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {queue.length > 0 && (
              <section aria-label="Danh sách chờ">
                <h3 className="tr-sub">Lớp bạn đang chờ</h3>
                <ul className="campus-entries">{queue.map(q => (
                  <li key={q.id} className="campus-entry" aria-label={`Chờ ${q.section_code}`}>
                    <div className="campus-entry-what"><strong>{q.course_name}</strong><small><Code>{q.section_code}</Code>{q.position ? `, bạn là người thứ ${q.position}` : ""}. Có chỗ thì hệ thống ghi bạn vào lớp và báo ngay.</small></div>
                    <div className="campus-entry-actions"><button type="button" className="campus-text-button" disabled={write.busy} onClick={() => stopWaiting(q)}>Thôi chờ<span className="sr-only"> lớp {q.section_code}</span></button></div>
                  </li>
                ))}</ul>
              </section>
            )}
            {ended.length > 0 && (
              <details className="campus-more">
                <summary>Đã hủy hoặc đã rút ({ended.length})</summary>
                <ul className="campus-entries">{ended.map(e => (
                  <li key={e.id} className="campus-entry" data-muted><div className="campus-entry-what"><strong>{e.course_name}</strong><small><Code>{e.section_code}</Code>, {e.credits} tín chỉ</small></div>
                    <span className="campus-pill" data-tone="neutral">{e.status === "WITHDRAWN" ? "Đã rút" : "Đã hủy"}</span></li>
                ))}</ul>
              </details>
            )}
          </section>
        </aside>
        <div className="reg-main">
          {enrolOpen && !done && (
            <section className="campus-panel" aria-label="Lớp mở cho bạn">
              <h2>Lớp mở cho ngành và khóa của bạn{mine.length > 0 && <> <small>{new Set(mine.map(s => s.course_code)).size} học phần</small></>}</h2>
              {mine.length > 0 && <div className="reg-filter" role="search" aria-label="Lọc lớp">
                <label className="reg-search"><Search size={18} aria-hidden="true" /><span className="sr-only">Tìm lớp</span>
                  <input type="search" value={filter.q} onChange={e => setFilter({ ...filter, q: e.target.value })} placeholder="Tên học phần, mã hoặc giảng viên" /></label>
                <div className="campus-filter-chips">
                  <button type="button" aria-pressed={filter.seats} onClick={() => setFilter({ ...filter, seats: !filter.seats })}>Còn chỗ</button>
                  <button type="button" aria-pressed={filter.noClash} onClick={() => setFilter({ ...filter, noClash: !filter.noClash })}>Không trùng lịch</button>
                </div>
              </div>}
              {courses.length === 0 ? (
                <p className="reg-none" data-testid="empty">{mine.length === 0 ? "Bạn đã đăng ký tất cả học phần đang mở cho ngành và khóa của mình." : "Không có lớp nào khớp. Hãy bỏ bớt điều kiện lọc."}</p>
              ) : courses.map(([first, ...rest]) => (
                <section key={first.course_code} className="reg-course" aria-label={first.course_name}>
                  <h3>{first.course_name}<small> {first.course_code}{first.credits != null && `, ${first.credits} tín chỉ`}</small></h3>
                  <ul>
                    {[first, ...rest].map(s => {
                      const picked = basket.includes(s.id), full = (s.seats_left ?? 1) <= 0, clash = clashes(s);
                      return (
                        <li key={s.id} aria-label={s.section_code} data-picked={picked || undefined} data-clash={clash || undefined}>
                          <div>
                            <strong>{slots(s)}</strong>
                            <span>{[s.section_code, s.lecturer_name || "Chưa có giảng viên", seats(s)].join(" · ")}</span>
                            {clash && <span data-tone="danger">Trùng giờ với lớp khác của bạn</span>}
                          </div>
                          {full && !picked ? fullClass(s) : (
                            <button type="button" className={picked ? "fluent-btn-primary" : "fluent-btn-secondary"} aria-pressed={picked} onClick={() => toggle(s)}>
                              {picked ? "Bỏ chọn" : "Chọn"}<span className="sr-only"> lớp {s.section_code}</span></button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ))}
            </section>
          )}

          {enrolOpen && periods.length > 0 && chosen.length > 0 && (
            <section className="campus-panel" aria-label="Lịch xem thử">
              <h2>Lịch tuần nếu lưu các lớp đang chọn</h2>
              <div className="reg-grid"><WeekGrid label="Lịch tuần xem thử" periods={periods} entries={entries} days={entries.some(e => e.weekday === 6) ? 7 : 6} /></div>
              <ul className="reg-days">
                {WEEKDAY_LABEL.map((day, weekday) => {
                  const here = entries.filter(e => e.weekday === weekday).sort((x, y) => x.period_from - y.period_from);
                  return here.length > 0 && (
                    <li key={day}><strong>{day}</strong><ul>{here.map(e => (
                      <li key={e.id} data-candidate={e.candidate || undefined} data-clash={!!e.findings?.length || undefined}>
                        <span>{time(e)}</span><div>{e.title}<small>{e.findings?.length ? "Trùng giờ" : e.subtitle}</small></div></li>
                    ))}</ul></li>
                  );
                })}
              </ul>
            </section>
          )}

          {(wishOpen || myWishes.length > 0) && (
            <section className="campus-panel" aria-label="Nguyện vọng mở lớp">
              <h2>Nguyện vọng mở lớp</h2>
              {wishOpen && (
                <form className="reg-wish" onSubmit={wish} aria-label="Gửi nguyện vọng">
                  <div className="campus-field">
                    <label htmlFor="reg-wish">Mã học phần muốn học</label>
                    <input id="reg-wish" required maxLength={20} autoCapitalize="characters" autoComplete="off" value={wishCourse} onChange={e => setWishCourse(e.target.value)} placeholder="Ví dụ: IT3090" />
                  </div>
                  <button type="submit" className="fluent-btn-primary" disabled={write.busy}>Gửi nguyện vọng</button>
                </form>
              )}
              {wishes.error && <div role="alert" className="campus-alert" data-tone="danger"><p>{wishes.error}</p></div>}
              {myWishes.length > 0 && (
                <ul className="campus-entries">{myWishes.map(w => (
                  <li key={w.id} className="campus-entry"><div className="campus-entry-what"><strong>{w.course_name || w.course_code}</strong>{w.course_name && <small>{w.course_code}</small>}</div>
                    <span className="campus-pill" data-tone={w.status === "FULFILLED" ? "success" : w.status === "OPEN" ? "warning" : "neutral"}>{WISH_STATUS_LABEL[w.status]}</span>
                    {w.status === "OPEN" && <div className="campus-entry-actions"><button type="button" className="campus-text-button" disabled={write.busy} onClick={() => retractWish(w)}>Rút lại<span className="sr-only"> nguyện vọng {wishName(w)}</span></button></div>}</li>
                ))}</ul>
              )}
            </section>
          )}
        </div>
      </div>

      {enrolOpen && basket.length > 0 && (
        <div className="reg-bar" role="region" aria-label="Lớp đang chọn">
          <p><strong>{basket.length} lớp đang chọn</strong> <span>thêm {credits(adding)} tín chỉ</span></p>
          <button type="button" className="fluent-btn-secondary" onClick={() => setBasket([])}>Bỏ hết</button>
          <button type="button" className="fluent-btn-primary" disabled={write.busy} onClick={save}>Lưu đăng ký</button>
        </div>
      )}
    </>
  );
}
