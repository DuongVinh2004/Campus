"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { AnswerQualityPanel } from "../../../features/knowledge/AnswerQualityPanel";
import { VerificationPanel } from "../../../features/knowledge/VerificationPanel";
import { StudentGapReports } from "../../../features/knowledge/StudentGapReports";
import { GapLoopSummary } from "../../../features/knowledge/GapLoopSummary";

export default function KnowledgeQualityPage() {
  return (
    <AppShell activeNav="knowledge">
      <div className="campus-knowledge space-y-6">
        <header className="campus-page-heading">
          <div data-eyebrow="Quản trị tri thức">
            <h1>Chất lượng câu trả lời</h1>
            <p>Câu hỏi trợ lý chưa trả lời được, nguồn bị đánh giá chưa hữu ích, và việc bổ sung nguồn cho đến khi trợ lý dùng được.</p>
          </div>
        </header>
        <GapLoopSummary />
        <StudentGapReports />
        <AnswerQualityPanel />
        <VerificationPanel />
      </div>
    </AppShell>
  );
}
