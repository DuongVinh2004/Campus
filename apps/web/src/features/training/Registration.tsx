"use client";

// Sinh viên, /registration (plan section 7; QĐ 1486 Điều 7; ST tr. 26-27): the credit bar (current / minimum / maximum),
// the sections offered to the student's programme and cohort with filters, a basket previewed on the week grid, "Lưu
// đăng ký" (preview, confirm card, Idempotency-Key), cancelling within the round, withdrawal requests in the withdrawal
// round and wishes in the wish round. The rules run on the server; a BLOCK finding (credits above the maximum, full
// section, clash...) refuses the save and is shown with its clause.
import React, { useEffect, useMemo, useState } from "react";
import {
  MEETING_KIND_LABEL, ROUND_KIND_LABEL, WEEKDAY_LABEL, WITHDRAWAL_STATUS_LABEL, WISH_STATUS_LABEL, viDate,
  type Meeting, type TrainingSection,
} from "@/lib/training-api";
import { openRounds, registrationApi, type CreditLimits, type RegistrationEnrolment, type RegistrationTerm } from "@/lib/registration-api";
import { Empty, Forbidden, Loading, LoadError, NOTE_MIN, SimulatedNote, useLoad, useTrainingWrite, WriteOutcome } from "./shared";
import { WeekGrid, type GridEntry } from "./WeekGrid";

const counted = (e: { counts_toward_credits?: boolean | number }) => e.counts_toward_credits === undefined || !!e.counts_toward_credits;

