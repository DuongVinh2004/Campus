import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({ request: vi.fn(), list: vi.fn(), write: vi.fn() }));
vi.mock("../../lib/data/api/learning-gateway", () => ({
  LearningGateway: class { request = calls.request; list = calls.list; write = calls.write; },
}));

import { SessionPracticeSets } from "./PracticeSets";

const materials = [{ id: "m1", title: "Bài 1", visibility: "VISIBLE", current_published_version_id: "v1", versions: [] }] as never;

beforeEach(() => { calls.request.mockReset(); calls.list.mockReset(); calls.write.mockReset(); });
afterEach(cleanup);

describe("student", () => {
  const set = { id: "s1", title: "Ôn chương 1", status: "PUBLISHED", revision: 3, item_count: 2 };

  it("works through a session: answer, see the result with the cited page, and a final score", async () => {
    calls.list.mockResolvedValue([set]);
    calls.request.mockResolvedValue({ ...set, items: [
      { id: "i1", kind: "single_choice", prompt: "Bê tông chịu lực nào tốt?", options: [{ id: "a", text: "Nén" }, { id: "b", text: "Kéo" }] },
      { id: "i2", kind: "short_answer", prompt: "Vật liệu nào chịu kéo?", options: [] }] });
    calls.write.mockResolvedValueOnce({ correct: true, answer: ["a"], accepted: [], explanation: "Xem trang 1.", citations: [{ page_no: 1, quote: "Bê tông chịu nén tốt" }], next_review_at: "x" });
    calls.write.mockResolvedValueOnce({ correct: false, answer: [], accepted: ["thép"], explanation: "", citations: [], next_review_at: "x" });
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage={false} actorId="u" />);
    fireEvent.click(await screen.findByRole("button", { name: "Ôn tập" }));
    expect(await screen.findByText("Bê tông chịu lực nào tốt?")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Trả lời" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Nén"));
    fireEvent.click(screen.getByRole("button", { name: "Trả lời" }));
    expect(await screen.findByText("Đúng.")).toBeTruthy();
    expect(screen.getByText(/Trang 1: Bê tông chịu nén tốt/)).toBeTruthy();
    expect(calls.write).toHaveBeenCalledWith("/practice-items/i1/attempts", { choices: ["a"] });
    fireEvent.click(screen.getByRole("button", { name: "Câu tiếp theo" }));
    fireEvent.change(await screen.findByLabelText("Câu trả lời"), { target: { value: "gỗ" } });
    fireEvent.click(screen.getByRole("button", { name: "Trả lời" }));
    expect(await screen.findByText("Chưa đúng.")).toBeTruthy();
    expect(screen.getByText("Đáp án chấp nhận: thép")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Xem kết quả" }));
    expect((await screen.findByTestId("practice-summary")).textContent).toContain("đúng 1 câu");
  });

  it("shows a student neither authoring controls nor an empty card when there is nothing to practise", async () => {
    calls.list.mockResolvedValue([]);
    const { container } = render(<SessionPracticeSets sessionId="ses" materials={materials} canManage={false} actorId="u" />);
    await waitFor(() => expect(calls.list).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the server's message when answering fails", async () => {
    calls.list.mockResolvedValue([set]);
    calls.request.mockResolvedValue({ ...set, items: [{ id: "i1", kind: "short_answer", prompt: "Hỏi?", options: [] }] });
    calls.write.mockRejectedValue(new Error("Mất kết nối."));
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage={false} actorId="u" />);
    fireEvent.click(await screen.findByRole("button", { name: "Ôn tập" }));
    fireEvent.change(await screen.findByLabelText("Câu trả lời"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Trả lời" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Mất kết nối.");
  });
});

