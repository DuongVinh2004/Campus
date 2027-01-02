"use client";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";
import { actAs } from "@/lib/acting-as";
import { clearLegacyLocalToken, sessionLoginHref } from "../features/chat/local-session";
import { announceSessionChange, LearningSessionNotice, PreservedActivity, useLearningSession } from "../features/learning/learning-session";
import { ChatDraftActor, chatDraftActorScope } from "../features/chat/draft-store";
import { useUnreadNotifications } from "../lib/use-unread-notifications";
import { useFeatureCheck, useNavEnabled } from "../lib/features";
import { useRegistrationOpen } from "../lib/registration-api";
import { NAV_FEATURE } from "../lib/feature-registry.generated";
import { ALSO_CALLED, innerPages } from "../lib/inner-pages";
import { BellMenu } from "./BellMenu";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { takeFirst } from "@/lib/first-request";
import { askWhoAmI } from "@/lib/who-am-i";
import { useShortcuts } from "@/lib/shortcuts";
import { GlobalSearch } from "./GlobalSearch";
import { PageMark, PageMarkContext } from "./brand/page-mark";
import { releaseForeignPush, removeBrowserPush } from "../features/notifications/browser-push";

import React, { type ReactNode, createContext, useContext, useEffect, useMemo, useRef, useState, useCallback } from "react";
import { ShellActorContext, ShellRoleContext } from "../lib/shell-actor";
import { forgetOthers, forgetPerson } from "../lib/signed-out";
import { useSessionKept } from "../lib/session-keeper";
import { clock } from "../lib/vn-date";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  Award,
  Bell,
  CircleUserRound,
  ContactRound,
  FileCheck2,
  UsersRound,
  ClipboardCheck,
  ListChecks,
  Megaphone,
  School,
  UserCheck,
  BookOpen,
  Building2,
  Bot,
  Brain,
  ClipboardList,
  FolderOpen,
  CalendarDays,
  ExternalLink,
  FilePlus2,
  FileText,
  GraduationCap,
  House,
  LayoutDashboard,
  LockKeyhole,
  LogIn,
  Menu,
  Search,
  Settings2,
  ShieldCheck,
  SquarePen,
  Sparkles,
  X,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  CircleHelp,
  CalendarSync, ChartColumn, HeartHandshake, PencilRuler, Route,
} from "lucide-react";
import { AccountMenu } from "./AccountMenu";
import { useT, type MessageKey } from "../lib/i18n";
import { CERTIFICATE_DEMO } from "../lib/data/api/certificate-gateway";
import { SERVICE_DEMO } from "../lib/data/api/service-gateway";
import { AccessibleDialog } from "./shared/AccessibleDialog";
import { useOptionalUnifiedAssistant } from "../lib/assistant-runtime-context";
import { PanelResizeHandle } from "./shared/PanelResizeHandle";
import { leaveBy } from "./shared/unsaved";

// "training" = Phòng Đào tạo (TRAINING_OFFICER), "board" = Ban Giám hiệu (ACADEMIC_BOARD). A department head is a
// "lecturer" whose account also holds DEPARTMENT_HEAD: the grantedTo check adds their item to the lecturer menu.
export type Role = "student" | "lecturer" | "staff" | "admin" | "guest" | "contributor" | "training" | "board";
const ChatMenuContext = createContext<{ target: HTMLElement | null; close: () => void }>({ target: null, close: () => {} });
export const useChatMenu = () => useContext(ChatMenuContext);

export interface AppShellProps {
  children?: ReactNode;
  activeNav?: string;
  userRole?: Role;
  publicKnowledge?: boolean;
  checkSessionOnResume?: boolean;
  /** Name of the page in the browser tab, where one menu entry holds several pages. */
  title?: string;
  /** False for a page a visitor can use without an account; other pages ask a visitor to sign in instead of failing one by one. */
  needsAccount?: boolean;
}

type NavigationItem = {
  key: string;
  label: MessageKey; // a message key, shown through t()
  href: string;
  icon: typeof House;
  roles: Role[];
  external?: boolean;
  // When the shell knows the account's roles: show only to these (the UAM grant), since "admin" covers both admin roles.
  grantedTo?: string[];
};

