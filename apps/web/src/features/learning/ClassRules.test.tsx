import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ request: vi.fn(), list: vi.fn(), write: vi.fn() }));
vi.mock("../../lib/data/api/learning-gateway", () => ({ LearningGateway: class { request = api.request; list = api.list; write = api.write; } }));

import { reminderKindsFor } from "../notifications/ReminderPreferences";
import { LearningDiscussion } from "./LearningDiscussion";
import { LearningNotifications } from "./LearningNotifications";
import { LearningPresentation } from "./LearningPresentation";
import { SessionPracticeSets } from "./PracticeSets";

const version = "019a0000-0000-7000-8000-000000000001";
const thread = { id: "q1", page_no: 2, body: "Nội dung không phù hợp", visibility: "CLASS", author_id: "student", author_name: "Sinh viên A", revision: 4,
  replies: [{ id: "r1", body: "Trả lời của bạn học", author_id: "classmate", author_name: "Sinh viên B", endorsed: false, revision: 1 }] };

beforeEach(() => { vi.resetAllMocks(); api.write.mockResolvedValue({}); });
afterEach(cleanup);

async function discussion(props: Partial<React.ComponentProps<typeof LearningDiscussion>>) {
  api.list.mockImplementation(async (path: string) => path.includes("questions") ? [thread] : []);
  render(<LearningDiscussion versionId={version} selection={null} pageNo={2} canManage={false} onAnnotationsChange={() => {}} {...props} />);
  fireEvent.click(await screen.findByRole("button", { name: /^Hỏi đáp/ }));
  await screen.findByText(thread.body);
}