describe("lecturer", () => {
  it("creates a set from a published file and the new set appears", async () => {
    calls.list.mockResolvedValueOnce([]).mockResolvedValueOnce([{ id: "s9", title: "Bộ mới", status: "DRAFT", revision: 1 }]);
    calls.request.mockResolvedValue({ id: "s9", title: "Bộ mới", status: "DRAFT", revision: 1, items: [] });
    calls.write.mockResolvedValue({ id: "s9" });
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage actorId="u" />);
    fireEvent.change(await screen.findByLabelText("Tên bộ câu hỏi"), { target: { value: "Bộ mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Tạo bộ câu hỏi" }));
    await waitFor(() => expect(calls.write).toHaveBeenCalledWith("/sessions/ses/practice-sets", { version_id: "v1", title: "Bộ mới" }));
    expect(await screen.findByTestId("practice-set-s9")).toBeTruthy();
  });

  it("adds a question with its citation, publishes, and surfaces the server's refusal for a quote that is not on the page", async () => {
    const draft = { id: "s9", title: "Bộ mới", status: "DRAFT", revision: 1, item_count: 1 };
    calls.list.mockResolvedValue([draft]);
    calls.request.mockResolvedValue({ ...draft, items: [{ id: "i1", kind: "single_choice", prompt: "Hỏi?", options: [], answer: ["a"], accepted: [], explanation: "", citations: [{ page_no: 1, quote: "q" }], revision: 1 }] });
    calls.write.mockResolvedValueOnce({ set_revision: 2 });
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage actorId="u" />);
    const form = await screen.findByRole("form", { name: "Thêm câu hỏi" });
    fireEvent.change(screen.getByLabelText("Câu hỏi"), { target: { value: "Bê tông chịu lực nào tốt?" } });
    fireEvent.change(screen.getByLabelText("Lựa chọn 1"), { target: { value: "Nén" } });
    fireEvent.change(screen.getByLabelText("Lựa chọn 2"), { target: { value: "Kéo" } });
    expect((screen.getByLabelText("Lựa chọn 1 là đáp án đúng") as HTMLInputElement).checked).toBe(true);
    fireEvent.change(screen.getByLabelText("Trang có đáp án"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/Đoạn chứng minh/), { target: { value: "Bê tông cốt thép chịu nén tốt" } });
    fireEvent.submit(form);
    await waitFor(() => expect(calls.write).toHaveBeenCalledTimes(1));
    expect(calls.write.mock.calls[0][0]).toBe("/practice-sets/s9/items");
    expect(calls.write.mock.calls[0][1]).toMatchObject({ revision: 1, kind: "single_choice", answer: ["a"], options: [{ id: "a", text: "Nén" }, { id: "b", text: "Kéo" }], citations: [{ page_no: 2, quote: "Bê tông cốt thép chịu nén tốt" }] });
    calls.write.mockRejectedValueOnce(new Error("Kiểm tra thông tin và định dạng tệp học liệu."));
    fireEvent.click(await screen.findByRole("button", { name: "Công bố bộ câu hỏi" }));
    expect((await screen.findAllByRole("alert"))[0].textContent).toContain("Kiểm tra thông tin");
  });

  it("corrects a question of a draft in place and keeps its other citations, and offers no change once the set is out", async () => {
    const item = { id: "i1", kind: "short_answer", prompt: "Cổng mặc định của HTTPS?", options: [], answer: [], accepted: ["443", "cổng 443"], explanation: "Xem trang 2.",
      citations: [{ page_no: 2, quote: "HTTPS dùng cổng 443" }, { page_no: 5, quote: "Bảng các cổng" }], revision: 1 };
    const draft = { id: "s9", title: "Bộ mới", status: "DRAFT", revision: 4, item_count: 1 };
    calls.list.mockResolvedValue([draft]);
    calls.request.mockResolvedValue({ ...draft, items: [item] });
    calls.write.mockResolvedValueOnce({ set_revision: 5 });
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage actorId="u" />);
    fireEvent.click(await screen.findByRole("button", { name: `Sửa câu: ${item.prompt}` }));
    const form = within(screen.getByRole("form", { name: `Sửa câu: ${item.prompt}` }));
    expect(form.getByLabelText("Câu hỏi")).toHaveValue(item.prompt);
    fireEvent.change(form.getByLabelText("Câu hỏi"), { target: { value: "HTTPS dùng cổng nào?" } });
    fireEvent.submit(screen.getByRole("form", { name: `Sửa câu: ${item.prompt}` }));
    await waitFor(() => expect(calls.write).toHaveBeenCalledTimes(1));
    expect(calls.write.mock.calls[0][1]).toMatchObject({ revision: 4, item_id: "i1", prompt: "HTTPS dùng cổng nào?", accepted: ["443", "cổng 443"], citations: item.citations });
    cleanup();
    calls.list.mockResolvedValue([{ ...draft, status: "PUBLISHED" }]);
    calls.request.mockResolvedValue({ ...draft, status: "PUBLISHED", items: [item] });
    render(<SessionPracticeSets sessionId="ses" materials={materials} canManage actorId="u" />);
    expect(await screen.findByText(item.prompt)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Sửa câu/ })).toBeNull();
  });
});

