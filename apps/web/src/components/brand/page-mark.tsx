"use client";
import React, { createContext, useContext } from "react";
import type { LucideIcon } from "lucide-react";
import type { Topic } from "./topics";

/** The colour each part of the site keeps wherever it is shown: beside its title, on Home, in the help page. */
type Tone = Topic | "due"; // "due": something whose hour is near, the colour exams have in the timetable
const TONES: Record<string, Tone> = {
  reminders: "due",
  home: "rules", chat: "rules", classes: "rules", learning: "rules", registration: "rules", policySimulator: "rules", staff: "rules",
  training: "rules", trainingApprovals: "rules", trainingAssignments: "rules", gradeApprovals: "rules", knowledge: "rules", account: "rules", privacy: "rules", memory: "rules",
  schedule: "time", exams: "time", teaching: "time", notifications: "time", announcements: "time", announcementsManage: "time",
  services: "papers", tickets: "papers", studentRecords: "papers", documents: "papers", crawl: "papers", admin: "papers", help: "papers",
  grades: "money", programme: "money", overview: "money",
  rooms: "life", advising: "life",
};
export const toneOf = (key: string): Tone => TONES[key] ?? "rules";

/** The icon of a part of the site in its colour. It repeats the words beside it, so a screen reader passes over it. */
export function AreaIcon({ icon: Icon, area, size = 20 }: { icon: LucideIcon; area: string; size?: number }) {
  return <span className="topic-icon" data-topic={toneOf(area)} aria-hidden="true"><Icon size={size} /></span>;
}

export interface PageMarkValue { icon: LucideIcon; area: string }
export const PageMarkContext = createContext<PageMarkValue | null>(null);

/** Stands inside the title of a page and shows the icon its menu entry has; nothing where no shell says which page it is. */
export function PageMark() {
  const mark = useContext(PageMarkContext);
  return mark && <AreaIcon icon={mark.icon} area={mark.area} size={24} />;
}
