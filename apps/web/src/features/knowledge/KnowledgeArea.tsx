"use client";

import React, { useEffect, useRef } from "react";
import Link from "next/link";
import { useFeature } from "@/lib/features";
import { RoleGate } from "@/components/Forbidden";
import { shellAllows, useShellActor } from "@/lib/shell-actor";

const MANAGERS = ["KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"];

export type KnowledgePage = "sources" | "documents" | "crawl" | "freshness" | "quality" | "policy-impact" | "policy-rules" | "policy-graph";

/** What a contributor may open too: sending a document, and drafting a rule (AUTHOR_ROLES in application/policy_rules/service.py). */
const CONTRIBUTOR_PAGES: KnowledgePage[] = ["documents", "policy-rules"];

/** The pages about what the assistant answers from. Each shows only while its feature is on and to the people it is for. */
function useKnowledgePages(): { key: KnowledgePage; label: string }[] {
  const on = {
    sources: useFeature("knowledge.sources"), documents: useFeature("knowledge.documents"), crawl: useFeature("knowledge.crawl"),
    freshness: useFeature("knowledge.freshness"), quality: useFeature("knowledge.answer_quality"),
    impact: [useFeature("policy.impact"), useFeature("policy.conflicts")].some(Boolean),
    rules: useFeature("policy.rules"), graph: useFeature("knowledge.policy_graph"),
  };
  const pages: [KnowledgePage, string, boolean][] = [
    ["sources", "Nguồn tài liệu", on.sources], ["documents", "Thêm tài liệu", on.documents], ["crawl", "Nguồn tự động", on.crawl],
    ["freshness", "Hiệu lực", on.freshness], ["quality", "Chất lượng trả lời", on.quality], ["policy-impact", "Quy chế thay đổi", on.impact],
    ["policy-rules", "Luật từ quy chế", on.rules], ["policy-graph", "Đồ thị quy chế", on.graph],
  ];
  return pages.filter(([, , shown]) => shown).map(([key, label]) => ({ key, label }));
}

/** Heading, the row of knowledge pages and the content, the same on all of them. */
export function KnowledgeArea({ current, title, description, children }: { current: KnowledgePage; title: string; description: string; children: React.ReactNode }) {
  const actor = useShellActor();
  const manager = shellAllows(actor, MANAGERS) !== false;
  const pages = useKnowledgePages().filter(({ key }) => manager || CONTRIBUTOR_PAGES.includes(key));
  const bar = useRef<HTMLElement>(null);
  const row = (manager || shellAllows(actor, ["KNOWLEDGE_CONTRIBUTOR"])) && pages.length > 1;
  // On a phone the row scrolls sideways: the page that is open is brought into view.
  useEffect(() => {
    const open = bar.current?.querySelector<HTMLElement>("[aria-current=page]");
    if (open && bar.current) bar.current.scrollLeft = open.offsetLeft - bar.current.clientWidth / 2 + open.offsetWidth / 2;
  }, [row, pages.length]);
  return (
    <div className="campus-knowledge kb">
      <header className="campus-page-heading"><div><h1>{title}</h1><p>{description}</p></div></header>
      {row && (
        <nav ref={bar} className="campus-segments tr-tabs" aria-label="Các trang quản lý nguồn tài liệu">
          {pages.map(({ key, label }) => <Link key={key} href={`/knowledge/${key}`} aria-current={key === current ? "page" : undefined}>{label}</Link>)}
        </nav>
      )}
      <RoleGate roles={CONTRIBUTOR_PAGES.includes(current) ? [...MANAGERS, "KNOWLEDGE_CONTRIBUTOR"] : MANAGERS} who="người quản trị tri thức">{children}</RoleGate>
    </div>
  );
}
