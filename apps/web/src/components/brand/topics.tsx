import React from "react";
import {
  BookOpen, CalendarDays, FileCheck2, FileText, HeartPulse, House, Megaphone, MessageSquare, Scale, ScrollText, Wallet, type LucideIcon,
} from "lucide-react";

/** What a question or a document is about, for an icon beside its title. It only decorates: the title says the same in words. */
export type Topic = "money" | "rules" | "time" | "life" | "papers" | "other";

const ICONS: Record<Topic, LucideIcon> = { money: Wallet, rules: Scale, time: CalendarDays, life: HeartPulse, papers: FileText, other: MessageSquare };

// The first line that matches decides, so the narrower subjects stand before the wide ones ("lịch nộp học phí" is about money).
const WORDS: [Topic, RegExp][] = [
  ["money", /học phí|lệ phí|miễn giảm|học bổng|trợ cấp|đóng tiền|nộp tiền|mức thu|vay vốn|tuition|fee|scholarship/],
  ["life", /ký túc|y tế|bảo hiểm|bhyt|khám bệnh|câu lạc bộ|thư viện|xe buýt|gửi xe|tâm lý|đời sống|dormitory|clinic|library/],
  ["time", /lịch|thời khóa biểu|khi nào|hạn (?:nộp|chót|đăng ký)|ca thi|phòng thi|ngày thi|schedule|deadline|timetable/],
  ["papers", /giấy|đơn|hồ sơ|thủ tục|bảng điểm|xác nhận|chứng chỉ|hotline|liên hệ|form|certificate|contact/],
  ["rules", /quy chế|quy định|điều kiện|cảnh báo|thôi học|tín chỉ|điểm|tốt nghiệp|học phần|nghỉ học|chuyển ngành|xếp loại|kỷ luật|rule|credit|grade|graduat/],
];

export function topicOf(text: string): Topic {
  const words = text.normalize("NFC").toLocaleLowerCase("vi");
  return WORDS.find(([, pattern]) => pattern.test(words))?.[0] ?? "other";
}

export function TopicIcon({ topic, size = 20 }: { topic: Topic; size?: number }) {
  const Icon = ICONS[topic];
  return <span className="topic-icon" data-topic={topic} aria-hidden="true"><Icon size={size} /></span>;
}

export type DocumentKind = "rule" | "handbook" | "notice" | "fees" | "form" | "place" | "document";

const KINDS: [DocumentKind, RegExp][] = [
  ["fees", /học phí|mức thu|lệ phí|học bổng/],
  ["handbook", /sổ tay|cẩm nang|hướng dẫn|handbook|guide/],
  ["notice", /thông báo|kế hoạch|công văn|lịch|notice|announcement|plan/],
  ["form", /mẫu|đơn|biểu mẫu|form/],
  ["rule", /quyết định|quy chế|quy định|nghị định|thông tư|luật|nội quy|điều lệ|regulation|decision/],
  ["place", /ký túc|thư viện|trạm y tế|cơ sở/],
];
const KIND_ICONS: Record<DocumentKind, [LucideIcon, Topic]> = {
  rule: [ScrollText, "rules"], handbook: [BookOpen, "rules"], notice: [Megaphone, "time"], fees: [Wallet, "money"],
  form: [FileCheck2, "papers"], place: [House, "life"], document: [FileText, "other"],
};

/** The sort of document a title names. A rule keeps its icon even when it is a rule about fees: the title begins with what it is. */
export function documentKind(title: string): DocumentKind {
  const words = title.normalize("NFC").trim().toLocaleLowerCase("vi");
  const first = KINDS.map(([kind, pattern]) => [kind, words.search(pattern)] as const).filter(([, at]) => at >= 0).sort((a, b) => a[1] - b[1])[0];
  return first?.[0] ?? "document";
}

export function DocumentIcon({ title, size = 20 }: { title: string; size?: number }) {
  const [Icon, topic] = KIND_ICONS[documentKind(title)];
  return <span className="topic-icon" data-topic={topic} aria-hidden="true"><Icon size={size} /></span>;
}
