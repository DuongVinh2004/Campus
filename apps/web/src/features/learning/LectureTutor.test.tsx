import React from "react";
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { StudyAnswer, StudyCapability } from "../../lib/data/api/learning-gateway";
import { ConfirmProvider } from "../../components/shared/ConfirmProvider";
import { LectureTutor, loadTutorHistory, pageRanges } from "./LectureTutor";
import { LectureTutorSettings } from "./LectureTutorSettings";

const actorId = "actor-test";
const versionId = "0193a5b2-0000-7000-8000-000000000001";
const materialId = "0193a5b2-0000-7000-8000-000000000002";
const capability: StudyCapability = { available: true, modes: ["ask", "explain", "example", "summary", "quiz", "check", "hint"] };
const QUOTE = "Trong giới hạn đàn hồi, σ = E · ε.";

function answer(extra: Partial<StudyAnswer> = {}): StudyAnswer {
  return { status: "ANSWERED", mode: "ask", answer: "Theo trang 3, $\\sigma = E\\varepsilon$.", citations: [{ page_no: 3, quote: QUOTE, kind: "PAGE", source: "PDF" }],
    follow_ups: ["Mô đun đàn hồi của thép là bao nhiêu?"], quiz: [], verdict: null, illustrative: false, remaining_today: 59, ...extra };
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => { window.localStorage.clear(); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function bodies() { return fetchMock.mock.calls.map(([, init]) => JSON.parse(String((init as RequestInit).body))); }
function setup(extra: Partial<React.ComponentProps<typeof LectureTutor>> = {}) {
  const onSource = vi.fn();
  const view = render(<LectureTutor actorId={actorId} versionId={versionId} pageNo={1} capability={capability} onSource={onSource} {...extra} />);
  return { onSource, ...view };
}

describe("LectureTutor", () => {
  it("asks about the whole lecture, shows the checked quote and opens the cited page with the quote", async () => {
    fetchMock.mockResolvedValueOnce(json(answer()));
    const { onSource } = setup();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "σ = E·ε là gì?" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    expect(await screen.findByText("Có trong bài giảng")).toBeInTheDocument();
    expect(fetchMock.mock.calls[0][0]).toBe(`/v1/learning/versions/${versionId}/study-questions`);
    expect(bodies()[0]).toMatchObject({ mode: "ask", question: "σ = E·ε là gì?", page_no: 1, history: [] });
    expect(document.querySelector(".katex")).not.toBeNull();                 // the formula is typeset
    expect(screen.getByText("Còn 59 câu hôm nay", { exact: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Mở trang 3 và tô sáng đoạn trích" }));
    expect(onSource).toHaveBeenCalledWith(3, QUOTE);
  });

  it("keeps the conversation in this browser and sends it back as history", async () => {
    fetchMock.mockResolvedValueOnce(json(answer())).mockResolvedValueOnce(json(answer({ answer: "Khoảng 200 GPa." })));
    setup();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "Câu 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await screen.findByText("Có trong bài giảng");
    fireEvent.click(screen.getByRole("button", { name: "Mô đun đàn hồi của thép là bao nhiêu?" }));
    await screen.findByText("Khoảng 200 GPa.");
    expect(bodies()[1].history).toEqual([{ role: "student", text: "Câu 1" }, { role: "assistant", text: "Theo trang 3, $\\sigma = E\\varepsilon$." }]);
    expect(loadTutorHistory(actorId, versionId)).toHaveLength(4);
    expect(loadTutorHistory("another-actor", versionId)).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Cuộc hỏi mới" }));
    await waitFor(() => expect(loadTutorHistory(actorId, versionId)).toHaveLength(0));
  });

  it("does not show an unverified answer and offers the pages that may help", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ status: "UNVERIFIED", answer: null, citations: [], follow_ups: [], related_pages: [{ page_no: 2, heading: "Chương 2" }] })));
    const { onSource } = setup();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "?" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    expect(await screen.findByText(/không hiển thị, để tránh sai/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Trang 2: Chương 2" }));
    expect(onSource).toHaveBeenCalledWith(2);
  });

  it.each(["OUT_OF_SCOPE", "NOT_IN_MATERIAL", "UNVERIFIED", "HOMEWORK", "CLARIFY"] as const)("stays on the page when a %s reply leaves its empty lists out", async status => {
    const { quiz: _quiz, citations: _citations, follow_ups: _follow, ...bare } = answer({ status, answer: "Câu trả lời từ chối." });
    fetchMock.mockResolvedValueOnce(json(bare));
    const { unmount } = setup();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "Thủ đô nước Pháp là gì?" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await waitFor(() => expect(document.querySelector(`[data-status=${status}]`)).not.toBeNull());
    // A conversation kept by an earlier version opens as well.
    const key = Object.keys(window.localStorage).find(k => k.startsWith("campus247.lecture-tutor"))!;
    window.localStorage.setItem(key, JSON.stringify([{ id: "a", role: "assistant", text: "", mode: "ask", page: 1, answer: bare }]));
    unmount(); setup();
    expect(document.querySelector(`[data-status=${status}]`)).not.toBeNull();
  });

  it("asks before the conversation is cleared", async () => {
    fetchMock.mockResolvedValueOnce(json(answer()));
    render(<ConfirmProvider><LectureTutor actorId={actorId} versionId={versionId} pageNo={1} capability={capability} onSource={vi.fn()} /></ConfirmProvider>);
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "Câu 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await screen.findByText("Có trong bài giảng");
    fireEvent.click(screen.getByRole("button", { name: "Cuộc hỏi mới" }));
    fireEvent.click(await screen.findByRole("button", { name: "Giữ lại" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(loadTutorHistory(actorId, versionId)).toHaveLength(2);
  });

  it("asks about a passage selected in the reader", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ mode: "explain" })));
    const selection = { version_id: versionId, page_no: 4, anchor: { kind: "TEXT" as const, text_quote: { exact: "σ = N / A", prefix: "", suffix: "" } } };
    setup({ request: { sequence: 1, selection } as never });
    expect(await screen.findByText(/Đoạn đã chọn ở trang 4/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await screen.findByText("Có trong bài giảng");
    expect(bodies()[0]).toMatchObject({ mode: "explain", question: "", page_no: 4, quote: "σ = N / A" });
  });

  it("grades a self-check answer against the lecture", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ mode: "quiz", answer: "Hai câu:", citations: [], quiz: [{ id: "q1", question: "Định luật Hooke là gì?", page_no: 3 }] })))
      .mockResolvedValueOnce(json(answer({ mode: "check", verdict: "PARTIAL", answer: "Thiếu điều kiện đàn hồi." })));
    setup();
    fireEvent.click(screen.getByRole("button", { name: "Cho tôi câu hỏi tự kiểm tra" }));
    fireEvent.change(await screen.findByPlaceholderText("Câu trả lời của bạn"), { target: { value: "σ = Eε" } });
    fireEvent.click(screen.getByRole("button", { name: "Chấm" }));
    expect(await screen.findByText("Đúng một phần")).toBeInTheDocument();
    expect(bodies()[1]).toMatchObject({ mode: "check", question: "Định luật Hooke là gì?", page_no: 3, student_answer: "σ = Eε" });
  });

  it("only offers the modes the lecturer allowed and explains the daily limit", async () => {
    fetchMock.mockResolvedValueOnce(json({ code: "STUDY_DAILY_LIMIT" }, 429));
    setup({ capability: { available: true, modes: ["ask"] } });
    expect(screen.queryByRole("radio", { name: "Tự kiểm tra" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "Câu hỏi" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    expect((await screen.findAllByText(/hỏi đủ số câu/)).some(node => node.getAttribute("role") === "status")).toBe(true);
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();                 // trying again would be refused too
    expect(screen.getByLabelText("Câu hỏi cho trợ giảng")).toBeDisabled();
  });
});

describe("LectureTutorSettings", () => {
  it("saves through the confirmation flow, with grading going along with self-check", async () => {
    const confirmWrite = vi.fn().mockResolvedValue({});
    const onSaved = vi.fn();
    render(<LectureTutorSettings actorId={actorId} materialId={materialId} versionId={versionId} onSaved={onSaved} onOpenPage={vi.fn()}
      confirmWrite={confirmWrite as never}
      capability={{ available: false, modes: [], manage: true, real_materials_allowed: true, settings: { enabled: false, modes: ["ask", "quiz", "check"], revision: 2 } }} />);
    fireEvent.click(screen.getByLabelText("Cho sinh viên hỏi trợ giảng AI trên học liệu này"));
    fireEvent.click(screen.getByRole("button", { name: "Lưu cài đặt" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(confirmWrite).toHaveBeenCalledWith(`/materials/${materialId}/study-assistant`, { revision: 2, enabled: true, modes: ["ask", "quiz", "check"] },
      "study-assistant-settings", "Cài đặt trợ giảng AI", "PUT");
  });
});

describe("LectureTutor while an answer is on its way", () => {
  it("keeps what is typed when Enter is pressed, and sends nothing", async () => {
    fetchMock.mockReturnValue(new Promise(() => {}));
    setup();
    const box = screen.getByLabelText("Câu hỏi cho trợ giảng");
    fireEvent.change(box, { target: { value: "Câu 1" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(box).toHaveValue(""));
    fireEvent.change(box, { target: { value: "Câu hỏi tiếp theo" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box).toHaveValue("Câu hỏi tiếp theo");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("LectureTutor after the review of 25/12/2026", () => {
  it("sends a question that failed once more, and leaves one question in the conversation", async () => {
    fetchMock.mockResolvedValueOnce(json({ code: "LEARNING_AI_UNAVAILABLE" }, 503)).mockResolvedValueOnce(json(answer()));
    setup();
    fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: "Câu 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    fireEvent.click(await screen.findByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText("Có trong bài giảng")).toBeInTheDocument();
    expect(bodies().map(b => b.question)).toEqual(["Câu 1", "Câu 1"]);
    expect(bodies()[1].history).toEqual([{ role: "student", text: "Câu 1" }].slice(1));
    expect(screen.getAllByText("Câu 1")).toHaveLength(1);
    expect(screen.getByText("Trợ giảng đã trả lời.")).toHaveAttribute("role", "status");
  });

  it("shows the page of a hint without the sentence, the pages a summary read, and choices for an unclear question", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ mode: "hint", answer: "Xem lại trang 4.", follow_ups: [], citations: [{ page_no: 4, quote: "", kind: "PAGE", source: "PDF" }] })))
      .mockResolvedValueOnce(json(answer({ mode: "summary", covered_pages: [1, 2, 3, 6] })))
      .mockResolvedValueOnce(json(answer({ status: "CLARIFY", answer: "Trợ giảng chưa rõ.", citations: [], follow_ups: ["Ứng suất pháp?"] })));
    const { onSource } = setup();
    const ask = (text: string) => { fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: text } }); fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" })); };
    ask("gợi ý");
    fireEvent.click(await screen.findByRole("button", { name: "Mở trang 4" }));
    expect(onSource).toHaveBeenCalledWith(4, undefined);
    expect(document.querySelector("blockquote")).toBeNull();
    ask("tóm tắt");
    expect(await screen.findByText("Đã đọc trang 1–3, 6")).toBeInTheDocument();
    ask("cái đó");
    expect(await screen.findByText("Có phải bạn muốn hỏi")).toBeInTheDocument();
    expect(screen.getByText("Cần hỏi rõ hơn")).toBeInTheDocument();
    expect(pageRanges([5, 1, 2])).toBe("1–2, 5");
  });
});

describe("LectureTutor beyond the open lecture", () => {
  const send = (text: string) => { fireEvent.change(screen.getByLabelText("Câu hỏi cho trợ giảng"), { target: { value: text } }); fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" })); };
  const other = "0193a5b2-0000-7000-8000-000000000009";

  it("points to another lecture of the class and takes the question along", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ status: "NOT_IN_MATERIAL", answer: "x", citations: [], follow_ups: [],
      elsewhere: [{ version_id: other, title: "Bài 5", page_no: 2, heading: "Độ võng" }] })));
    const onElsewhere = vi.fn();
    setup({ onElsewhere });
    send("độ võng là gì");
    fireEvent.click(await screen.findByRole("button", { name: "Bài 5, trang 2: Độ võng" }));
    expect(onElsewhere).toHaveBeenCalledWith(other, 2, "độ võng là gì");
  });

  it("says that it cannot see a picture, and names the pages it could not read", async () => {
    fetchMock.mockResolvedValueOnce(json(answer({ status: "FIGURE", answer: "x", citations: [], follow_ups: [], unreadable_pages: [2] })))
      .mockResolvedValueOnce(json(answer({ unreadable_pages: [2, 3] })));
    setup();
    send("hình vẽ gì");
    expect(await screen.findByText(/không xem được hình vẽ/)).toBeInTheDocument();
    send("trang 2, 3 và 4 nói gì");
    expect(await screen.findByText(/Trang 2–3 không có chữ để đọc/)).toBeInTheDocument();
  });

  it("reports a wrong answer once, with its pages only, and not for a lecturer", async () => {
    fetchMock.mockResolvedValueOnce(json(answer())).mockResolvedValueOnce(json({}, 500)).mockResolvedValueOnce(json({ reported: true }));
    const view = setup();
    send("σ là gì");
    fireEvent.click(await screen.findByRole("button", { name: "Báo câu trả lời sai" }));
    expect(await screen.findByText("Chưa báo được. Bạn thử lại sau.", { selector: "p span" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Báo câu trả lời sai" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Báo câu trả lời sai" })).toBeNull());
    expect(bodies()[2]).toEqual({ pages: [3] });
    view.unmount();
    setup({ capability: { ...capability, settings: { enabled: true, modes: ["ask"], revision: 1 } } });
    expect(screen.queryByRole("button", { name: "Báo câu trả lời sai" })).toBeNull();
  });

  it("puts a question brought from elsewhere into the box without sending it", () => {
    const onDraftTaken = vi.fn();
    setup({ draft: { sequence: 1, text: "Em chưa hiểu câu này" }, onDraftTaken });
    expect(onDraftTaken).toHaveBeenCalledOnce();
    expect(screen.getByLabelText("Câu hỏi cho trợ giảng")).toHaveValue("Em chưa hiểu câu này");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
