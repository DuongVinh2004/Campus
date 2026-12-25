import React from "react";
import {
  Bot, BookOpen, Building2, CalendarDays, CalendarSync, CircleUserRound, ClipboardCheck, ClipboardList, ContactRound, FileCheck2, FilePlus2, FolderOpen,
  LayoutDashboard, ListChecks, Megaphone, PencilRuler, Route, School, Settings2, ShieldCheck, UsersRound, type LucideIcon,
} from "lucide-react";
import { AreaIcon } from "./page-mark";

// A page of the app: its icon in the menu and the part of the site whose colour it has.
const MARKS: Record<string, [LucideIcon, string]> = {
  "/account": [CircleUserRound, "account"], "/admin": [Settings2, "admin"], "/admin/features": [Settings2, "admin"], "/announcements/manage": [Megaphone, "announcementsManage"],
  "/chat": [Bot, "chat"], "/classes": [UsersRound, "classes"], "/exams": [PencilRuler, "exams"], "/grades/approvals": [FileCheck2, "gradeApprovals"],
  "/knowledge/documents": [FilePlus2, "documents"], "/knowledge/sources": [BookOpen, "knowledge"], "/learning": [BookOpen, "learning"], "/privacy": [ShieldCheck, "privacy"],
  "/programme": [Route, "programme"], "/registration": [ListChecks, "registration"], "/rooms": [Building2, "rooms"], "/schedule": [CalendarDays, "schedule"],
  "/services": [ClipboardList, "services"], "/staff": [LayoutDashboard, "staff"], "/student-records": [ContactRound, "studentRecords"], "/teaching": [CalendarSync, "teaching"],
  "/tickets": [FolderOpen, "tickets"], "/training": [School, "training"], "/training/approvals": [ClipboardCheck, "trainingApprovals"],
};

/** The icon of the page a link opens, in the colour of that part of the site. `fallback` and `area` serve where the link names no such page. */
export function PathIcon({ href, fallback, area, size }: { href?: string | null; fallback: LucideIcon; area: string; size?: number }) {
  const [icon, key] = MARKS[href?.split(/[?#]/)[0] ?? ""] ?? [fallback, area];
  return <AreaIcon icon={icon} area={key} size={size} />;
}