const navigation: NavigationItem[] = [
  { key: "learning", label: "nav.learning", href: "/learning", icon: BookOpen, roles: ["student", "lecturer", "admin"] },
  { key: "home", label: "nav.home", href: "/", icon: House, roles: ["student", "guest", "staff", "admin"] },
  { key: "chat", label: "nav.assistant", href: "/chat", icon: Bot, roles: ["student", "guest"] },
  { key: "services", label: "nav.services", href: "/services", icon: ClipboardList, roles: ["student"] },
  { key: "tickets", label: "nav.tickets", href: "/tickets", icon: FolderOpen, roles: ["student", "staff", "admin"] },
  { key: "schedule", label: "nav.schedule", href: "/schedule", icon: CalendarDays, roles: ["student"] },
  { key: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2, roles: ["student", "staff", "admin"] },
  { key: "staff", label: "nav.staff", href: "/staff", icon: LayoutDashboard, roles: ["staff", "admin"] },
  { key: "knowledge", label: "nav.knowledge", href: "/knowledge", icon: BookOpen, roles: ["staff", "admin"] },
  { key: "admin", label: "nav.admin", href: "/admin", icon: Settings2, roles: ["admin"] },
];
const knowledgeNavigation: NavigationItem[] = [
  { key: "home", label: "nav.today", href: "/", icon: House, roles: ["student", "lecturer", "guest", "staff", "admin", "contributor", "training", "board"] },
  // UAM learning.catalog: the training office keeps terms, courses and class sections of the learning space too.
  { key: "learning", label: "nav.learning", href: "/learning", icon: BookOpen, roles: ["student", "lecturer", "admin", "training"], grantedTo: ["STUDENT", "LECTURER", "SYSTEM_ADMIN", "TRAINING_OFFICER"] },
  { key: "chat", label: "nav.assistantSourced", href: "/chat", icon: Bot, roles: ["student", "lecturer", "guest", "staff", "admin", "contributor", "training", "board"] },
  // Training office module (docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 2.3), behind the training.* feature flags.
  { key: "training", label: "nav.training", href: "/training", icon: School, roles: ["training", "admin"], grantedTo: ["TRAINING_OFFICER", "SYSTEM_ADMIN"] },
  { key: "trainingApprovals", label: "nav.trainingApprovals", href: "/training/approvals", icon: ClipboardCheck, roles: ["board", "admin"], grantedTo: ["ACADEMIC_BOARD", "SYSTEM_ADMIN"] },
  { key: "trainingAssignments", label: "nav.trainingAssignments", href: "/training/assignments", icon: UserCheck, roles: ["lecturer", "admin"], grantedTo: ["DEPARTMENT_HEAD", "SYSTEM_ADMIN"] },
  // Classes, attendance and marks (docs/ACADEMIC_RECORDS_PLAN_20261224.md section 8). The system administrator is left out on purpose.
  { key: "classes", label: "nav.classes", href: "/classes", icon: UsersRound, roles: ["student", "lecturer", "training"], grantedTo: ["STUDENT", "LECTURER", "DEPARTMENT_HEAD", "TRAINING_OFFICER"] },
  { key: "grades", label: "nav.grades", href: "/grades", icon: Award, roles: ["student"], grantedTo: ["STUDENT"] },
  { key: "programme", label: "nav.programme", href: "/programme", icon: Route, roles: ["student"], grantedTo: ["STUDENT"] },
  { key: "exams", label: "nav.exams", href: "/exams", icon: PencilRuler, roles: ["student", "lecturer", "training"], grantedTo: ["STUDENT", "LECTURER", "TRAINING_OFFICER"] },
  { key: "advising", label: "nav.advising", href: "/advising", icon: HeartHandshake, roles: ["lecturer", "training"], grantedTo: ["LECTURER", "TRAINING_OFFICER"] },
  { key: "teaching", label: "nav.teaching", href: "/teaching", icon: CalendarSync, roles: ["lecturer", "training", "admin"], grantedTo: ["LECTURER", "TRAINING_OFFICER", "SYSTEM_ADMIN"] },
  { key: "overview", label: "nav.overview", href: "/overview", icon: ChartColumn, roles: ["board", "training"], grantedTo: ["ACADEMIC_BOARD", "TRAINING_OFFICER"] },
  { key: "gradeApprovals", label: "nav.gradeApprovals", href: "/grades/approvals", icon: FileCheck2, roles: ["lecturer", "training"], grantedTo: ["DEPARTMENT_HEAD", "TRAINING_OFFICER"] },
  { key: "studentRecords", label: "nav.studentRecords", href: "/student-records", icon: ContactRound, roles: ["staff", "training"], grantedTo: ["SUPPORT_OFFICER", "TRAINING_OFFICER"] },
  { key: "registration", label: "nav.registration", href: "/registration", icon: ListChecks, roles: ["student"], grantedTo: ["STUDENT"] },
  { key: "documents", label: "nav.documents", href: "/knowledge/documents", icon: FilePlus2, roles: ["admin", "contributor"] },
  { key: "crawl", label: "nav.crawl", href: "/knowledge/crawl", icon: RefreshCw, roles: ["admin"] },
  { key: "services", label: "nav.servicesAcademic", href: "/services", icon: ClipboardList, roles: ["student", "guest", "admin"], grantedTo: ["STUDENT", "SUPPORT_OFFICER", "SYSTEM_ADMIN"] },
  { key: "tickets", label: "nav.myTickets", href: "/tickets", icon: FolderOpen, roles: ["student"] },
  { key: "schedule", label: "nav.schedule", href: "/schedule", icon: CalendarDays, roles: ["student", "lecturer"] },
  { key: "rooms", label: "nav.rooms", href: "/rooms", icon: Building2, roles: ["student", "lecturer", "staff", "admin", "contributor", "training", "board"] },
  { key: "staff", label: "nav.staffQueue", href: "/staff", icon: LayoutDashboard, roles: ["staff", "admin"], grantedTo: ["SUPPORT_OFFICER", "SYSTEM_ADMIN"] },
  { key: "notifications", label: "nav.notifications", href: "/notifications", icon: Bell, roles: ["student", "lecturer", "staff", "admin", "contributor", "training", "board"] },
  { key: "announcements", label: "nav.announcements", href: "/announcements", icon: Megaphone, roles: ["student", "lecturer", "guest", "staff", "admin", "contributor", "training", "board"] },
  { key: "announcementsManage", label: "nav.announcementsManage", href: "/announcements/manage", icon: SquarePen, roles: ["lecturer", "staff", "admin"] },
  { key: "policySimulator", label: "nav.policySimulator", href: "/policy/simulator", icon: ShieldCheck, roles: ["student", "lecturer", "staff", "admin"] },
  { key: "admin", label: "nav.adminOverview", href: "/admin", icon: Settings2, roles: ["admin"] },
  { key: "knowledge", label: "nav.knowledgeSources", href: "/knowledge/sources", icon: BookOpen, roles: ["admin"] },
];

