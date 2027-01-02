import type { FeatureKey } from "./feature-registry.generated";
import type { MessageKey } from "./i18n";

// The parts inside the working pages, named once: the row of tabs on each page and the search in the toolbar read this list.

export const OFFICE_TABS = [
  { key: "overview", label: "Tổng quan" },
  { key: "year", label: "Năm học" },
  { key: "catalog", label: "Chương trình" },
  { key: "sections", label: "Lớp học phần" },
  { key: "timetable", label: "Thời khóa biểu" },
  { key: "exams", label: "Lịch thi" },
  { key: "rounds", label: "Các đợt" },
  { key: "queues", label: "Yêu cầu" },
  { key: "publish", label: "Công bố" },
] as const;

export const ADMIN_TABS = [
  { key: "figures", label: "Số liệu" },
  { key: "log", label: "Nhật ký" },
  { key: "accounts", label: "Tài khoản" },
  { key: "records", label: "Xóa, khôi phục" },
  { key: "privacy", label: "Dữ liệu cá nhân" },
  { key: "system", label: "Máy chủ" },
] as const;

/** Parts of administration only the system administrator works in (UAM admin.records, privacy.process). */
export const SYSTEM_ADMIN_TABS: ReadonlySet<string> = new Set(["records", "privacy"]);

/** The pages about what the assistant answers from; each shows while one of its features is on. */
export const KNOWLEDGE_PAGES = [
  { key: "sources", label: "Nguồn tài liệu", features: ["knowledge.sources"] },
  { key: "documents", label: "Thêm tài liệu", features: ["knowledge.documents"] },
  { key: "crawl", label: "Nguồn tự động", features: ["knowledge.crawl"] },
  { key: "freshness", label: "Hiệu lực", features: ["knowledge.freshness"] },
  { key: "quality", label: "Chất lượng câu trả lời", features: ["knowledge.answer_quality"] },
  { key: "policy-impact", label: "Quy chế thay đổi", features: ["policy.impact", "policy.conflicts"] },
  { key: "policy-rules", label: "Luật từ quy chế", features: ["policy.rules"] },
  // The graph is built on the older knowledge store: the operational runtime does not serve it, so there is no way in to an empty page there.
  ...(process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" ? [] : [{ key: "policy-graph", label: "Đồ thị quy chế", features: ["knowledge.policy_graph"] } as const]),
] as const satisfies readonly { key: string; label: string; features: readonly FeatureKey[] }[];

export interface InnerPage { label: string; href: string; also?: string; features?: readonly FeatureKey[] }

/** What the search finds inside the page behind a menu entry (only while something is typed). The entry itself is not repeated. */
export function innerPages(navKey: string, roles: readonly string[]): InnerPage[] {
  if (navKey === "training") return OFFICE_TABS.filter(tab => tab.key !== "overview").map(tab => ({ label: tab.label, href: `/training?tab=${tab.key}` }));
  if (navKey === "gradeApprovals") return [{ label: "Tiến độ nhập điểm", href: "/grades/approvals?tab=progress", also: "hạn nhập điểm" }, { label: "Cơ cấu điểm", href: "/grades/approvals?tab=schemes", also: "trọng số, hình thức thi" }];
  if (navKey === "admin") return [
    ...ADMIN_TABS.filter(tab => tab.key !== "figures" && (!SYSTEM_ADMIN_TABS.has(tab.key) || roles.includes("SYSTEM_ADMIN"))).map(tab => ({ label: tab.label, href: `/admin?tab=${tab.key}` })),
    { label: "Tính năng", href: "/admin/features", also: "bật tắt tính năng" },
  ];
  if (navKey === "knowledge") return KNOWLEDGE_PAGES.filter(page => !["sources", "documents", "crawl"].includes(page.key))
    .map(page => ({ label: page.label, href: `/knowledge/${page.key}`, features: page.features }));
  return [];
}

/** Other names people type for a menu entry, separated by commas. */
export const ALSO_CALLED: Record<string, MessageKey> = {
  schedule: "gsearch.also.schedule", registration: "gsearch.also.registration", services: "gsearch.also.services", tickets: "gsearch.also.tickets",
  learning: "gsearch.also.learning", rooms: "gsearch.also.rooms", notifications: "gsearch.also.notifications", policySimulator: "gsearch.also.policySimulator",
  privacy: "gsearch.also.privacy", help: "gsearch.also.help", trainingAssignments: "gsearch.also.trainingAssignments", trainingApprovals: "gsearch.also.trainingApprovals", staff: "gsearch.also.staff",
  classes: "gsearch.also.classes", grades: "gsearch.also.grades", gradeApprovals: "gsearch.also.gradeApprovals", studentRecords: "gsearch.also.studentRecords", programme: "gsearch.also.programme", advising: "gsearch.also.advising", exams: "gsearch.also.exams", teaching: "gsearch.also.teaching", overview: "gsearch.also.overview", account: "gsearch.also.account",
};
