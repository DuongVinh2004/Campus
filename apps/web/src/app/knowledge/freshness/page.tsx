"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { FreshnessPanel } from "../../../features/knowledge/FreshnessPanel";

export default function KnowledgeFreshnessPage() {
  return (
    <AppShell activeNav="knowledge" title="Hiệu lực của nguồn">
      <KnowledgeArea current="freshness" title="Hiệu lực của nguồn" description="Nguồn nào sắp hết hạn hoặc cần rà soát lại, để trợ lý không dùng tài liệu đã cũ.">
        <FreshnessPanel />
      </KnowledgeArea>
    </AppShell>
  );
}
