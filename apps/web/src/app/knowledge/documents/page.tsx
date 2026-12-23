"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { KnowledgeDocuments } from "../../../features/knowledge/KnowledgeDocuments";

export default function KnowledgeDocumentsPage() {
  return (
    <AppShell activeNav="documents" title="Thêm tài liệu">
      <KnowledgeArea current="documents" title="Thêm tài liệu" description="Gửi một tài liệu, hệ thống tự kiểm tra, phát hành và cập nhật trợ lý học vụ.">
        <KnowledgeDocuments />
      </KnowledgeArea>
    </AppShell>
  );
}
