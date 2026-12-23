"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { PolicyImpact } from "../../../features/policy/PolicyImpact";

export default function PolicyImpactPage() {
  return (
    <AppShell activeNav="knowledge" title="Quy chế thay đổi">
      <KnowledgeArea current="policy-impact" title="Quy chế thay đổi" description="Đoạn nào đã đổi so với bản phát hành trước, luật nào cần rà lại và nguồn nào ghi khác nhau.">
        <PolicyImpact />
      </KnowledgeArea>
    </AppShell>
  );
}
