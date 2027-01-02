"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "@/components/shared/PageLink";
import {
  ArrowRight, ArrowUp, Award, BookOpen, Building2, CalendarDays, ChartColumn, CircleCheck, CalendarCheck2, CalendarPlus, ClipboardCheck, ClipboardList, FilePlus2, FolderOpen, LayoutDashboard,
  ContactRound, FileCheck2, MapPin, SquarePen, Megaphone, School, Settings2, ShieldCheck, UsersRound, type LucideIcon,
} from "lucide-react";
import { AppShell } from "../../components/AppShell";
import { MascotHead } from "../../components/brand/Mascot";
import { toneOf } from "../../components/brand/page-mark";
import { TopicIcon } from "../../components/brand/topics";
import { FeatureGate, useNavEnabled, usePageOpen } from "../../lib/features";
import { NAV_FEATURE } from "../../lib/feature-registry.generated";
import { useLanguage, useT, type MessageKey } from "../../lib/i18n";
import { weekdayName } from "../../lib/vn-date";
import { scheduleApi, ticketsApi, type ScheduleItem, type Ticket } from "../../lib/campus-ops-api";
import { markAsk } from "../../lib/ask-handoff";
import { vnDaysUntil, vnMondayEpoch } from "../../lib/exam-season";
import { SCHEDULE_TIME_ZONE, vnDayMonth, vnTimeRange } from "../../lib/schedule-time";
import { plainName } from "../../lib/person-name";
import { useShellActor, useShellRole } from "../../lib/shell-actor";
import { STARTER_GROUPS } from "../chat/starters";
import { DESKS, loadDesk, type Desk, type DeskLoad } from "./desks";
import { HeroFigures, HeroNext, HeroSignIn } from "./HeroSide";
import { LoadProblem, Rows, useFlagsSettled, useLoaded, type Loaded } from "./loaded";
import { AnnouncementsHomeCard } from "../announcements/AnnouncementsHomeCard";
import { TodayTasks } from "../proactive/TodayTasks";
import { WaitingPanel } from "../records/WaitingPanel";
import { Code } from "@/components/shared/Code";
import { CaseStatus } from "../tickets/CaseStatus";

const WINDOW_DAYS = 30; // the same window as the schedule page's "Sắp tới" panel
const NEXT_SHOWN = 4;
const CASES_SHOWN = 3;
const OPEN_CASES = ["NEED_INFO", "IN_REVIEW", "SUBMITTED"];

type Shortcut = { feature: string; label: MessageKey; href: string; icon: LucideIcon };
// What the page is for, under its name when there is room.
const HINTS: Record<string, MessageKey> = {
  services: "today.hint.services", rooms: "today.hint.rooms", learning: "today.hint.learning", policySimulator: "today.hint.policy", schedule: "today.hint.schedule",
  announcements: "today.hint.news", staff: "today.hint.staff", announcementsManage: "today.hint.compose", admin: "today.hint.admin", knowledge: "today.hint.sources",
  documents: "today.hint.documents", training: "today.hint.training", trainingApprovals: "today.hint.approvals",
  classes: "today.hint.classes", grades: "today.hint.grades", gradeApprovals: "today.hint.gradeApprovals", studentRecords: "today.hint.records", overview: "today.hint.overview",
};
const SHORTCUTS_SHOWN = 4; // the first of these that are switched on
const CLASSES: Shortcut = { feature: "classes", label: "nav.classes", href: "/classes", icon: UsersRound };
const SHORTCUTS: Record<string, Shortcut[]> = {
  student: [
    { feature: "services", label: "nav.servicesAcademic", href: "/services", icon: ClipboardList },
    { feature: "learning", label: "nav.learning", href: "/learning", icon: BookOpen },
    CLASSES,
    { feature: "grades", label: "nav.grades", href: "/grades", icon: Award },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
    { feature: "policySimulator", label: "nav.policySimulator", href: "/policy/simulator", icon: ShieldCheck },
  ],
  lecturer: [
    CLASSES,
    { feature: "learning", label: "nav.learning", href: "/learning", icon: BookOpen },
    { feature: "schedule", label: "rooms4.23", href: "/schedule", icon: CalendarDays },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
    { feature: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone },
  ],
  staff: [
    { feature: "staff", label: "nav.staffQueue", href: "/staff", icon: LayoutDashboard },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
    { feature: "announcementsManage", label: "nav.announcementsManage", href: "/announcements/manage", icon: SquarePen },
    { feature: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone },
  ],
  admin: [
    { feature: "admin", label: "nav.adminOverview", href: "/admin", icon: Settings2 },
    { feature: "knowledge", label: "nav.knowledgeSources", href: "/knowledge/sources", icon: BookOpen },
    { feature: "documents", label: "nav.documents", href: "/knowledge/documents", icon: FilePlus2 },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
  ],
  training: [
    { feature: "training", label: "nav.training", href: "/training", icon: School },
    { feature: "gradeApprovals", label: "nav.gradeApprovals", href: "/grades/approvals", icon: FileCheck2 },
    { feature: "studentRecords", label: "nav.studentRecords", href: "/student-records", icon: ContactRound },
    { feature: "learning", label: "nav.learning", href: "/learning", icon: BookOpen },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
    { feature: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone },
  ],
  board: [
    { feature: "overview", label: "nav.overview", href: "/overview", icon: ChartColumn },
    { feature: "trainingApprovals", label: "nav.trainingApprovals", href: "/training/approvals", icon: ClipboardCheck },
    { feature: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2 },
    { feature: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone },
  ],
  contributor: [
    { feature: "documents", label: "nav.documents", href: "/knowledge/documents", icon: FilePlus2 },
    { feature: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone },
  ],
  guest: [
    { feature: "services", label: "nav.servicesAcademic", href: "/services", icon: ClipboardList },
    { feature: "policySimulator", label: "nav.policySimulator", href: "/policy/simulator", icon: ShieldCheck },
  ],
};

