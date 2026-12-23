"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { AnswerQualityPanel } from "../../../features/knowledge/AnswerQualityPanel";
import { VerificationPanel } from "../../../features/knowledge/VerificationPanel";
import { StudentGapReports } from "../../../features/knowledge/StudentGapReports";
import { GapLoopSummary } from "../../../features/knowledge/GapLoopSummary";

export default function KnowledgeQualityPage() {
  return (
    <AppShell activeNav="knowledge" title="Chất lượng câu trả lời">
      <KnowledgeArea current="quality" title="Chất lượng câu trả lời" description="Câu hỏi trợ lý chưa trả lời được, nguồn bị đánh giá chưa hữu ích, và việc bổ sung cho tới khi trợ lý trả lời được.">
        <GapLoopSummary />
        <StudentGapReports />
        <AnswerQualityPanel />
        <VerificationPanel />
      </KnowledgeArea>
    </AppShell>
  );
}
