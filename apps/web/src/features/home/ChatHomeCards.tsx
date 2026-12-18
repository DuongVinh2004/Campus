"use client";

import React from "react";
import { FeatureGate } from "../../lib/features";
import { TodayTasks } from "../proactive/TodayTasks";
import { AnnouncementsHomeCard } from "../announcements/AnnouncementsHomeCard";
import { ExamSeasonCard } from "./ExamSeasonCard";

/** On runtime 8015 the address "/" opens the chat, so the chat welcome screen is the home page: in exam season the next
 *  exams come first, then today's tasks (F6) and unread official announcements (F1), each behind its feature and only
 *  when it has something to show. */
export function ChatHomeCards() {
  return (
    <div className="mb-6 w-full space-y-3 text-left">
      <FeatureGate feature="schedule.personal"><ExamSeasonCard /></FeatureGate>
      <FeatureGate feature="proactive.nudges"><TodayTasks quiet /></FeatureGate>
      <FeatureGate feature="announcements.inbox"><AnnouncementsHomeCard quiet /></FeatureGate>
    </div>
  );
}