describe("with the AI tutor on for the lecture", () => {
  const withTutor = [{ id: "m1", title: "Bài 1", visibility: "VISIBLE", current_published_version_id: "v1",
    versions: [{ id: "v1", page_count: 12, capabilities: { study_assistant: { available: true, modes: ["ask"] } } }] }] as never;
  const drafted = (n: number) => ({ kind: "single_choice", prompt: `Câu nháp ${n}?`, options: [{ id: "a", text: "Nén" }, { id: "b", text: "Kéo" }], answer: ["b"], accepted: [],
    explanation: "Vì sao.", citations: [{ page_no: 3, quote: "Đoạn trích của trang ba" }] });

  it("drafts questions, saves only the one the lecturer takes and forgets the one left out", async () => {
    const row = { id: "s9", version_id: "v1", title: "Bộ mới", status: "DRAFT", revision: 4, item_count: 0 };
    calls.list.mockResolvedValue([row]);
    calls.request.mockResolvedValue({ ...row, items: [] });
    calls.write.mockResolvedValueOnce({ items: [drafted(1), drafted(2)], dropped: 1 }).mockResolvedValueOnce({ set_revision: 5 }).mockResolvedValueOnce({ items: [], dropped: 6 });
    render(<SessionPracticeSets sessionId="ses" materials={withTutor} canManage actorId="u" />);
    const form = await screen.findByRole("form", { name: "AI soạn nháp từ bài giảng" });
    fireEvent.change(within(form).getByLabelText("đến trang"), { target: { value: "6" } });
    fireEvent.submit(form);
    expect(await screen.findByText("Câu nháp 1?")).toBeInTheDocument();
    expect(calls.write).toHaveBeenCalledWith("/practice-sets/s9/draft-questions", { first_page: 1, last_page: 6 });
    expect(screen.getAllByText("Đáp án: Kéo")).toHaveLength(2);
    expect(screen.getByText("Đã loại 1 câu không đạt kiểm tra.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Bỏ câu: Câu nháp 2?" }));
    expect(screen.queryByText("Câu nháp 2?")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Thêm câu: Câu nháp 1?" }));
    await waitFor(() => expect(screen.queryByText("Câu nháp 1?")).toBeNull());
    expect(calls.write.mock.calls[1]).toEqual(["/practice-sets/s9/items", { ...drafted(1), revision: 4 }, "PUT"]);
    fireEvent.submit(form);
    await waitFor(() => expect(calls.write).toHaveBeenCalledTimes(3));
    expect(await screen.findByText(/Chưa có câu nào đạt kiểm tra/)).toBeInTheDocument();
  });

  it("lets a student take a question to the tutor, and offers it only where the tutor is on", async () => {
    const row = { id: "s1", version_id: "v1", title: "Ôn", status: "PUBLISHED", revision: 1, item_count: 1 };
    const onAsk = vi.fn();
    for (const materialsHere of [withTutor, materials]) {
      calls.list.mockResolvedValue([row]);
      calls.request.mockResolvedValue({ ...row, items: [{ id: "i1", kind: "short_answer", prompt: "Hỏi?", options: [] }] });
      calls.write.mockResolvedValueOnce({ correct: false, answer: [], accepted: ["thép"], explanation: "", citations: [{ page_no: 7, quote: "Thép chịu kéo tốt" }], next_review_at: "x" });
      render(<SessionPracticeSets sessionId="ses" materials={materialsHere} canManage={false} actorId="u" onAsk={onAsk} />);
      fireEvent.click(await screen.findByRole("button", { name: "Ôn tập" }));
      fireEvent.change(await screen.findByLabelText("Câu trả lời"), { target: { value: "gỗ" } });
      fireEvent.click(screen.getByRole("button", { name: "Trả lời" }));
      await screen.findByText("Chưa đúng.");
      if (materialsHere === withTutor) fireEvent.click(screen.getByRole("button", { name: "Hỏi trợ giảng AI về câu này" }));
      else expect(screen.queryByRole("button", { name: "Hỏi trợ giảng AI về câu này" })).toBeNull();
      cleanup();
    }
    expect(onAsk).toHaveBeenCalledExactlyOnceWith("v1", 7, "Em chưa hiểu câu này: Hỏi?");
  });
});
