import type { Topic } from "@/components/brand/topics";
import type { MessageKey } from "@/lib/i18n";
import "@/lib/i18n/chat";

// Starter questions grouped by what students actually come to ask; every one is answerable from the published sources.
export const STARTER_GROUPS: { labelKey: MessageKey; topic: Topic; items: { titleKey: MessageKey; prompt: string }[] }[] = [
  { labelKey: "chat.starter.fees", topic: "money", items: [
    { titleKey: "chat.starter.q1", prompt: "Tôi cần tra học phí CNTT theo khóa và chương trình" },
    { titleKey: "chat.starter.q2", prompt: "Sinh viên khuyết tật cần giấy tờ gì để được miễn học phí?" },
  ] },
  { labelKey: "chat.starter.rules", topic: "rules", items: [
    { titleKey: "chat.starter.q3", prompt: "Bị cảnh báo học tập mấy lần thì buộc thôi học?" },
    { titleKey: "chat.starter.q4", prompt: "Khối lượng đăng ký tối thiểu và tối đa trong một học kỳ là bao nhiêu?" },
    { titleKey: "chat.starter.q5", prompt: "Điểm tích lũy bao nhiêu thì xếp loại tốt nghiệp giỏi?" },
  ] },
  { labelKey: "chat.starter.life", topic: "life", items: [
    { titleKey: "chat.starter.q6", prompt: "Hết thời gian nghỉ học tạm thời thì nộp đơn nhập học lại ở đâu?" },
    { titleKey: "chat.starter.q7", prompt: "Khám ở Trạm Y tế trường có cần mang thẻ BHYT không?" },
    { titleKey: "chat.starter.q8", prompt: "Theo Quyết định 2114, người dùng cần bảo vệ tài khoản thế nào?" },
  ] },
];
