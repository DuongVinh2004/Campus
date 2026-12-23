"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { KnowledgeArea } from "../../../features/knowledge/KnowledgeArea";
import { KnowledgeCrawl } from "../../../features/knowledge/KnowledgeCrawl";

export default function KnowledgeCrawlPage() {
  return (
    <AppShell activeNav="crawl" title="Nguồn tự động">
      <KnowledgeArea current="crawl" title="Nguồn tự động" description="Khai báo trang công khai của trường. Hệ thống tự tìm văn bản mới hoặc đã thay đổi và đưa vào hàng chờ duyệt.">
        <KnowledgeCrawl />
      </KnowledgeArea>
    </AppShell>
  );
}
