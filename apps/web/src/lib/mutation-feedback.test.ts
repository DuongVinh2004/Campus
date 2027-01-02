import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TRAINING_ACTION_MESSAGES, installMutationObserver, isSilent, successMessage, type MutationOutcome } from "./mutation-feedback";

describe("successMessage", () => {
  it.each([
    ["POST", "/v1/staff/tickets/t1/claim", "Đã nhận xử lý hồ sơ."],
    ["POST", "/v1/staff/tickets/t1/status", "Đã cập nhật trạng thái hồ sơ."],
    ["POST", "/v1/rooms/requests/b1/decision", "Đã báo kết quả cho người gửi yêu cầu phòng."],
    ["POST", "/v1/rooms/bookings/b1/cancel", "Đã hủy lượt đặt phòng."],
    ["POST", "/v1/announcements:withdraw-confirm", "Đã thu hồi thông báo."],
    ["DELETE", "/v1/announcements/a1/draft", "Đã xóa bản nháp thông báo."],
    ["POST", "/v1/learning/questions/q1/replies", "Đã gửi trả lời."],
    ["POST", "/v1/learning/versions/v1/questions", "Đã gửi câu hỏi."],
    ["POST", "/v1/learning/replies/r1/endorse", "Đã xác nhận câu trả lời."],
    ["POST", "/v1/learning/versions/v1/publish", "Đã công bố học liệu."],
    ["DELETE", "/v1/students/me/schedule/events/e1", "Đã cập nhật lịch cá nhân."],
    ["POST", "/v1/students/me/schedule/events", "Đã cập nhật lịch cá nhân."], // ends like the stream of an answer, which stays silent
    ["DELETE", "/v1/learning/me/something/1", "Đã xóa."],
    ["POST", "/v1/answer-gap-reports", "Đã gửi báo thiếu thông tin."],
    ["POST", "/v1/knowledge/platform/documents/v1/approve", "Đã duyệt tài liệu."],
    ["POST", "/v1/policy-rules/drafts/d1/review", "Đã ghi kết quả duyệt."],
    ["PATCH", "/v1/learning/unknown/1", "Đã lưu thay đổi."],
  ])("%s %s → %s", (method, url, message) => {
    expect(successMessage(method, url)).toBe(message);
  });

  it.each([
    ["POST", "/v1/rooms/book/preview"],
    ["POST", "/v1/rooms/book"],
    ["POST", "/v1/nudges/k1/done"],
    ["POST", "/v1/nudges/k1/restore"],
    ["POST", "/v1/announcements:audience-preview"],
    ["POST", "/v1/announcements/drafts"],
    ["PUT", "/v1/announcements/a1/draft"],
    ["POST", "/v1/announcements:publish-confirm"],
    ["POST", "/v1/announcements/a1:publish-preview"],
    ["POST", "/v1/policy-simulator/evaluate"],
    ["POST", "/v1/staff/tickets/t1/agent-brief"],
    ["POST", "/v1/learning/action-previews"],
    ["PUT", "/v1/learning/me/reader-state/v1"],
    ["POST", "/v1/conversations"],
    ["POST", "/v1/notifications/n1/read"],
    ["POST", "/v1/knowledge/platform/search-preview"],
    ["POST", "/v1/input/image:ocr"],
    ["POST", "/v1/input/voice:transcribe"],
    ["POST", "/v1/conversations/c1/messages:stream"],
    ["POST", "/v1/assistant/surface:resolve"],
    // Asked for an answer; nothing was kept, so nothing may say "saved".
    ["POST", "/v1/procedures/runs:from-text"],
    ["POST", "/v1/policy-simulator/what-if"],
    ["POST", "/v1/learning/versions/v1/explain"],
    ["POST", "/v1/learning/versions/v1/study-reports"],
    ["POST", "/v1/learning/practice-sets/s1/draft-questions"],
    ["POST", "/v1/policy-rules/drafts/d1/validate"],
    ["POST", "/v1/knowledge/platform/crawl-sources/s1/run"],
  ])("%s %s stays silent", (method, url) => {
    expect(isSilent(method, url)).toBe(true);
  });
});