describe("words that should not stay in a class", () => {
  it("lets a lecturer take a question down after reading it again, with a reason for its author", async () => {
    await discussion({ canManage: true, actorId: "lecturer" });
    fireEvent.click(screen.getByRole("button", { name: "Gỡ câu hỏi" }));
    const dialog = await screen.findByRole("dialog", { name: "Gỡ câu hỏi" });
    expect(within(dialog).getByText(thread.body)).toBeTruthy();
    expect(api.write).not.toHaveBeenCalled();
    fireEvent.change(within(dialog).getByLabelText(/Lý do/), { target: { value: "  Không liên quan đến bài học.  " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Gỡ" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/questions/q1", { status: "ARCHIVED", revision: 4, reason: "Không liên quan đến bài học." }, "PATCH"));
    expect(await screen.findByText("Đã gỡ câu hỏi và báo cho người viết.")).toBeTruthy();
  });

  it("lets people withdraw only what they wrote, without asking them why", async () => {
    await discussion({ actorId: "classmate" });
    expect(screen.queryByRole("button", { name: "Gỡ câu hỏi" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Rút lại câu hỏi" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Rút lại câu trả lời" }));
    const dialog = await screen.findByRole("dialog", { name: "Rút lại câu trả lời" });
    expect(within(dialog).queryByLabelText(/Lý do/)).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "Rút lại" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/replies/r1", { status: "ARCHIVED", revision: 1 }, "PATCH"));
  });

  it("asks before a note is deleted, and says that it is gone", async () => {
    const note = { id: "n1", page_no: 2, body: "Ghi chú của em", revision: 3, status: "ACTIVE" };
    api.list.mockImplementation(async (path: string) => path.includes("annotations") ? [note] : []);
    render(<LearningDiscussion versionId={version} selection={null} pageNo={2} canManage={false} actorId="student" onAnnotationsChange={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Xóa ghi chú" }));
    const dialog = await screen.findByRole("dialog", { name: "Xóa ghi chú" });
    expect(within(dialog).getByText(note.body)).toBeTruthy();
    expect(api.write).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Xóa" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/me/annotations/n1", { status: "ARCHIVED", revision: 3 }, "PATCH"));
    expect(await screen.findByText("Đã xóa ghi chú.")).toBeTruthy();
  });

  it("keeps an archived class readable without the forms the server would refuse", async () => {
    await discussion({ canManage: true, actorId: "lecturer", closed: true });
    expect(screen.getByText(/Lớp đã lưu trữ nên không nhận câu hỏi/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Gửi câu hỏi" })).toBeNull();
    expect(screen.queryByText("Trả lời câu hỏi này")).toBeNull();
    expect(screen.queryByRole("button", { name: "Xác nhận câu trả lời" })).toBeNull();
    expect(screen.getByRole("button", { name: "Gỡ câu trả lời" })).toBeTruthy(); // moderation goes on
  });

  it("tells the author what was taken down and why", async () => {
    api.list.mockResolvedValue([{ id: "n1", title: "Bài 1", version_id: version, material_id: "m1", read_at: null, revision: 1, created_at: "2026-12-22T02:00:00Z",
      event_type: "QUESTION_REMOVED", question_id: "q1", page_no: 2, reason: "Không liên quan." }]);
    render(<LearningNotifications onOpen={() => {}} />);
    fireEvent.click(await screen.findByText(/Cập nhật học liệu/));
    expect(await screen.findByText(/Giảng viên đã gỡ câu hỏi của bạn · Trang 2 · Lý do: Không liên quan\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mở bài giảng" })).toBeTruthy(); // not "open the question": it is gone
  });
});

describe("a question set has an end", () => {
  const items = [{ id: "i1", kind: "short_answer", prompt: "Câu gõ nhầm", options: [], answer: [], accepted: ["x"], explanation: "", citations: [{ page_no: 1, quote: "q" }], revision: 1 }];
  const show = async (status: string) => {
    const set = { id: "s1", title: "Ôn chương 1", status, revision: 3, item_count: 1 };
    api.list.mockResolvedValue([set]);
    api.request.mockResolvedValue({ ...set, items });
    render(<SessionPracticeSets sessionId="ses" materials={[]} canManage actorId="lecturer" />);
    await screen.findByText("Câu gõ nhầm");
  };

  it("retires a published set only after saying that it does not come back", async () => {
    await show("PUBLISHED");
    expect(screen.queryByRole("button", { name: "Gỡ câu: Câu gõ nhầm" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Thu hồi bộ câu hỏi" }));
    const dialog = await screen.findByRole("dialog", { name: "Thu hồi “Ôn chương 1”?" });
    expect(within(dialog).getByText(/không công bố lại được/)).toBeTruthy();
    expect(api.write).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Thu hồi bộ câu hỏi" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/practice-sets/s1/retirement", { revision: 3 }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("takes a question out of a draft with the revision of the set", async () => {
    await show("DRAFT");
    fireEvent.click(screen.getByRole("button", { name: "Gỡ câu: Câu gõ nhầm" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/practice-items/i1/removal", { revision: 3 }));
  });
});

describe("a presentation somebody left open", () => {
  const row = (version_id: string) => ({ id: "p1", offering_id: "o1", version_id, host_id: "other-lecturer", page_no: 1, sequence: 1, status: "ACTIVE", revision: 1 });
  const strip = (canManage: boolean) => render(<LearningPresentation offeringId="o1" versionId={version} actorId="lecturer" canManage={canManage} pageNo={1} onPresentation={() => {}} />);

  it("can be ended by another lecturer of the class, also from another lecture, before a new one starts", async () => {
    api.list.mockResolvedValue([row("019a0000-0000-7000-8000-000000000009")]);
    api.write.mockResolvedValue({ ...row("019a0000-0000-7000-8000-000000000009"), status: "ENDED", sequence: 2 });
    strip(true);
    expect(await screen.findByText(/phiên trình bày ở tài liệu khác/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bắt đầu trình bày" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Kết thúc phiên đang mở" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("/presentations/p1/end", {}));
    expect(await screen.findByRole("button", { name: "Bắt đầu trình bày" })).toBeTruthy();
  });

  it("offers a student only to watch", async () => {
    api.list.mockResolvedValue([row(version)]);
    strip(false);
    expect(await screen.findByRole("button", { name: /Xem cùng/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Kết thúc/ })).toBeNull();
  });
});

it("lets people in classes switch the class news off, while the learning pages are on", () => {
  expect(reminderKindsFor(["STUDENT"], true, true)).toEqual(["learning"]);
  expect(reminderKindsFor(["LECTURER"], false, true)).toEqual(["learning"]);
  expect(reminderKindsFor(["SUPPORT_OFFICER"], false, true)).toEqual([]);
  expect(reminderKindsFor(["STUDENT"], true, false)).toEqual([]);
});