// Three of the assistant's own starter questions, each known to have an answer in the sources.
const QUESTIONS: { label: MessageKey; prompt: string }[] = [
  { label: "chat.starter.q1", prompt: "Tôi cần tra học phí CNTT theo khóa và chương trình" },
  { label: "chat.starter.q4", prompt: "Khối lượng đăng ký tối thiểu và tối đa trong một học kỳ là bao nhiêu?" },
  { label: "chat.starter.q2", prompt: "Sinh viên khuyết tật cần giấy tờ gì để được miễn học phí?" },
];

/** "Thắng" from "Trịnh Quang Thắng": people are greeted by their given name, the last word of a Vietnamese name. */
const givenName = (name: string) => plainName(name).split(" ").pop() || name;
const clock = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: SCHEDULE_TIME_ZONE, hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

/** The person's next lessons, exams and own events, each with its date and how far away it is. */
export function NextUp({ schedule, onRetry, now }: { schedule: Loaded<ScheduleItem[]>; onRetry: () => void; now: number }) {
  const t = useT();
  const items = schedule.state === "ready" ? schedule.value : [];
  return (
    <section className="campus-panel today-panel" aria-labelledby="today-next-title">
      <header><h2 id="today-next-title">{t("today.next")}</h2><Link href="/schedule" className="today-link">{t("today.nextAll")}<ArrowRight size={16} aria-hidden="true" /></Link></header>
      {schedule.state === "loading" && <><p role="status" className="sr-only">{t("today.nextLoading")}</p><Rows n={3} /></>}
      {schedule.state === "error" && <LoadProblem text={t("today.nextError")} onRetry={onRetry} />}
      {schedule.state === "ready" && items.length === 0 && <div className="today-empty" data-quiet><CalendarCheck2 size={20} aria-hidden="true" /><p>{t("today.nextHere")}</p><Link href="/schedule?add=1" className="fluent-btn-secondary"><CalendarPlus size={18} aria-hidden="true" />{t("quick.addEvent")}</Link></div>}
      {items.length > 0 && (
        <ul className="today-next">
          {items.slice(0, NEXT_SHOWN).map((item) => {
            const days = vnDaysUntil(item.starts_at, now);
            const running = new Date(item.starts_at).getTime() <= now && new Date(item.ends_at).getTime() > now;
            return (
              <li key={item.id} data-kind={item.kind} data-testid={`today-next-${item.id}`}>
                <span className="campus-date-chip"><small>{weekdayName(item.starts_at, t)}</small><strong>{vnDayMonth(item.starts_at)}</strong></span>
                <span className="today-what">
                  <strong>{item.course_name}</strong>
                  <span>
                    {vnTimeRange(item.starts_at, item.ends_at)}
                    {item.location_label && <span className="today-place"><MapPin size={16} aria-hidden="true" /><Code>{item.location_label}</Code></span>}
                  </span>
                </span>
                <span className="today-when">{running ? t("today.now") : days <= 0 ? t("today.isToday") : days === 1 ? t("today.tomorrow") : t("today.inDays", { n: days })}</span>
              </li>
            );
          })}
        </ul>
      )}
      {items.length > 0 && <footer><small>{t("today.simulated")}</small></footer>}
    </section>
  );
}