// The menu reads in blocks instead of one list of up to twenty entries: first the two doors everyone uses, then each person's
// work, study, procedures and messages. An entry missing here still shows, in the first block, so none can get lost.
const NAV_GROUPS: { label: MessageKey | null; keys: string[] }[] = [
  { label: null, keys: ["home", "chat"] },
  { label: "navGroup.work", keys: ["staff", "overview", "training", "trainingApprovals", "trainingAssignments", "teaching", "gradeApprovals", "advising", "studentRecords", "announcementsManage"] },
  { label: "navGroup.study", keys: ["schedule", "classes", "exams", "grades", "programme", "learning", "registration", "rooms"] },
  { label: "navGroup.service", keys: ["services", "tickets", "policySimulator"] },
  { label: "navGroup.news", keys: ["notifications", "announcements"] },
  { label: "navGroup.manage", keys: ["admin", "knowledge", "documents", "crawl"] },
];
const GROUPED_KEYS = new Set(NAV_GROUPS.flatMap(group => group.keys));

// Phone tab bar: the four pages each role opens most, the assistant always in the middle; "Thêm" opens the whole menu.
const TAB_KEYS: Record<Role, string[]> = {
  student: ["home", "schedule", "chat", "classes", "tickets"],
  guest: ["home", "services", "chat", "rooms"],
  lecturer: ["home", "schedule", "chat", "classes", "learning"],
  staff: ["home", "staff", "chat", "rooms"],
  admin: ["home", "admin", "chat", "staff", "notifications"],
  contributor: ["home", "documents", "chat", "notifications"],
  training: ["home", "training", "chat", "rooms"],
  board: ["home", "trainingApprovals", "chat", "overview", "notifications"],
};
/** A page that is another thing for one role: a lecturer's schedule is what they teach, the office's classes are everybody's. */
export const ROLE_LABELS: Record<string, Record<string, MessageKey> | undefined> = { lecturer: { schedule: "rooms4.23" }, training: { classes: "nav.classesAll" } };
const TAB_LABELS: Record<string, MessageKey> = {
  chat: "nav.ask", schedule: "nav.scheduleShort", tickets: "nav.ticketsShort", staff: "nav.queueShort", rooms: "nav.roomsShort",
  classes: "nav.classesShort", trainingApprovals: "nav.approvalsShort", training: "nav.trainingShort", documents: "nav.documentsShort", admin: "nav.adminShort",
  notifications: "nav.notificationsShort", overview: "nav.overviewShort", services: "nav.services",
};
// Pages with something for a visitor: the assistant asks for the sign-in itself, the rest shows its public part.
const OPEN_PAGES = new Set(["home", "chat", "services", "announcements", "privacy", "help"]);
// What each role starts most often, offered by the search box before anything is typed: [page it belongs to, words, address].
const QUICK_ACTIONS: Record<Role, [string, MessageKey, string][]> = {
  student: [["services", "quick.newTicket", "/services"], ["rooms", "quick.bookRoom", "/rooms"], ["schedule", "quick.addEvent", "/schedule?add=1"]],
  guest: [["chat", "quick.chat", "/chat"]],
  lecturer: [["rooms", "quick.bookRoom", "/rooms"], ["schedule", "quick.addEvent", "/schedule?add=1"]],
  staff: [["announcementsManage", "quick.compose", "/announcements/manage"], ["rooms", "quick.bookRoom", "/rooms"]],
  admin: [["admin", "quick.audit", "/admin?tab=log"], ["documents", "quick.upload", "/knowledge/documents"], ["announcementsManage", "quick.compose", "/announcements/manage"]],
  contributor: [["documents", "quick.upload", "/knowledge/documents"]],
  training: [["rooms", "quick.bookRoom", "/rooms"]],
  board: [["rooms", "quick.bookRoom", "/rooms"]],
};
const TAB_WAIT = ["home", "wait-1", "chat", "wait-2"];
const NAV_STATE_KEY = "campus247_nav_collapsed";

const publicNavigation: NavigationItem[] = [
  { key: "chat", label: "nav.askAi", href: "/chat", icon: Sparkles, roles: ["student", "guest", "staff", "admin"] },
  { key: "schedule", label: "nav.studentPortal", href: "https://sinhvien.huce.edu.vn", icon: CalendarDays, roles: ["student", "guest", "staff", "admin"], external: true },
  { key: "tickets", label: "nav.oneStop", href: "https://motcua.huce.edu.vn", icon: FileText, roles: ["student", "guest", "staff", "admin"], external: true },
  { key: "rooms", label: "nav.library", href: "https://thuvien.huce.edu.vn", icon: Building2, roles: ["student", "guest", "staff", "admin"], external: true },
];