describe("installMutationObserver", () => {
  const original = window.fetch;
  let outcomes: MutationOutcome[];
  let stop: () => void;

  beforeEach(() => {
    outcomes = [];
    window.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("fail")) return new Response(JSON.stringify({ detail: "Không đúng thời gian." }), { status: 422 });
      return new Response("{}", { status: 200 });
    }) as typeof fetch;
    stop = installMutationObserver(outcome => outcomes.push(outcome));
  });
  afterEach(() => { stop(); window.fetch = original; });

  it("reports a successful write", async () => {
    await window.fetch("/v1/staff/tickets/t1/claim", { method: "POST" });
    expect(outcomes).toEqual([{ kind: "success", message: "Đã nhận xử lý hồ sơ." }]);
  });

  it("reports the API's own words when a write fails", async () => {
    await window.fetch("/v1/rooms/requests/fail/decision", { method: "POST" });
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(outcomes).toEqual([{ kind: "error", message: "Không đúng thời gian." }]);
  });

  it("does not call a template that was put away a saved one", () => {
    expect([successMessage("DELETE", "/v1/staff/reply-templates/t1"), successMessage("PUT", "/v1/staff/reply-templates/t1")]).toEqual(["Đã lưu trữ mẫu trả lời.", "Đã lưu mẫu trả lời."]);
  });

  it("ignores reads, previews and other sites", async () => {
    await window.fetch("/v1/staff/tickets");
    await window.fetch("/v1/rooms/book/preview", { method: "POST" });
    await window.fetch("https://example.org/v1/tickets", { method: "POST" });
    expect(outcomes).toEqual([]);
  });
});

describe("training office and registration toasts", () => {
  it.each([
    ["POST", "/v1/training/years/y1:submit"],
    ["POST", "/v1/training/years"],
    ["PUT", "/v1/training/years/y1"],
    ["POST", "/v1/training/rounds/r1:open"],
    ["DELETE", "/v1/training/sections/s1"],
    ["POST", "/v1/training/curricula:import-preview"],
    ["POST", "/v1/registration/enrolments"],
    ["DELETE", "/v1/registration/enrolments/e1"],
  ])("%s %s is a preview and stays silent", (method, url) => {
    expect(isSilent(method, url)).toBe(true);
  });

  it("toasts confirmations, generically until the action is known", () => {
    expect(successMessage("POST", "/v1/training/previews/pv-1:confirm")).toBe("Đã lưu thay đổi.");
    expect(successMessage("POST", "/v1/registration/previews/pv-1:confirm")).toBe("Đã lưu thay đổi.");
    expect(successMessage("POST", "/v1/training/curricula:import")).toBe("Đã nhập chương trình đào tạo.");
  });

  it("has a message for every action the service can confirm", () => {
    const actions = ["year.create", "year.update", "year.delete", "year.submit", "year.amend", "year.approve", "year.return", "decision.create",
      "term.create", "term.update", "term.delete", "round.create", "round.update", "round.delete", "round.open", "round.close", "department.create", "course.create",
      "course.update", "course.delete", "curriculum.import", "curriculum.delete", "curriculum.item_update", "section.create", "section.update",
      "section.cancel", "section.enrol_class", "section.assign", "meeting.create", "meeting.update", "meeting.delete",
      "exam.create", "exam.update", "exam.delete", "term.publish", "term.finalize", "meeting.change", "wishes.open_section", "withdrawal.decide",
      "wishes.decline", "enrol.create", "enrol.cancel", "enrol.swap", "queue.join", "queue.leave", "withdrawal.create", "withdrawal.retract", "wish.create", "wish.retract"];
    expect(actions.filter(a => !TRAINING_ACTION_MESSAGES[a])).toEqual([]);
    expect(TRAINING_ACTION_MESSAGES["term.finalize"]).toBe("Đã chốt danh sách lớp.");
    expect(TRAINING_ACTION_MESSAGES["meeting.change"]).toBe("Đã điều chỉnh buổi học.");
  });

  it("has a sentence for every action of classes, marks and accounts, and is silent until it is confirmed", () => {
    const actions = ["attendance.save", "leave.create", "leave.cancel", "leave.decide", "grades.scheme", "grades.save", "grades.share", "grades.recognise", "grades.submit",
      "grades.approve", "grades.return", "grades.publish", "grades.publish_many", "grades.due", "grades.change_propose", "grades.change_decide", "grades.change_apply", "grades.change_withdraw",
      "account.create", "account.import", "account.update", "account.reset_password", "account.reset_second_step", "account.clear_contact",
      "advising.assign", "advising.end", "advising.contact", "assignment.save", "assignment.cancel", "assignment.submit", "assignment.mark", "assignment.return", "exam_list.build", "exam_list.move", "exam_list.proctors",
      "exam_list.publish", "exam_list.presence", "exam_request.create", "exam_request.cancel", "exam_request.decide", "grades.appeal_keep", "grades.appeal_confirm", "teaching.request", "teaching.retract", "teaching.decide", "makeup.set", "makeup.cancel"];
    expect(actions.filter(a => !TRAINING_ACTION_MESSAGES[a])).toEqual([]);
    for (const url of ["/v1/account/second-step:begin", "/v1/classes/previews", "/v1/grades/previews", "/v1/grades/sections/s1:import-preview?revision=1", "/v1/admin/accounts/previews", "/v1/admin/accounts/import-preview",
      "/v1/assignments/previews", "/v1/assignments/a1/files", "/v1/assignments/sections/s1:marks-preview", "/v1/exam-lists/requests/previews", "/v1/advising/previews"]) expect(isSilent("POST", url), url).toBe(true);
    for (const url of ["/v1/classes/previews/p1:confirm", "/v1/grades/previews/p1:confirm", "/v1/admin/accounts/previews/p1:confirm", "/v1/account/password", "/v1/assignments/previews/p1:confirm", "/v1/exam-lists/previews/p1:confirm",
      "/v1/exam-lists/requests/previews/p1:confirm", "/v1/advising/previews/p1:confirm"]) expect(isSilent("POST", url), url).toBe(false);
  });

  it("names the confirmed action in the toast and stays silent on its preview", async () => {
    const original = window.fetch;
    const outcomes: MutationOutcome[] = [];
    window.fetch = vi.fn(async (input: RequestInfo | URL) => String(input).includes("/previews/")
      ? new Response(JSON.stringify({ id: "y1", action: "year.submit", warnings: [], replayed: false }), { status: 200 })
      : new Response(JSON.stringify({ preview_id: "pv", findings: [], effects: [], can_confirm: true }), { status: 200 })) as typeof fetch;
    const stop = installMutationObserver(outcome => outcomes.push(outcome));
    try {
      const { trainingApi } = await import("./training-api");
      const action = trainingApi.submitYear("y1");
      await action.confirm((await action.preview()).preview_id, "k");
      await waitForOutcome(outcomes);
      expect(outcomes).toEqual([{ kind: "success", message: "Đã trình kế hoạch năm học lên Ban Giám hiệu." }]);
    } finally { stop(); window.fetch = original; }
  });

  it("tells a piece of work that was given out from a draft that was saved", async () => {
    const original = window.fetch, outcomes: MutationOutcome[] = [];
    const said = ["Đã lưu bài tập", "Đã giao bài tập"];
    window.fetch = vi.fn(async () => Response.json({ action: "assignment.save", message: said.shift() })) as typeof fetch;
    const stop = installMutationObserver(outcome => outcomes.push(outcome));
    try {
      await window.fetch("/v1/assignments/previews/pv-1:confirm", { method: "POST" });
      await window.fetch("/v1/assignments/previews/pv-2:confirm", { method: "POST" });
      await vi.waitFor(() => expect(outcomes).toHaveLength(2));
      expect(outcomes.map(one => one.message)).toEqual(["Đã lưu bài tập.", "Đã giao bài tập cho lớp."]);
    } finally { stop(); window.fetch = original; }
  });

  it.each([["assignments", "assignment.submit", "Đã nộp bài."], ["exam-lists", "exam_list.build", "Đã lập danh sách dự thi."],
    ["exam-lists/requests", "exam_request.create", "Đã gửi đơn hoãn thi."], ["advising", "advising.assign", "Đã phân công cố vấn học tập."]])("names what was confirmed under /v1/%s too", async (scope, action, message) => {
    const original = window.fetch, outcomes: MutationOutcome[] = [];
    window.fetch = vi.fn(async () => Response.json({ action })) as typeof fetch;
    const stop = installMutationObserver(outcome => outcomes.push(outcome));
    try {
      await window.fetch(`/v1/${scope}/previews/pv-1:confirm`, { method: "POST" });
      await waitForOutcome(outcomes);
      expect(outcomes).toEqual([{ kind: "success", message }]);
    } finally { stop(); window.fetch = original; }
  });
});

