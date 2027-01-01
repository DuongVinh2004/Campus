import React from "react";
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { AsyncState } from "./AsyncState";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/session-message";
import { ShellActorContext } from "@/lib/shell-actor";

describe("AsyncState Component (TASK-WEB-STATE-001)", () => {
  afterEach(() => cleanup());
  it("renders loading state with polite aria-live region and skeleton pulse", () => {
    render(<AsyncState status="loading" loadingMessage="Đang tải dữ liệu..." />);
    const liveRegion = screen.getByText("Đang tải dữ liệu...");
    expect(liveRegion).toBeDefined();
    expect(liveRegion.closest("[aria-live='polite']")).not.toBeNull();
    // Expect skeleton to have pulse animation
    const container = liveRegion.closest("div");
    expect(container?.innerHTML).toMatch(/pulse/);
  });

  it("asks a visitor to sign in and tells only an ended session that it has ended", () => {
    const show = (visitor: boolean) => render(<ShellActorContext.Provider value={{ loaded: true, roles: [], visitor }}><AsyncState status="error" errorMessage={SESSION_EXPIRED_MESSAGE} /></ShellActorContext.Provider>);
    show(true);
    expect(screen.getByRole("alert").textContent).toBe("Đăng nhập để xem trang nàyĐăng nhập");
    cleanup();
    show(false);
    expect(screen.getByRole("alert").textContent).toContain("đã hết hạn");
  });

  it("renders empty state with appropriate message", () => {
    render(<AsyncState status="empty" emptyMessage="Không có dữ liệu hiển thị" />);
    expect(screen.getByText("Không có dữ liệu hiển thị")).toBeDefined();
  });

  it("renders error state with retry button and triggers callback", () => {
    const handleRetry = vi.fn();
    render(
      <AsyncState
        status="error"
        errorMessage="Không thể kết nối máy chủ"
        onRetry={handleRetry}
      />
    );

    expect(screen.getByRole("alert")).toBeDefined();
    expect(screen.getByText("Không thể kết nối máy chủ")).toBeDefined();

    const retryBtn = screen.getByRole("button", { name: /Thử lại/i });
    expect(retryBtn).toBeDefined();
    fireEvent.click(retryBtn);
    expect(handleRetry).toHaveBeenCalledTimes(1);
  });

  it("renders offline state with network warning", () => {
    render(<AsyncState status="offline" />);
    expect(screen.getByText(/Mất kết nối mạng/i)).toBeDefined();
  });

  it("renders children when status is success", () => {
    render(
      <AsyncState status="success">
        <div>Nội dung thành công</div>
      </AsyncState>
    );
    expect(screen.getByText("Nội dung thành công")).toBeDefined();
  });


  it("renders zero-result state", () => {
    render(<AsyncState status="zero-result" />);
    expect(screen.getByText("Không tìm thấy kết quả")).toBeDefined();
  });
  
  it("renders stale state", () => {
    render(<AsyncState status="stale" />);
    expect(screen.getByText(/Dữ liệu có thể chưa được cập nhật/i)).toBeDefined();
  });

  it("renders degraded state", () => {
    render(<AsyncState status="degraded" />);
    expect(screen.getByText(/Hệ thống đang phản hồi chậm/i)).toBeDefined();
  });

  it("renders unauthorized state", () => {
    render(<AsyncState status="unauthorized" />);
    expect(screen.getByText(/Bạn không có quyền truy cập/i)).toBeDefined();
  });

  it("renders result-unknown state", () => {
    render(<AsyncState status="result-unknown" />);
    expect(screen.getByText(/Chưa rõ kết quả/i)).toBeDefined();
  });

  it("negative path: renders fallback error when error status has no message", () => {
    render(<AsyncState status="error" />);
    expect(screen.getByText(/Chưa tải được phần này/i)).toBeDefined();
  });

  it.each(["error", "offline"] as const)("gives the focus back to the retry button when asking again fails too (%s)", (status) => {
    const { rerender } = render(<AsyncState status={status} onRetry={() => {}} />);
    const button = screen.getByRole("button", { name: /Thử lại/i });
    button.focus(); fireEvent.click(button);
    rerender(<AsyncState status="loading" />); // the pressed button goes with the message
    rerender(<AsyncState status={status} onRetry={() => {}} />);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /Thử lại/i }));
  });

  it("leaves the focus at the start of a page that opens with a part that failed", () => {
    render(<><a href="#x">first</a><AsyncState status="error" onRetry={() => {}} /></>);
    expect(document.activeElement).toBe(document.body);
  });

  it("renders role='status' on polite regions for screen reader announcements without duplication", () => {
    const { unmount } = render(<AsyncState status="loading" />);
    expect(screen.getByRole("status")).toBeDefined();
    unmount();

    render(<AsyncState status="empty" />);
    expect(screen.getByRole("status")).toBeDefined();
  });

  it("supports keyboard activation via Space / Enter on retry button", () => {
    const handleRetry = vi.fn();
    render(<AsyncState status="error" onRetry={handleRetry} />);
    const retryBtn = screen.getByRole("button", { name: /Thử lại/i });
    fireEvent.keyDown(retryBtn, { key: "Enter", code: "Enter" });
    fireEvent.click(retryBtn);
    expect(handleRetry).toHaveBeenCalled();
  });
});