// The browser tab says what the heading of the page says.
const PAGE_TITLES: Record<string, MessageKey> = {
  home: "nav.today", chat: "nav.assistantSourced", services: "nav.servicesAcademic", tickets: "nav.myTickets", schedule: "week.1",
  rooms: "nav.rooms", learning: "nav.learning", registration: "nav.registration", notifications: "nav.notifications",
  announcements: "nav.announcements", announcementsManage: "nav.announcementsManage", policySimulator: "nav.policySimulator",
  memory: "memory.title", privacy: "nav.privacy", help: "nav.help", staff: "nav.staffQueue", admin: "nav.adminOverview",
  knowledge: "nav.knowledgeSources", documents: "nav.documents", crawl: "nav.crawl", account: "nav.account",
  classes: "nav.classes", grades: "nav.grades", gradeApprovals: "nav.gradeApprovals", studentRecords: "nav.studentRecords", programme: "nav.programme", exams: "nav.exams", advising: "nav.advising", teaching: "nav.teaching", overview: "nav.overview",
  training: "nav.training", trainingApprovals: "nav.trainingApprovals", trainingAssignments: "nav.trainingAssignments",
};

// Pages the menu does not list, or lists under the account.
const PAGE_ICONS: Record<string, typeof House | undefined> = { account: CircleUserRound, help: CircleHelp, privacy: LockKeyhole, memory: Brain };
const pageMark = (key: string) => {
  const icon = PAGE_ICONS[key] ?? knowledgeNavigation.find(item => item.key === key)?.icon;
  return icon ? { icon, area: key } : null;
};

export function CampusBrand({ href = "/" }: { href?: string }) {
  const t = useT();
  return (
    <Link href={href} className="campus-brand">
      <span className="campus-brand-mark">
        <GraduationCap size={24} aria-hidden="true" />
      </span>
      <span className="campus-brand-text">
        <strong className="campus-brand-title">
          Campus <span className="campus-brand-number">24/7</span>
        </strong>
        <small className="campus-brand-sub">{t("shellx.12")}</small>
        <span className="sr-only">{t("shell.brandGo")}</span>
      </span>
    </Link>
  );
}

interface ShellActor { user_id?: string; subject_id?: string; display_name?: string; student_code?: string; roles: string[]; must_set_up_second_step?: boolean; session_seconds_left?: number; must_change_password?: boolean }
/** The account of the page before, for the menu only. Every page draws its own shell and asks again who is signed in; without
 *  this, each click showed a student's menu and "Bạn chưa đăng nhập" for a moment. Signing in or out loads a new document,
 *  so it never outlives a session, and nothing but the menu reads it. */
let lastActor: ShellActor | null = null;

