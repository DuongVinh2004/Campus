import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AgentBriefPanel } from "./AgentBriefPanel";
import { staffApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/campus-ops-api")>("@/lib/campus-ops-api");
  return { ...actual, staffApi: { agentBrief: vi.fn() } };
});

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("AgentBriefPanel", () => {
  it("shows facts, the verified rule text and a draft that only fills the reply box", async () => {
    vi.mocked(staffApi.agentBrief).mockResolvedValue({
      ticket_id: "t-1", facts: ["Loại hồ sơ: Giấy xác nhận; trạng thái: SUBMITTED."],
      rules: { response_class: "grounded_answer", text: "Giấy xác nhận cấp trong 03 ngày làm việc.", citations: [] },
      draft_reply: "Chào em, giấy xác nhận được cấp trong 03 ngày làm việc.", note: "Cán bộ kiểm tra và tự gửi.",
    });
    const onUseDraft = vi.fn();
    render(<AgentBriefPanel ticketId="t-1" onUseDraft={onUseDraft} />);
    fireEvent.click(screen.getByTestId("agent-brief-load"));
    await waitFor(() => expect(screen.getAllByText(/03 ngày làm việc\./).length).toBe(2));   // rule text and draft
    expect(screen.getByText(/trạng thái: đã gửi, chờ tiếp nhận/)).toBeTruthy();
    fireEvent.click(screen.getByTestId("agent-brief-use"));
    expect(onUseDraft).toHaveBeenCalledWith("Chào em, giấy xác nhận được cấp trong 03 ngày làm việc.");
    expect(staffApi.agentBrief).toHaveBeenCalledTimes(1);
  });

  it("numbers the sources and names them, without the server's own marks", async () => {
    vi.mocked(staffApi.agentBrief).mockResolvedValue({
      ticket_id: "t-1", facts: [], draft_reply: null, note: "",
      rules: { response_class: "grounded_answer", text: "Đăng ký trong 10 ngày. [CIT-005]\nNộp lệ phí. [CIT-002][CIT-005]",
        citations: [{ source_title: "Quy chế 1486", locator: { page_start: 11, page_end: 12 } }, { source_title: "Sổ tay sinh viên" }] },
    });
    render(<AgentBriefPanel ticketId="t-1" onUseDraft={vi.fn()} />);
    fireEvent.click(screen.getByTestId("agent-brief-load"));
    const sources = await screen.findByRole("list", { name: "Nguồn" });
    expect(Array.from(sources.children, item => item.textContent)).toEqual(["Quy chế 1486, Trang 11–12", "Sổ tay sinh viên"]);
    expect(screen.getByText(/Nộp lệ phí/).textContent).toBe("Đăng ký trong 10 ngày. [2]\nNộp lệ phí. [1][2]");
  });

  it("says no rule was found and offers no draft when the answer was refused", async () => {
    vi.mocked(staffApi.agentBrief).mockResolvedValue({
      ticket_id: "t-2", facts: [], rules: { response_class: "safe_refusal", text: "x", citations: [] }, draft_reply: null, note: "n",
    });
    render(<AgentBriefPanel ticketId="t-2" onUseDraft={vi.fn()} />);
    fireEvent.click(screen.getByTestId("agent-brief-load"));
    await waitFor(() => expect(screen.getByText("Chưa tìm thấy quy định phù hợp trong kho tài liệu.")).toBeTruthy());
    expect(screen.queryByTestId("agent-brief-use")).toBeNull();
  });

  it("says in the server's words when the rules can be asked again", async () => {
    const text = "Hôm nay hệ thống đã dùng hết lượt hỏi AI nên mình chưa trả lời được câu này. Bạn vui lòng hỏi lại vào ngày mai.";
    vi.mocked(staffApi.agentBrief).mockResolvedValue({
      ticket_id: "t-3", facts: [], rules: { response_class: "system_error", text, citations: [] }, draft_reply: null, note: "n",
    });
    render(<AgentBriefPanel ticketId="t-3" onUseDraft={vi.fn()} />);
    fireEvent.click(screen.getByTestId("agent-brief-load"));
    expect(await screen.findByText(text)).toBeTruthy();
    expect(screen.queryByText(/ít phút/)).toBeNull();
  });
});
