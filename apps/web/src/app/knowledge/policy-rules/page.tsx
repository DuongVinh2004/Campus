"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { FeatureGate } from "../../../lib/features";
import { PolicyRulesAdmin } from "../../../features/policy/PolicyRulesAdmin";

export default function PolicyRulesPage() {
  return (
    <AppShell activeNav="knowledge" title="Luật từ quy chế">
      <KnowledgeArea current="policy-rules" title="Luật từ quy chế" description="Mỗi luật trích nguyên văn quy chế đã phát hành, được kiểm tự động và có người duyệt trước khi công bố.">
        <FeatureGate feature="policy.rules"><PolicyRulesAdmin /></FeatureGate>
      </KnowledgeArea>
    </AppShell>
  );
}