export function CreditBar({ current, adding = 0, limits }: { current: number; adding?: number; limits: CreditLimits | null }) {
  const total = current + adding;
  if (!limits) {
    return <p className="campus-card text-sm" data-testid="credit-bar">Đang đăng ký {total} tín chỉ. Chưa xác định được chương trình đào tạo nên chưa có giới hạn tín chỉ.</p>;
  }
  const scale = Math.max(limits.maximum, total) || 1;
  const state = total > limits.maximum ? "above" : total < limits.minimum ? "below" : "ok";
  const fmt = (n: number) => n.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
  return (
    <section className="campus-card space-y-1 text-sm" aria-label="Tín chỉ đăng ký" data-testid="credit-bar" data-state={state}>
      <p><strong>{fmt(total)}</strong> tín chỉ{adding ? ` (đã lưu ${fmt(current)}, đang chọn thêm ${fmt(adding)})` : ""} · tối thiểu {fmt(limits.minimum)} · tối đa {fmt(limits.maximum)}
        {limits.basis && <span className="opacity-75"> ({limits.basis})</span>}</p>
      <div role="meter" aria-label="Số tín chỉ so với giới hạn" aria-valuemin={0} aria-valuemax={limits.maximum} aria-valuenow={total}
        aria-valuetext={`${fmt(total)} trên tối đa ${fmt(limits.maximum)} tín chỉ`} className="relative h-3 rounded-full bg-[var(--bg-subtle,rgba(0,0,0,0.08))]">
        <div className={`h-3 rounded-full ${state === "above" ? "bg-red-500" : state === "below" ? "bg-amber-500" : "bg-green-600"}`} style={{ width: `${Math.min(100, (total / scale) * 100)}%` }} />
        <span aria-hidden="true" className="absolute top-0 h-3 w-0.5 bg-black/60" style={{ left: `${(limits.minimum / scale) * 100}%` }} />
      </div>
      {state === "above" && <p className="text-red-700 dark:text-red-300">Vượt mức tối đa: lưu đăng ký sẽ bị chặn (CREDITS_ABOVE_MAX).</p>}
      {state === "below" && <p className="text-amber-700 dark:text-amber-300">Dưới mức tối thiểu: được lưu nhưng sẽ có tên trong danh sách khi đóng đợt (CREDITS_BELOW_MIN).</p>}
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
  if (current.loading) return <Loading label="Đang tải đăng ký học phần…" />;
  if (current.error) return <LoadError message={current.error} onRetry={current.reload} />;
  const data = current.data!;
  const term = terms.find(t => t.id === termId);
  return (
    <div className="space-y-4">
      <SimulatedNote />
      <p className="text-sm">Sinh viên {data.student_code}{data.class_code ? ` · lớp ${data.class_code}` : ""}
        {data.program ? ` · ${data.program.program_code} ${data.program.cohort}${data.program.name ? ` (${data.program.name})` : ""}` : " · chưa xác định chương trình đào tạo"}</p>
      {terms.length === 0 ? <Empty>Chưa có học kỳ nào công bố thời khóa biểu.</Empty> : (
        <>
          {terms.length > 1 && (
            <label className="text-sm">Học kỳ<select value={termId} onChange={e => setTermId(e.target.value)}>
              {terms.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
          )}
          {term && <TermRegistration key={term.id} term={term} limits={data.limits} onChanged={current.reload} />}
        </>
      )}
    </div>
  );
}

function TermRegistration({ term, limits, onChanged }: { term: RegistrationTerm; limits: CreditLimits | null; onChanged: () => void }) {
  const write = useTrainingWrite();
  const [basket, setBasket] = useState<string[]>([]);
  const [filter, setFilter] = useState({ q: "", seats: false, noClash: false });
  const [withdrawing, setWithdrawing] = useState<{ id: string; reason: string } | null>(null);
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
  const clockRange = (m: Meeting) => {
    const starts = periods[m.period_from - 1]?.starts, ends = periods[m.period_to - 1]?.ends;
    return starts && ends ? ` (${starts}–${ends})` : "";
  };
  const sectionsById = useMemo(() => Object.fromEntries(term.sections.map(s => [s.id, s])), [term.sections]);
  const active = term.enrolments.filter(e => e.status === "ACTIVE");
  const mineCourses = new Set(active.map(e => e.course_code));
  const mineMeetings = active.flatMap(e => sectionsById[e.section_id]?.meetings ?? []);
  const chosen = basket.map(id => sectionsById[id]).filter((s): s is TrainingSection => !!s);
  const adding = chosen.reduce((n, s) => n + (s.credits ?? 0), 0);
  const clashes = (s: TrainingSection) => (s.meetings ?? []).some(m => mineMeetings.some(x => meetingsClash(m, x))
    || chosen.filter(c => c.id !== s.id).some(c => (c.meetings ?? []).some(x => meetingsClash(m, x))));

  const offered = term.sections.filter(s => !mineCourses.has(s.course_code)
    && (!filter.q || `${s.course_code} ${s.course_name} ${s.section_code} ${s.lecturer_name ?? ""}`.toLowerCase().includes(filter.q.toLowerCase()))
    && (!filter.seats || (s.seats_left ?? 1) > 0) && (!filter.noClash || !clashes(s)));

  const entries: GridEntry[] = [
    ...active.flatMap(e => (sectionsById[e.section_id]?.meetings ?? []).map(m => ({ id: `${e.id}-${m.id}`, weekday: m.weekday, period_from: m.period_from,
      period_to: m.period_to, title: `${e.course_code} ${e.section_code}`, subtitle: `${m.room_code} · ${MEETING_KIND_LABEL[m.kind]}` }))),
    ...chosen.flatMap(s => (s.meetings ?? []).map(m => ({ id: `new-${s.id}-${m.id}`, weekday: m.weekday, period_from: m.period_from, period_to: m.period_to,
      title: `${s.course_code} ${s.section_code} (đang chọn)`, subtitle: m.room_code, candidate: true,
      findings: clashes(s) ? [{ code: "STUDENT_CLASH", level: "BLOCK" as const, message: "Trùng giờ với lớp khác của bạn.", basis: "QĐ 1486 Điều 7.2" }] : [] }))),
  ];

  const toggle = (s: TrainingSection) => setBasket(b => b.includes(s.id) ? b.filter(x => x !== s.id)
    : [...b.filter(x => sectionsById[x]?.course_code !== s.course_code), s.id].slice(0, 10));

  const save = async () => {
    const done = await write.run(registrationApi.enrol(basket), {
      title: "Lưu đăng ký?", confirmLabel: "Lưu đăng ký",
      details: [{ label: "Lớp", value: chosen.map(s => `${s.course_code} ${s.section_code}`).join(", ") },
        { label: "Tín chỉ sau khi lưu", value: `${term.credits + adding}${limits ? ` (giới hạn ${limits.minimum}–${limits.maximum})` : ""}` }],
    });
    if (done) { setBasket([]); onChanged(); }
  };
  const cancel = async (e: RegistrationEnrolment) => {
    const done = await write.run(registrationApi.cancel(e.id), {
      title: "Hủy đăng ký lớp này?", confirmLabel: "Hủy đăng ký", destructive: true,
      details: [{ label: "Lớp", value: `${e.course_code} ${e.section_code} · ${e.course_name}` }, { label: "Tín chỉ", value: String(e.credits) }],
    });
    if (done) onChanged();
  };
  const withdraw = async (e: RegistrationEnrolment) => {
    if (!withdrawing || withdrawing.reason.trim().length < NOTE_MIN) return;
    const done = await write.run(registrationApi.requestWithdrawal(e.id, withdrawing.reason.trim()), {
      title: "Gửi yêu cầu rút bớt học phần?", confirmLabel: "Gửi yêu cầu",
      description: "Phòng Đào tạo xử lý và báo kết quả cho bạn.",
      details: [{ label: "Lớp", value: `${e.course_code} ${e.section_code}` }, { label: "Lý do", value: withdrawing.reason.trim() }],
    });
    if (done) { setWithdrawing(null); onChanged(); }
  };
  const wish = async (event: React.FormEvent) => {
    event.preventDefault();
    const code = wishCourse.trim().toUpperCase();
    if (!code) return;
    const done = await write.run(registrationApi.wish(term.id, code), {
      title: "Gửi nguyện vọng mở lớp?", confirmLabel: "Gửi nguyện vọng", details: [{ label: "Học phần", value: code }, { label: "Học kỳ", value: term.name }],
    });
    if (done) { setWishCourse(""); wishes.reload(); }
  };

  return (
    <div className="space-y-4">
      <section className="text-sm" aria-label="Các đợt">
        {open.length ? <p>Đang mở: {open.map(r => `${ROUND_KIND_LABEL[r.kind]} (đến ${viDate(r.planned_to)})`).join("; ")}{open.find(r => r.notice?.text) ? ` · ${open.find(r => r.notice?.text)!.notice!.text}` : ""}</p>
          : <p role="note">Hiện không có đợt nào đang mở cho {term.name}; bạn chỉ xem được đăng ký của mình.</p>}
      </section>
      <CreditBar current={term.credits} adding={adding} limits={limits} />
      <WriteOutcome error={write.error} findings={write.findings} />

      <section className="campus-card space-y-2" aria-label="Lớp đã đăng ký">
        <h2 className="text-base font-semibold">Đăng ký của tôi</h2>
        {term.enrolments.length === 0 ? <p className="text-sm" data-testid="empty">Bạn chưa đăng ký lớp nào trong {term.name}.</p> : (
          <table className="campus-table w-full text-sm">
            <thead><tr><th>Lớp</th><th>Học phần</th><th>TC</th><th>Trạng thái</th><th /></tr></thead>
            <tbody>{term.enrolments.map(e => (
              <tr key={e.id}><td>{e.section_code}</td><td>{e.course_code} {e.course_name}</td><td>{e.credits}{counted(e) ? "" : " (không tính)"}</td>
                <td>{e.status === "ACTIVE" ? "Đã đăng ký" : e.status === "WITHDRAWN" ? "Đã rút" : "Đã hủy"}
                  {e.withdrawal_status && <span className="block text-xs">Rút bớt: {WITHDRAWAL_STATUS_LABEL[e.withdrawal_status]}</span>}</td>
                <td>{e.status === "ACTIVE" && (
                  <div className="flex flex-wrap items-center gap-1">
                    {enrolOpen && <button type="button" className="fluent-btn-secondary" disabled={write.busy} onClick={() => cancel(e)}>Hủy đăng ký</button>}
                    {withdrawOpen && e.withdrawal_status !== "PENDING" && (withdrawing?.id === e.id ? (
                      <>
                        <input aria-label={`Lý do rút ${e.course_code}`} value={withdrawing.reason} placeholder={`Lý do (ít nhất ${NOTE_MIN} ký tự)`}
                          onChange={ev => setWithdrawing({ id: e.id, reason: ev.target.value })} />
                        <button type="button" className="fluent-btn-secondary" disabled={write.busy || withdrawing.reason.trim().length < NOTE_MIN} onClick={() => withdraw(e)}>Gửi</button>
                      </>
                    ) : <button type="button" className="fluent-btn-secondary" onClick={() => setWithdrawing({ id: e.id, reason: "" })}>Xin rút bớt</button>)}
                  </div>
                )}</td></tr>
            ))}</tbody>
          </table>
        )}
      </section>

      {enrolOpen && (
        <section className="campus-card space-y-2" aria-label="Lớp mở cho bạn">
          <h2 className="text-base font-semibold">Lớp mở cho ngành và khóa của bạn</h2>
          <div className="flex flex-wrap items-end gap-3 text-sm" role="search" aria-label="Lọc lớp">
            <label>Tìm<input value={filter.q} onChange={e => setFilter({ ...filter, q: e.target.value })} placeholder="Mã, tên học phần, giảng viên" /></label>
            <label className="flex items-center gap-1"><input type="checkbox" checked={filter.seats} onChange={e => setFilter({ ...filter, seats: e.target.checked })} />Còn chỗ</label>
            <label className="flex items-center gap-1"><input type="checkbox" checked={filter.noClash} onChange={e => setFilter({ ...filter, noClash: e.target.checked })} />Không trùng lịch</label>
          </div>
          {offered.length === 0 ? <p className="text-sm" data-testid="empty">Không có lớp nào khớp.</p> : (
            <table className="campus-table w-full text-sm">
              <thead><tr><th>Lớp</th><th>Học phần</th><th>TC</th><th>Lịch</th><th>Giảng viên</th><th>Chỗ</th><th /></tr></thead>
              <tbody>{offered.map(s => {
                const inBasket = basket.includes(s.id);
                return (
                  <tr key={s.id} data-clash={clashes(s) || undefined}><td>{s.section_code}</td><td>{s.course_code} {s.course_name}</td><td>{s.credits ?? "—"}</td>
                    <td>{(s.meetings ?? []).map(m => `${WEEKDAY_LABEL[m.weekday]} tiết ${m.period_from}–${m.period_to}${clockRange(m)}, ${m.room_code}`).join("; ") || "—"}
                      {clashes(s) && <span className="block text-xs text-red-700 dark:text-red-300">Trùng giờ với lớp khác của bạn</span>}</td>
                    <td>{s.lecturer_name ?? "—"}</td><td>{s.seats_left == null ? `sức chứa ${s.capacity}` : s.seats_left <= 0 ? `hết chỗ (${s.capacity})` : `còn ${s.seats_left}/${s.capacity} chỗ`}</td>
                    <td><button type="button" className={inBasket ? "fluent-btn-primary" : "fluent-btn-secondary"} aria-pressed={inBasket}
                      disabled={!inBasket && (s.seats_left ?? 1) <= 0} onClick={() => toggle(s)}>{inBasket ? "Bỏ chọn" : "Chọn"}</button></td></tr>
                );
              })}</tbody>
            </table>
          )}
          {periods.length > 0 && (entries.length > 0) && (
            <WeekGrid label="Lịch tuần xem thử" periods={periods} entries={entries} />
          )}
          <div className="flex items-center gap-2">
            <button type="button" className="fluent-btn-primary" disabled={!basket.length || write.busy} onClick={save}>Lưu đăng ký</button>
            <span className="text-sm">{basket.length ? `${basket.length} lớp đang chọn, ${adding} tín chỉ` : "Chọn lớp rồi bấm Lưu đăng ký."}</span>
          </div>
        </section>
      )}

      {(wishOpen || (wishes.data ?? []).some(w => w.term_id === term.id)) && (
        <section className="campus-card space-y-2" aria-label="Nguyện vọng mở lớp">
          <h2 className="text-base font-semibold">Nguyện vọng mở lớp</h2>
          {wishOpen && (
            <form className="flex flex-wrap items-end gap-2 text-sm" onSubmit={wish} aria-label="Gửi nguyện vọng">
              <label>Mã học phần<input required value={wishCourse} onChange={e => setWishCourse(e.target.value)} placeholder="Mã học phần cần mở lớp" /></label>
              <button type="submit" className="fluent-btn-secondary" disabled={write.busy}>Gửi nguyện vọng</button>
            </form>
          )}
          {wishes.loading ? <p role="status">Đang tải nguyện vọng…</p> : wishes.error ? <p role="alert">{wishes.error}</p> : (
            <ul className="text-sm">{(wishes.data ?? []).filter(w => w.term_id === term.id).map(w => <li key={w.id}>{w.course_code}: {WISH_STATUS_LABEL[w.status]}</li>)}</ul>
          )}
        </section>
      )}
    </div>
  );
}
