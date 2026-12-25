// @vitest-environment jsdom
import React from "react";
import { cleanup, render } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DERIVED_LABEL } from "./answer-shapes";
import { AssistantContent, linkCitations } from "./ChatMarkdown";

afterEach(cleanup);
const show = (text: string, answered = true) => render(<AssistantContent content={linkCitations(text, new Set([1, 2, 3]))} answered={answered} />).container;
const words = (root: HTMLElement) => root.textContent!.replace(/\s+/g, " ").trim();

const FEES = "- Chương trình đại trà, từ K67: **533.000 đồng/tín chỉ** [CIT-001]\n- **Chương trình CLC:** 799.500 đồng/tín chỉ [CIT-002]";
const DATES = "- Đăng ký đợt 1 mở từ **04/01/2027** đến **08/01/2027**. [CIT-001]\n- Hạn nộp học phí là ngày **28/02/2027**. [CIT-002]";
const STEPS = "Quy trình mở lớp: Bước 1 Phòng ra thông báo; Bước 2 sinh viên đăng ký; Bước 3 Phòng xếp lịch. [CIT-001]";
const GROUPS = "- Sinh viên được xếp vào 3 nhóm: Nhóm A là chưa đạt; Nhóm B là đạt bậc 2; Nhóm C là đạt bậc 3. [CIT-001]\n- Câu khác không có số. [CIT-002]";
const CONTACT = "- **Tuyển sinh đại học:** 086 9071382 (Phòng 304, Tòa nhà A1) [CIT-001]\n- **Email phòng:** phong@example.edu.vn, máy lẻ 12 [CIT-001]";

describe("the form of an answer", () => {
  it.each([["fees", FEES], ["dates", DATES], ["steps", STEPS], ["groups", GROUPS], ["contact", CONTACT], ["derived", `${GROUPS}\n- **${DERIVED_LABEL}** Bạn thuộc nhóm B. [CIT-001]`],
    ["short", "Điểm B+ ứng với 8,0 đến 8,4. [CIT-001]"], ["note", "> Mình chỉ xác minh được một phần.\n\nCâu một. [CIT-001]"]])("%s: never adds, drops or reorders a word", (_name, text) => {
    const plain = words(show(text, false)); cleanup();
    expect(words(show(text))).toBe(plain);
  });

  it("lays amounts out as rows, with the label apart from the value and its source", () => {
    const rows = [...show(FEES).querySelectorAll(".answer-facts > li")];
    expect(rows.map(row => row.querySelector(".answer-label")!.textContent)).toEqual(["Chương trình đại trà, từ K67: ", "Chương trình CLC:"]);
    expect(rows[0].querySelector(".answer-value")!.textContent).toContain("533.000 đồng/tín chỉ");
    expect(rows[0].querySelector(".answer-value .chat-cite")).not.toBeNull();
  });

  it("marks the day of an event, and leaves the date of a decision alone", () => {
    const days = [...show(DATES).querySelectorAll(".answer-day")];
    expect(days.map(day => [day.getAttribute("data-day"), day.getAttribute("data-month"), day.getAttribute("aria-hidden")])).toEqual([["04", "01/2027", "true"], ["28", "02/2027", "true"]]);
    cleanup();
    expect(show("- Theo Quyết định số 94/QĐ ngày **13/01/2026**, áp dụng từ K70. [CIT-001]\n- Hạn nộp là **28/02/2027**. [CIT-002]").querySelector(".answer-dates")).toBeNull();
  });

  it("reads numbered steps and a run of members as a list, the numbers of the sources still at the end of the sentence", () => {
    const steps = show(STEPS);
    expect([...steps.querySelectorAll(".answer-step")].map(step => step.textContent!.trim())).toEqual(["Bước 1 Phòng ra thông báo;", "Bước 2 sinh viên đăng ký;", "Bước 3 Phòng xếp lịch. 1"]);
    expect([...steps.querySelectorAll(".chat-cite")].map(cite => cite.closest(".answer-step")!.textContent)).toEqual(["Bước 3 Phòng xếp lịch. 1"]);
    cleanup();
    expect(show(GROUPS).querySelectorAll(".answer-part")).toHaveLength(3);
  });

  it("sets a conclusion apart from the sentences of the source", () => {
    const list = show(`${GROUPS}\n- **${DERIVED_LABEL}** Bạn thuộc nhóm B. [CIT-001]`);
    expect(list.querySelectorAll(".answer-derived")).toHaveLength(1);
    expect(list.querySelector(".answer-derived")!.textContent).toContain("Bạn thuộc nhóm B.");
  });

  it("makes a telephone number one that can be pressed, and nothing that only looks like one", () => {
    const links = [...show(`${CONTACT}\n- Tổng đài (024) 3869 1455, mức 1.066.000 đồng, mã 451794, số 338/TB, năm 2026–2027. [CIT-001]`).querySelectorAll("a")];
    expect(links.map(link => link.getAttribute("href"))).toEqual(["tel:0869071382", "mailto:phong@example.edu.vn", "tel:02438691455"]);
    expect(links.every(link => !link.hasAttribute("target"))).toBe(true);
  });

  it("keeps an ordinary list, and an answer still being written, as they are", () => {
    expect(show("- Sinh viên nộp đơn tại phòng. [CIT-001]\n- Đơn có chữ ký phụ huynh. [CIT-001]").querySelector("[class*=answer-]")).toBeNull();
    cleanup();
    expect(show(FEES, false).querySelector("[class*=answer-]")).toBeNull();
  });

  it("does not follow an address written into an answer that is no telephone number", () => {
    const root = show("[gọi](javascript:alert(1)) và [máy](tel:abc) [CIT-001]");
    expect([...root.querySelectorAll("a")].map(link => link.getAttribute("href"))).toEqual(["", ""]);
  });

  it("knows a conclusion by the words the server writes", () => {
    const server = readFileSync(resolve(__dirname, "../../../../../services/api/src/campus247/rag_v2/verification/conclusion.py"), "utf8");
    expect(server).toContain(`LABEL = "${DERIVED_LABEL} "`);
  });
});