function OpenCases() {
  const t = useT();
  const load = useCallback(() => ticketsApi.mine().then(r => r.items), []);
  const [cases, retry] = useLoaded<Ticket[]>(load, true);
  const open = cases.state === "ready"
    ? cases.value.filter(item => OPEN_CASES.includes(item.status)).sort((a, b) => Number(b.status === "NEED_INFO") - Number(a.status === "NEED_INFO")
      || Number(!!b.overdue) - Number(!!a.overdue) || OPEN_CASES.indexOf(a.status) - OPEN_CASES.indexOf(b.status) || b.updated_at.localeCompare(a.updated_at))
    : [];
  return (
    <section className="campus-panel today-panel" aria-labelledby="today-cases-title">
      <header><h2 id="today-cases-title">{t("today.cases")}</h2><Link href="/tickets" className="today-link" aria-label={t("today.casesAll")}>{t("today.all")}<ArrowRight size={16} aria-hidden="true" /></Link></header>
      {cases.state === "loading" && <Rows n={2} />}
      {cases.state === "error" && <LoadProblem text={t("today.casesError")} onRetry={retry} />}
      {cases.state === "ready" && open.length === 0 && (
        <div className="today-empty" data-quiet><FolderOpen size={20} aria-hidden="true" /><p>{t("today.casesEmpty")}</p><Link href="/services" className="fluent-btn-secondary"><FilePlus2 size={18} aria-hidden="true" />{t("today.casesNew")}</Link></div>
      )}
      {open.length > 0 && (
        <ul className="today-rows">
          {open.slice(0, CASES_SHOWN).map(item => (
            <li key={item.id}>
              <Link href={`/tickets?id=${encodeURIComponent(item.id)}`}>
                <FolderOpen size={20} aria-hidden="true" />
                <span><strong>{item.title}</strong><small>{item.code} · {t("today.updated", { date: vnDayMonth(item.updated_at) })}</small></span>
                {/* The same word as on the page of the cases. What the student has to do comes before who is late. */}
                {item.overdue && item.status !== "NEED_INFO" ? <span className="campus-pill" data-tone="danger">{t("stx.15")}</span> : <CaseStatus status={item.status} />}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const Mark = ({ of: Icon }: { of: LucideIcon }) => <Icon size={20} aria-hidden="true" />;

/** What the desk should start with, each row opening the thing itself. */
function DeskWork({ desk, load, onRetry }: { desk: Desk; load: Loaded<DeskLoad>; onRetry: () => void }) {
  const t = useT();
  if (desk.quiet && load.state === "ready" && load.value.items.length === 0) return null;
  return (
    <section className="campus-panel today-panel" aria-labelledby="today-queue-title">
      <header><h2 id="today-queue-title">{t(desk.work)}</h2><Link href={desk.href} className="today-link">{t(desk.open)}<ArrowRight size={16} aria-hidden="true" /></Link></header>
      {load.state === "loading" && <Rows n={3} />}
      {load.state === "error" && <LoadProblem text={t(desk.error)} onRetry={onRetry} />}
      {load.state === "ready" && load.value.items.length === 0 && <p className="today-empty"><CircleCheck size={20} aria-hidden="true" />{t("today.workNone")}</p>}
      {load.state === "ready" && load.value.items.length > 0 && (
        <ul className="today-rows">
          {load.value.items.map(item => (
            <li key={item.id}>
              <Link href={item.href}>
                <Mark of={item.icon ?? desk.icon} />
                <span><strong>{item.title}</strong><small>{item.detail}</small></span>
                {item.tag && <span className="campus-pill" data-tone={item.late ? "danger" : undefined}>{item.tag}</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TodayContent() {
  const { language, t } = useLanguage();
  const actor = useShellActor();
  const shellRole = useShellRole();
  const role = shellRole ?? "guest";
  const enabled = useNavEnabled(NAV_FEATURE);
  const signedIn = !!actor?.loaded && actor.roles.length > 0;
  const guest = !!actor?.loaded && !signedIn;
  const asking = !!actor && !actor.loaded;
  const person = role === "student" || role === "lecturer";
  const desk = signedIn ? DESKS.find(item => item.roles.some(name => actor.roles.includes(name)) && enabled(item.feature)) : undefined;
  const timetable = signedIn && person && enabled("schedule");
  const settled = useFlagsSettled();
  const chat = usePageOpen()("/chat");
  // Both the account and the switches decide what stands here; nothing is drawn that the second answer would move.
  const unknown = (shellRole === null && asking) || !settled;
  const deskUnknown = signedIn && !person && !settled;
  const held = <span className="campus-skeleton today-held" aria-hidden="true" />; // the place of a card that may be switched on
  const [now, setNow] = useState(0);
  useEffect(() => setNow(Date.now()), []);
  const [classWork, setClassWork] = useState(false); // something waits in the classes, so "nothing to do today" would be wrong
  const foundClassWork = useCallback(() => setClassWork(true), []);
  const classPanel = (person || role === "training") && enabled("classes") && <WaitingPanel onFound={foundClassWork} own={role === "training"} scheduled={timetable} />;

  const loadSchedule = useCallback(() => {
    const at = Date.now();
    // From Monday, so the week on the blue card is whole; the list and the sentence only take what is still ahead.
    return scheduleApi.list(new Date(vnMondayEpoch(at)).toISOString(), new Date(at + WINDOW_DAYS * 86_400_000).toISOString())
      .then(r => (r.items ?? []).slice().sort((a, b) => a.starts_at.localeCompare(b.starts_at)));
  }, []);
  const [entries, retrySchedule] = useLoaded(loadSchedule, timetable);
  const schedule = useMemo<Loaded<ScheduleItem[]>>(() => (entries.state === "ready"
    ? { state: "ready", value: entries.value.filter(item => new Date(item.ends_at).getTime() > Date.now()) } : entries), [entries]);
  const classesOn = enabled("classes"), overviewOn = enabled("overview");
  const [work, retryDesk] = useLoaded(useCallback(() => loadDesk(desk!, { classes: classesOn, overview: overviewOn }), [desk, classesOn, overviewOn]), !!desk && settled); // called only when there is a desk

  const summary = (() => {
    if (guest) return t("today.guest");
    // One sentence, once: nothing stands here for a moment and then says something else.
    if (asking || (timetable && schedule.state === "loading") || deskUnknown || (desk && work.state === "loading")) return "\u00a0";
    if (timetable && schedule.state === "ready" && now) {
      const today = schedule.value.filter(item => vnDaysUntil(item.starts_at, now) <= 0);
      if (today.length) {
        const first = today[0];
        return first.location_label ? t("today.count", { n: today.length, time: clock(first.starts_at), room: first.location_label })
          : t("today.countNoRoom", { n: today.length, time: clock(first.starts_at) });
      }
      const exam = schedule.value.find(item => item.kind === "EXAM");
      return exam ? t(role === "lecturer" ? "today.noneNextDuty" : "today.noneNextExam", { n: vnDaysUntil(exam.starts_at, now) }) : t("today.none");
    }
    if (desk && work.state === "ready") return desk.sentence(work.value.figures, t);
    return t("today.other");
  })();

  // A card of an office that has nothing to show goes away: what stands under it waits for that, or it would jump.
  const gathering = !!desk && !deskUnknown && work.state === "loading";
  const shortcuts = (unknown ? [] : SHORTCUTS[guest ? "guest" : role] ?? []).filter(item => enabled(item.feature)).slice(0, SHORTCUTS_SHOWN);
  const name = actor?.displayName;
  const greeted = !name ? "" : person ? givenName(name) : plainName(name); // a work account is greeted without its unit
  const date = now ? new Intl.DateTimeFormat(language === "vi" ? "vi-VN" : "en-GB", { timeZone: SCHEDULE_TIME_ZONE, weekday: "long", day: "numeric", month: "long" }).format(new Date(now)).replace("Chủ Nhật", "Chủ nhật") : "";

  return (
    <div className="today">
      <section className="today-hero" aria-labelledby="today-title">
        <div className="today-main">
          <p className="today-now">{date || " "}</p>
          <h1 id="today-title" data-long={(!person && greeted.length > 24) || undefined}>{name ? t("today.hello", { name: greeted }) : t("today.helloAnon")}</h1>
          <p className="today-summary">{summary}</p>
          {chat && <><form action="/chat" method="GET" role="search" aria-label={t("today.askLabel")} className="today-ask"
            onSubmit={(event) => markAsk(String(new FormData(event.currentTarget).get("q") ?? ""))}>
            <MascotHead size={34} />
            <input name="q" required maxLength={1000} aria-label={t("today.askLabel")} placeholder={t("today.askPlaceholder")} autoComplete="off" />
            <button type="submit" aria-label={t("today.askSend")}><ArrowUp size={20} aria-hidden="true" /></button>
          </form>
          <div className="today-questions">
            {QUESTIONS.map(item => <Link key={item.label} href={`/chat?q=${encodeURIComponent(item.prompt)}`} onClick={() => markAsk(item.prompt)}>{t(item.label)}</Link>)}
          </div></>}
        </div>
        {(asking || deskUnknown) && <div className="today-side" data-kind="wait" aria-hidden="true" />}
        {timetable && <HeroNext schedule={entries} now={now} />}
        {desk && !deskUnknown && <HeroFigures desk={desk} load={work} />}
        {guest && <HeroSignIn />}
      </section>

      {unknown && (
        <div className="today-shortcuts today-wait" aria-hidden="true">{[0, 1, 2, 3].map(n => <span key={n} className="campus-skeleton" />)}</div>
      )}
      {shortcuts.length > 0 && (
        <nav className="today-shortcuts" aria-label={t("today.shortcuts")}>
          {shortcuts.map(item => <Link key={item.href + item.label} href={item.href}><span data-topic={toneOf(item.feature)}><item.icon size={20} aria-hidden="true" /></span><b>{t(item.label)}<small>{t(HINTS[item.feature])}</small></b></Link>)}
        </nav>
      )}

      {guest && chat && (
        <section className="today-common" aria-labelledby="today-common-title">
          <h2 id="today-common-title">{t("today.common")}</h2>
          <div>
            {STARTER_GROUPS.map(group => (
              <section key={group.labelKey} className="campus-panel today-panel">
                <h3><TopicIcon topic={group.topic} />{t(group.labelKey)}</h3>
                <ul>{group.items.map(item => <li key={item.titleKey}><Link href={`/chat?q=${encodeURIComponent(item.prompt)}`} onClick={() => markAsk(item.prompt)}>{t(item.titleKey)}<ArrowRight size={16} aria-hidden="true" /></Link></li>)}</ul>
              </section>
            ))}
          </div>
        </section>
      )}

      {(asking || deskUnknown || gathering) && (
        <div key={signedIn && !person ? "one" : "two"} className="today-grid today-wait" data-one={(signedIn && !person) || undefined} aria-hidden="true">{[0, 1].map(n => <span key={n} className="campus-skeleton" />)}</div>
      )}
      {signedIn && !deskUnknown && (
        // In the order of a phone; a wide screen gives each its place by name (desktop.css).
        <div className="today-grid" data-for={role} data-one={!person || undefined} hidden={gathering}>
          <div data-tile="first">
            {timetable && <NextUp schedule={schedule} onRetry={retrySchedule} now={now} />}
            {desk && <DeskWork desk={desk} load={work} onRetry={retryDesk} />}
          </div>
          <div className="today-pair">
            <div data-tile="cases">{role !== "student" && classPanel}{role === "student" && enabled("tickets") && <OpenCases />}</div>
            <div data-tile="tasks">{role === "student" && classPanel}<FeatureGate feature="proactive.nudges" fallback={person && !settled ? held : null}><TodayTasks quiet={!person || classWork} /></FeatureGate></div>
          </div>
          <div data-tile="news"><FeatureGate feature="announcements.inbox" fallback={settled ? null : held}><AnnouncementsHomeCard /></FeatureGate></div>
        </div>
      )}
    </div>
  );
}

/** "/" on the running platform: what the signed-in person has to know and do today, and the question box. */
export function TodayHome() {
  return <AppShell activeNav="home"><TodayContent /></AppShell>;
}
