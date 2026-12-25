// @vitest-environment jsdom
import React from "react";
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Mascot, MascotHead } from "./Mascot";
import { CourseMark, courseLetters, courseTone } from "./CourseMark";
import { DoneMark } from "./DoneMark";
import { PersonMark } from "./PersonMark";
import { documentKind, topicOf } from "./topics";

afterEach(cleanup);

describe("the assistant's figure", () => {
  it("is never read out: the words beside it say the same", () => {
    const { container } = render(<><Mascot pose="missing" /><MascotHead pose="search" /></>);
    for (const svg of container.querySelectorAll("svg")) expect(svg.getAttribute("aria-hidden")).toBe("true");
    expect(container.textContent).toBe("");
  });
});

describe("icons by subject", () => {
  it.each([["Học phí theo khóa và chương trình", "money"], ["Hạn nộp học phí học kỳ 2", "money"], ["Lịch thi cuối kỳ của em", "time"], ["Khám ở Trạm Y tế có cần thẻ BHYT", "life"],
    ["Xin giấy xác nhận sinh viên", "papers"], ["Điều kiện xếp loại tốt nghiệp giỏi", "rules"], ["Hội thoại mới", "other"], ["", "other"]] as const)("%s → %s", (title, topic) => expect(topicOf(title)).toBe(topic));

  it.each([["Sổ tay sinh viên HUCE năm học 2026–2027", "handbook"], ["Quy chế đào tạo — Quyết định 1486", "rule"], ["Thông báo mức thu học phí năm học 2026–2027", "notice"],
    ["Quyết định 924/QĐ: học phí năm học 2026-2027", "rule"], ["K71 — Công nghệ thông tin", "document"]] as const)("%s → %s", (title, kind) => expect(documentKind(title)).toBe(kind));
});

describe("the mark of a course or a person", () => {
  it.each([["Nhập môn phần mềm", "NM"], ["Toán 1", "T1"], ["Kỹ thuật đo và đánh giá", "KT"], ["Vẽ và thiết kế", "VT"], ["Giải tích", "GT"], ["Đồ án", "ĐÁ"], ["Triết", "TR"], ["", ""]])("%s → %s", (name, letters) => expect(courseLetters(name)).toBe(letters));

  it("keeps the colour of a course however its name is typed", () => {
    expect(courseTone(" Giải tích 1 ")).toBe(courseTone("giải TÍCH 1".normalize("NFD")));
    const tones = new Set(["Giải tích 1", "Vật lý 1", "Cơ học kết cấu", "Nhập môn phần mềm", "Tiếng Anh 2", "Đồ án nền móng", "Thủy lực", "Xác suất thống kê"].map(courseTone));
    expect(tones.size).toBeGreaterThan(2);
  });

  it("adds nothing for a screen reader: the name stands beside it", () => {
    const { container } = render(<><CourseMark name="Giải tích 1" /><PersonMark name="Nguyễn Văn An" /><DoneMark /></>);
    for (const mark of container.children) expect(mark).toHaveAttribute("aria-hidden", "true");
  });
});