describe("whose page a write comes from", () => {
  it("goes with every write, silent ones too, and with nothing else", async () => {
    const { actAs, ACTOR_HEADER } = await import("./acting-as");
    const original = window.fetch;
    const sent: [string, string | null, string | null][] = [];
    window.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      sent.push([String(input), headers.get(ACTOR_HEADER), headers.get("Content-Type")]);
      return new Response("{}", { status: 200 });
    }) as typeof fetch;
    const stop = installMutationObserver(() => {});
    try {
      await window.fetch("/v1/classes/previews", { method: "POST" }); // nobody known yet
      actAs("person-1");
      await window.fetch("/v1/classes/previews", { method: "POST", headers: { "Content-Type": "application/json" } });
      await window.fetch("/v1/classes/previews/p1:confirm", { method: "POST" });
      await window.fetch("/v1/users/me");
      await window.fetch("https://example.org/v1/x", { method: "POST" });
    } finally { actAs(null); stop(); window.fetch = original; }
    expect(sent.map(([, who]) => who)).toEqual([null, "person-1", "person-1", null, null]);
    expect(sent[1][2]).toBe("application/json");
  });
});

async function waitForOutcome(outcomes: MutationOutcome[]) {
  for (let i = 0; i < 20 && outcomes.length === 0; i += 1) await new Promise(resolve => setTimeout(resolve, 0));
}
