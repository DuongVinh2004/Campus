"use client";

import React, { type ReactNode, useEffect, useRef } from "react";
import { SESSION_EXPIRED_MESSAGE } from "@/lib/api/session-message";
import { sessionLoginHref } from "@/features/chat/local-session";
import { AlertTriangle, Inbox, LockKeyhole, SearchX, WifiOff } from "lucide-react";

export type AsyncStatus = "loading" | "empty" | "zero-result" | "error" | "offline" | "stale" | "degraded" | "unauthorized" | "result-unknown" | "success";

export interface AsyncStateProps {
  status: AsyncStatus;
  loadingMessage?: string;
  emptyMessage?: string;
  errorMessage?: string;
  onRetry?: () => void;
  autoFocusRetry?: boolean;
  children?: ReactNode;
}

/** What a page shows instead of its content (loading, nothing there, failed) or above it (old data, slow service). */
export function AsyncState({
  status,
  loadingMessage = "Đang tải dữ liệu…",
  emptyMessage = "Không có dữ liệu",
  errorMessage = "Đã xảy ra lỗi khi tải dữ liệu",
  onRetry,
  autoFocusRetry = true,
  children,
}: AsyncStateProps) {
  const retryRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (autoFocusRetry && (status === "error" || status === "offline" || status === "result-unknown") && onRetry) {
      retryRef.current?.focus();
    }
  }, [status, autoFocusRetry, onRetry]);

  const retry = (text: string) => onRetry && (
    <button ref={retryRef} type="button" className="fluent-btn-secondary" onClick={onRetry}>{text}</button>
  );

  switch (status) {
    case "success":
      return <>{children}</>;
    case "loading":
      return (
        <div role="status" aria-live="polite" className="campus-async-loading">
          <div aria-hidden="true">
            {[0, 1, 2].map(row => <span key={row} className="campus-skeleton animate-pulse" />)}
          </div>
          <p>{loadingMessage}</p>
        </div>
      );
    case "empty":
      return <div role="status" aria-live="polite" className="campus-empty-state"><Inbox aria-hidden="true" /><p>{emptyMessage}</p></div>;
    case "zero-result":
      return <div role="status" aria-live="polite" className="campus-empty-state"><SearchX aria-hidden="true" /><p>Không tìm thấy kết quả</p></div>;
    case "stale":
      return (
        <>
          <div role="status" aria-live="polite" className="campus-alert campus-async-note" data-tone="warning">
            <p>Dữ liệu có thể chưa được cập nhật.</p>
            {onRetry && <button type="button" onClick={onRetry} className="campus-text-button">Làm mới</button>}
          </div>
          {children}
        </>
      );
    case "degraded":
      return (
        <>
          <div role="status" aria-live="polite" className="campus-alert campus-async-note" data-tone="warning">
            <p>Hệ thống đang phản hồi chậm. Một số tính năng có thể bị gián đoạn.</p>
          </div>
          {children}
        </>
      );
    case "unauthorized":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <LockKeyhole aria-hidden="true" />
          <h2>Bạn không có quyền truy cập chức năng này</h2>
          <p>Hãy đăng nhập bằng tài khoản được cấp quyền, hoặc nhờ quản trị hệ thống cấp quyền.</p>
        </div>
      );
    case "result-unknown":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <AlertTriangle aria-hidden="true" />
          <h2>Trạng thái xử lý không rõ ràng</h2>
          <p>Yêu cầu có thể đã được ghi nhận. Hãy kiểm tra lại trước khi gửi lần nữa.</p>
          {retry("Kiểm tra lại")}
        </div>
      );
    case "offline":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="warning">
          <WifiOff aria-hidden="true" />
          <h2>Mất kết nối mạng</h2>
          <p>Hãy kiểm tra Wi-Fi hoặc dữ liệu di động rồi thử lại.</p>
          {retry("Thử lại")}
        </div>
      );
    case "error":
      return (
        <div role="alert" aria-live="assertive" className="campus-empty-state" data-tone="danger">
          <AlertTriangle aria-hidden="true" />
          <p>{errorMessage}</p>
          {/* Asking again without an account gets the same answer. */}
          {errorMessage === SESSION_EXPIRED_MESSAGE ? <a className="fluent-btn-primary" href={sessionLoginHref()}>Đăng nhập</a> : retry("Thử lại")}
        </div>
      );
  }
}