export function AppShell({
  children,
  activeNav = "home",
  userRole: suppliedRole,
  publicKnowledge = false,
  checkSessionOnResume = false,
  title,
  needsAccount = !OPEN_PAGES.has(activeNav),
}: AppShellProps) {
  const t = useT();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [navigationWidth, setNavigationWidth] = useState(264);
  const [navigationCollapsed, setNavigationCollapsed] = useState(activeNav === "chat" && process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM !== "true");
  const [desktopActions, setDesktopActions] = useState<HTMLDivElement | null>(null);
  const [mobileActions, setMobileActions] = useState<HTMLDivElement | null>(null);
  const runtime = useOptionalUnifiedAssistant();
  const [localActor, setLocalActor] = useState<ShellActor | null>(null);
  // "visitor": the server knows no account here; "ended": it knew one a moment ago, in this same visit.
  const [signedOut, setSignedOut] = useState<"visitor" | "ended" | null>(null);
  const [actorLoaded, setActorLoaded] = useState(false);
  const [blocked, setBlocked] = useState(false); // the account is locked: the session still stands, and opens nothing
  const [notKnown, setNotKnown] = useState(false); // asked three times, no answer
  const asking = process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" && !actorLoaded;
  const currentActor = localActor ?? runtime?.actor;
  const shownActor = currentActor ?? (asking ? lastActor : null);
  const actorRoles = shownActor?.roles ?? [];
  const inferredRole: Role = actorRoles.some(role => ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"].includes(role))
    ? "admin" : actorRoles.includes("KNOWLEDGE_CONTRIBUTOR") ? "contributor"
    : actorRoles.includes("TRAINING_OFFICER") ? "training" : actorRoles.includes("ACADEMIC_BOARD") ? "board"
    : actorRoles.includes("LECTURER") ? "lecturer" : actorRoles.includes("SUPPORT_OFFICER") ? "staff"
    : runtime?.capabilities?.audience === "staff" ? "staff" : "student";
  // On the running platform nobody is a student before signing in: a visitor gets the visitor's menu.
  const visitor = process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" && actorLoaded && !currentActor;
  const userRole: Role = localActor || (asking && lastActor) ? inferredRole : visitor ? "guest" : suppliedRole ?? inferredRole;
  const shellRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const chat = activeNav === "chat";
  // The very first page cannot know the menu yet: it shows what everyone has and holds the place of the rest.
  const pending = asking && !shownActor && !suppliedRole;
  const isPublic = publicKnowledge && !CERTIFICATE_DEMO;

  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const update = () => {
      if (chat) shellRef.current?.style.setProperty("--campus-viewport-height", `${viewport.height}px`);
      shellRef.current?.setAttribute("data-keyboard-open", String(window.innerHeight - viewport.height > 150));
    };
    update(); viewport.addEventListener("resize", update);
    return () => viewport.removeEventListener("resize", update);
  }, [chat]);

  const closeMenu = useCallback(() => setMobileOpen(false), []);
  const [signingOut, setSigningOut] = useState(false);
  const signOut = useCallback(() => leaveBy(async () => {
    setSigningOut(true);
    await removeBrowserPush(); // first: removing the server's row needs the session
    try {
      // The server revokes the session and clears the HttpOnly cookie; the browser cannot do either itself.
      await fetch(`${CAMPUS_API_BASE_URL}/v1/auth/logout`, { method: "POST", credentials: "include", cache: "no-store" });
    } catch {
      // Leave anyway: the login page below makes the state visible and the session still expires on its own.
    }
    forgetPerson();
    announceSessionChange(); // the other tabs hide what they show of this account at once
    window.location.assign("/login");
  }, "unload"), []);

  const operational = process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true";
  const unreadCount = useUnreadNotifications(operational && !!localActor);
  const session = useLearningSession(operational && activeNav !== "learning" ? localActor?.user_id || localActor?.subject_id || "" : "", localActor?.roles, checkSessionOnResume);
  const [askAgain, setAskAgain] = useState(0);
  useEffect(() => {
    if (!operational) return;
    const stop = new AbortController();
    void askWhoAmI({ signal: stop.signal, first: takeFirst("me") }).then(async response => {
      if (!response.ok && response.status !== 401 && response.status !== 403) throw new Error(`account: ${response.status}`);
      const actor: ShellActor | null = response.ok ? await response.json() : null;
      const before = lastActor;
      lastActor = actor;
      if (stop.signal.aborted) return;
      setBlocked(response.status === 403);
      setSignedOut(actor || response.status === 403 ? null : before ? "ended" : "visitor");
      setLocalActor(previous => checkSessionOnResume && previous && response.status !== 403 ? previous : actor);
      setActorLoaded(true); setNotKnown(false);
    }).catch(() => { if (!stop.signal.aborted) setNotKnown(true); }); // no answer is not "nobody": the menu stays, the page says so
    return () => stop.abort();
  }, [operational, checkSessionOnResume, askAgain]);
  useEffect(() => {
    if (!notKnown) return;
    const retry = () => { if (document.visibilityState === "visible") setAskAgain(value => value + 1); };
    window.addEventListener("online", retry); document.addEventListener("visibilitychange", retry);
    return () => { window.removeEventListener("online", retry); document.removeEventListener("visibilitychange", retry); };
  }, [notKnown]);
  // With a temporary password the API opens nothing but its change, so every other page would fail piece by piece.
  const mustChangePassword = !!localActor?.must_change_password;
  const mustSetUpSecondStep = !!localActor?.must_set_up_second_step;
  const onlyAccount = mustChangePassword || mustSetUpSecondStep;
  useEffect(() => { if (onlyAccount && activeNav !== "account") window.location.replace("/account"); }, [onlyAccount, activeNav]);
  const signedInId = localActor?.user_id || localActor?.subject_id;
  // The list of the phone menu is longer than its window: it opens at the page the person is on.
  useEffect(() => {
    if (mobileOpen) requestAnimationFrame(() => document.querySelector("#campus-mobile-navigation .campus-navigation [aria-current=page]")?.scrollIntoView?.({ block: "center" }));
  }, [mobileOpen]);
  const sessionEnding = useSessionKept(operational ? signedInId : undefined, localActor?.session_seconds_left);
  useEffect(() => { if (operational && signedInId) { void releaseForeignPush(); forgetOthers(signedInId); } }, [operational, signedInId]);
  useEffect(() => { if (operational && actorLoaded) actAs(signedInId ?? null); }, [operational, actorLoaded, signedInId]);
  const ownLabel = (item: NavigationItem): NavigationItem => ({ ...item, label: ROLE_LABELS[userRole]?.[item.key] ?? item.label });
  const granted = (item: NavigationItem) => !item.grantedTo || !actorRoles.length || actorRoles.some(role => item.grantedTo!.includes(role));
  const allNavItems = operational ? knowledgeNavigation.filter(item => item.roles.includes(userRole) && granted(item)).map(ownLabel) : isPublic
    ? publicNavigation
    : navigation
        .filter((item) => item.roles.includes(userRole))
        .map((item) =>
          SERVICE_DEMO && ["tickets", "staff"].includes(item.key)
            ? { ...item, href: "/services" }
            : SERVICE_DEMO && item.key === "knowledge"
            ? { ...item, href: "/knowledge/sources" }
            : item
        );
  // A feature switched off by an administrator (F0) disappears from the menu; external links stay.
  const navEnabled = useNavEnabled(NAV_FEATURE);
  const featureOn = useFeatureCheck();
  const alsoCalled = (key: string) => ALSO_CALLED[key] && t(ALSO_CALLED[key]);
  // "Đăng ký học phần" shows only while a round (registration, wishes, wish classes, withdrawal) is open for the student,
  // and on the page itself (plan section 2.3).
  const registrationOpen = useRegistrationOpen(operational && actorRoles.includes("STUDENT") && navEnabled("registration"));
  const navItems = allNavItems.filter(item => pending ? ["home", "chat", activeNav].includes(item.key) : item.external
    || (navEnabled(item.key) && (item.key !== "registration" || registrationOpen || activeNav === "registration")));

  useEffect(() => {
    setMobileOpen(false);
  }, [activeNav]);

  useEffect(() => {
    clearLegacyLocalToken();
  }, []);

  // The choice to keep the menu narrow outlives the page: every page draws its own shell.
  useEffect(() => {
    try { if (window.localStorage.getItem(NAV_STATE_KEY) === "1") setNavigationCollapsed(true); } catch { /* storage refused */ }
  }, []);
  const toggleNavigation = () => setNavigationCollapsed(value => {
    try { window.localStorage.setItem(NAV_STATE_KEY, value ? "0" : "1"); } catch { /* storage refused */ }
    return !value;
  });

  const [keysOpen, setKeysOpen] = useState(false);
  useShortcuts({ "?": () => setKeysOpen(true), "[": toggleNavigation }, operational);

  const locked = !!signedOut && !localActor && needsAccount;
  const accountFailed = <div role="alert" className={chat ? "campus-empty-state" : "campus-alert campus-session-alert"} data-tone="warning">
    <AlertCircle size={18} aria-hidden="true" />
    <p>{t("shell.accountFailed")}</p>
    <button type="button" className="fluent-btn-secondary" onClick={() => setAskAgain(value => value + 1)}>{t("asx.retry")}</button>
  </div>;
  const mark = useMemo(() => pageMark(activeNav), [activeNav]);
  const pageTitle = title ?? t(ROLE_LABELS[userRole]?.[activeNav] ?? PAGE_TITLES[activeNav] ?? "shellx.37");

  const spaceLabel: MessageKey = isPublic && !operational ? "shellx.13" : ({
    staff: "shellx.14", admin: "shellx.15", lecturer: "shellx.16", training: "shellx.trainingSpace", board: "shellx.boardSpace",
    contributor: "shellx.contributorSpace", student: "shellx.17", guest: "shellx.17",
  } as const)[userRole];
  const accountName = shownActor ? shownActor.display_name || shownActor.student_code || t("shellx.45") : null;
  const accountDetail = shownActor ? t(spaceLabel) : t("account.guestHint");
  const renderAccount = (layout: "menu" | "list") => (
    <AccountMenu layout={layout} name={accountName} detail={accountDetail} code={shownActor?.student_code} waiting={pending} ownPage={navEnabled("account")} signedIn={!!shownActor} canSignOut={operational && !!localActor}
      signingOut={signingOut} onSignOut={() => void signOut()} onNavigate={closeMenu} onShortcuts={operational ? () => setKeysOpen(true) : undefined} />
  );

  const renderNavItem = (item: NavigationItem) => {
    const isActive = activeNav === item.key;
    if (item.external) {
      return (
        <a key={item.key} href={item.href} target="_blank" rel="noreferrer" title={t(item.label)} onClick={closeMenu} className="campus-nav-item">
          <item.icon size={20} aria-hidden="true" />
          <span className="campus-nav-label">{t(item.label)}</span>
          <ExternalLink size={14} className="campus-external-icon" aria-hidden="true" />
        </a>
      );
    }
    const unread = item.key === "notifications" && unreadCount > 0;
    return (
      <Link key={item.key} href={item.href} onClick={closeMenu} title={t(item.label)}
        aria-label={unread ? `${t(item.label)}, ${t("shell.unread", { n: unreadCount })}` : undefined}
        aria-current={isActive ? "page" : undefined} className={"campus-nav-item" + (isActive ? " is-active" : "")}>
        <item.icon size={20} aria-hidden="true" />
        <span className="campus-nav-label">{t(item.label)}</span>
        {unread && (
          <span className="campus-nav-count" data-testid="notification-badge">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </Link>
    );
  };

  const shownItems = navItems.filter(item => operational || isPublic || chat || item.key !== "rooms");
  const menuBlocks = operational
    ? NAV_GROUPS.map((group, index) => ({ label: group.label, items: [
        ...group.keys.flatMap(key => shownItems.filter(item => item.key === key)),
        ...(index === 0 ? shownItems.filter(item => !GROUPED_KEYS.has(item.key)) : []),
      ] })).filter(block => block.items.length > 0)
    : [{ label: null, items: shownItems }];

  const renderNavList = (isMobile = false) => (
    <>
      <div className="campus-sidebar-brand">
        <CampusBrand href={isPublic && !operational ? "/chat" : "/"} />
      </div>

      {isPublic && !operational && <p className="campus-space-label">{t("shellx.13")}</p>}

      <nav aria-label={isMobile ? t("shellx.18") : t("shellx.19")} className="campus-navigation">
        {menuBlocks.map((block, index) => (
          <div key={block.label ?? index} className="campus-nav-group" role={block.label ? "group" : undefined} aria-label={block.label ? t(block.label) : undefined}>
            {block.label && <p className="campus-nav-heading" aria-hidden="true">{t(block.label)}</p>}
            {block.items.map(renderNavItem)}
          </div>
        ))}
        {pending && <div className="campus-nav-wait" aria-hidden="true">{[62, 48, 74, 55, 68, 44].map(width => <span key={width} className="campus-skeleton" style={{ width: `${width}%` }} />)}</div>}

        {chat && <div ref={isMobile ? setMobileActions : setDesktopActions} role="group" className="flex flex-col gap-1" aria-label={t("shellx.20")} />}
        {!operational && !isPublic && !chat && (
          <div className="campus-nav-group">
            {navItems.filter(item => item.key === "rooms").map(renderNavItem)}
            {renderNavItem({ key: "notifications", label: "shellx.43", href: "/notifications", icon: Bell, roles: [] })}
            {renderNavItem({ key: "privacy", label: "shellx.44", href: "/privacy", icon: LockKeyhole, roles: [] })}
          </div>
        )}
      </nav>

      <div className="campus-sidebar-bottom">{renderAccount(isMobile ? "list" : "menu")}</div>
    </>
  );

  // Four pages at most beside "Thêm"; a page the account cannot open, or whose feature is off, gives its place to the next one.
  const tabs = operational ? TAB_KEYS[userRole].flatMap(key => navItems.filter(item => item.key === key)).slice(0, 4) : [];

  return (
    <><LearningSessionNotice state={session.state} onCheck={() => void session.check()}
      title={t("shellx.29")} destination={typeof window === "undefined" ? "/chat" : window.location.pathname + window.location.search}
      destinationLabel={t("shellx.30")} />
    <PreservedActivity mode={session.state === "ready" ? "visible" : "hidden"}>
    <ChatDraftActor value={chatDraftActorScope(localActor)}>
    <ShellRoleContext.Provider value={pending ? null : userRole}>
    <ShellActorContext.Provider value={operational ? { loaded: actorLoaded, id: signedInId, roles: currentActor?.roles ?? [], displayName: shownActor?.display_name, mustChangePassword, mustSetUpSecondStep, visitor: signedOut === "visitor" } : null}>
    <ChatMenuContext.Provider value={{ target: mobileOpen ? mobileActions : desktopActions, close: closeMenu }}>
    {/* React moves it to the head. Next's own metadata carries no title: it would come back over this one after every load. */}
    <title>{`${pageTitle} · Campus 24/7`}</title>
    <div ref={shellRef} className={"campus-app" + (chat ? " campus-app-chat" : "")} data-campus-ui="v2" data-tabbar={(operational && tabs.length > 0) || undefined}>
      <a href="#main-content" className="skip-link">
        {t("shellx.31")}
      </a>
      {chat && <a href="#chat-input" className="skip-link">{t("shellx.toAsk")}</a>}

      <aside className="campus-sidebar" aria-label={t("shellx.32")} data-collapsed={navigationCollapsed} style={{ width: navigationCollapsed ? 72 : navigationWidth }}>
        <button type="button" className="campus-nav-collapse" aria-label={navigationCollapsed ? t("shellx.33") : t("shellx.34")} title={navigationCollapsed ? t("shellx.33") : t("shellx.34")} onClick={toggleNavigation}>{navigationCollapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}</button>
        {renderNavList(false)}
        {!navigationCollapsed && <PanelResizeHandle label={t("shellx.35")} width={navigationWidth} onChange={setNavigationWidth} min={200} max={360} defaultWidth={264} />}
      </aside>

      <div className="campus-workspace">
        {chat && <button ref={menuRef} type="button" className="campus-menu-trigger campus-icon-button m-2 shrink-0 self-start" aria-label={t("shellx.36")} aria-expanded={mobileOpen} aria-controls="campus-mobile-navigation" onClick={() => setMobileOpen(true)}><Menu size={20} aria-hidden="true" /></button>}
        {!chat && <header className="campus-toolbar" role="banner" data-search={searchOpen ? "open" : undefined}>
          <button ref={menuRef} type="button" className="campus-icon-button campus-menu-trigger" aria-label={t("shellx.36")}
            aria-expanded={mobileOpen} aria-controls="campus-mobile-navigation" onClick={() => setMobileOpen(true)}>
            <Menu size={20} aria-hidden="true" />
          </button>
          <div className="campus-toolbar-brand"><CampusBrand href={isPublic ? "/chat" : "/"} /></div>

          <div className="campus-toolbar-actions">
            <GlobalSearch
              askHere={activeNav !== "home"}
              pages={[...navItems.map(item => ({ label: t(item.label), href: item.href, external: item.external, icon: item.icon, also: alsoCalled(item.key) })),
                ...(operational ? [...(localActor && navEnabled("account") ? [{ label: t("nav.account"), href: "/account", icon: CircleUserRound, also: alsoCalled("account") }] : []),
                  { label: t("nav.help"), href: "/help", icon: CircleHelp, also: alsoCalled("help") },
                  { label: t("nav.privacy"), href: "/privacy", icon: LockKeyhole, also: alsoCalled("privacy") }] : [])]}
              inner={navItems.flatMap(item => innerPages(item.key, actorRoles).filter(page => page.features?.some(featureOn) ?? true).map(page => ({ ...page, icon: item.icon })))}
              scope={operational && localActor ? (userRole === "student" ? "student"
                // Only the roles the staff queue serves (STAFF_ROLES in the API); a knowledge administrator would get 403.
                : localActor.roles.some(role => role === "SUPPORT_OFFICER" || role === "SYSTEM_ADMIN") ? "staff" : "none") : "none"}
              actions={QUICK_ACTIONS[userRole].filter(([key]) => navItems.some(item => item.key === key)).map(([, label, href]) => ({ label: t(label), href }))}
              expanded={searchOpen}
            />
            <button type="button" className="campus-icon-button campus-search-trigger" aria-label={searchOpen ? t("shell.closeSearch") : t("shell.openSearch")}
              aria-expanded={searchOpen} onClick={() => setSearchOpen(value => !value)}>
              {searchOpen ? <X size={20} aria-hidden="true" /> : <Search size={20} aria-hidden="true" />}
            </button>
            <BellMenu unread={unreadCount} signedIn={operational && !!localActor} />
          </div>
        </header>}

        {sessionEnding && !signedOut && <div role="status" className="campus-alert campus-session-alert" data-tone="warning">
          <AlertCircle size={18} aria-hidden="true" />
          <p>{t("shell.sessionEnding", { at: clock(sessionEnding.toISOString()) })}</p>
        </div>}
        {signedOut === "ended" && !locked && !chat && <div role="alert" className="campus-alert campus-session-alert" data-tone="warning">
          <AlertCircle size={18} aria-hidden="true" />
          <p>{t("shell.sessionEnded")}. <a href={sessionLoginHref()}>{t("shell.signInAgain")}</a></p>
        </div>}
        {notKnown && !chat && accountFailed}
        <main id="main-content" role="main" className={chat ? "campus-chat-content" : "campus-content"}>
          <PageMarkContext.Provider value={mark}>
          {blocked ? (
            <div className="campus-page campus-narrow">
              <header className="campus-page-heading"><div><h1><PageMark />{pageTitle}</h1></div></header>
              <div role="alert" className="campus-empty-state" data-tone="danger">
                <LockKeyhole aria-hidden="true" />
                <h2>{t("shell.blocked")}</h2>
                <p>{t("shell.blockedNote")}</p>
                <a href="/login" className="fluent-btn-secondary">{t("shell.otherAccount")}</a>
              </div>
            </div>
          ) : locked ? (
            <div className="campus-page campus-narrow">
              <header className="campus-page-heading"><div><h1><PageMark />{pageTitle}</h1></div></header>
              <div role="alert" className="campus-empty-state" data-tone={signedOut === "ended" ? "warning" : undefined}>
                <LockKeyhole aria-hidden="true" />
                <h2>{t(signedOut === "ended" ? "shell.sessionEnded" : "shell.signInFirst")}</h2>
                <p>{t("shell.signInBack")}</p>
                <a href={sessionLoginHref()} className="fluent-btn-primary"><LogIn size={18} aria-hidden="true" />{t("account.signIn")}</a>
              </div>
            </div>
          ) : notKnown && chat ? <div className="chat-not-opened">{accountFailed}</div> : children}
          </PageMarkContext.Provider>
        </main>

        {!chat && !operational && (
          <footer className="campus-footer" role="contentinfo">
            <span>
              © Campus 24/7 <span aria-hidden="true">·</span> {t("shellx.39")}
            </span>
            <Link href="/privacy">
              Thông tin & quyền riêng tư <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </footer>
        )}
      </div>

      {!operational && !isPublic && <nav className="campus-bottom-navigation" aria-label={t("shellx.40")}>
        {navItems.filter(item => userRole === "student" ? ["home", "chat", "services", "tickets", "schedule"].includes(item.key) : ["home", "staff", "tickets", "knowledge", "documents", "crawl", "admin"].includes(item.key)).map(item => <Link key={item.key} href={item.href} aria-current={activeNav === item.key ? "page" : undefined}><item.icon size={20} aria-hidden="true" /><span>{t(item.label)}</span></Link>)}
      </nav>}

      {operational && tabs.length > 0 && <nav className="campus-tabbar" aria-label={t("shellx.40")}>
        {(pending ? TAB_WAIT.map(key => tabs.find(item => item.key === key) ?? key) : tabs).map(item => typeof item === "string" ? <span key={item} className="campus-tabbar-wait" aria-hidden="true"><span className="campus-skeleton" /></span> : (
          <Link key={item.key} href={item.href} aria-current={activeNav === item.key ? "page" : undefined} data-main={item.key === "chat" ? "" : undefined}>
            <span className="campus-tabbar-icon"><item.icon size={24} aria-hidden="true" /></span>
            <span>{t(TAB_LABELS[item.key] ?? item.label)}</span>
          </Link>
        ))}
        <button type="button" aria-expanded={mobileOpen} aria-controls="campus-mobile-navigation" onClick={() => setMobileOpen(true)}
          data-current={!pending && !tabs.some(item => item.key === activeNav) ? "" : undefined}>
          <span className="campus-tabbar-icon"><Menu size={24} aria-hidden="true" /></span>
          <span>{t("nav.more")}</span>
        </button>
      </nav>}

      {operational && <ShortcutsDialog open={keysOpen} onClose={() => setKeysOpen(false)} pages={navItems.map(item => item.key)} />}
      <AccessibleDialog
        open={mobileOpen}
        onClose={closeMenu}
        labelledBy="campus-mobile-title"
        className="campus-mobile-dialog"
      >
        <div className="campus-mobile-header">
          <h2 id="campus-mobile-title" className="sr-only">
            {t("shellx.41")}
          </h2>
          <button
            type="button"
            className="campus-mobile-close campus-icon-button"
            onClick={closeMenu}
            aria-label={t("shellx.42")}
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>
        <div id="campus-mobile-navigation" className="campus-mobile-nav-inner">
          {mobileOpen && renderNavList(true)}
        </div>
      </AccessibleDialog>
    </div>
    </ChatMenuContext.Provider>
    </ShellActorContext.Provider>
    </ShellRoleContext.Provider>
    </ChatDraftActor>
    </PreservedActivity></>
  );
}
