"use client";
import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

import { SettingsNavigation } from "@/components/shared/SettingsNavigation";
import React, { useEffect, useState, useCallback } from "react";
import { AppShell } from "../../components/AppShell";
import {
  PrivacyCenter,
  type PrivacyNoticeData,
  type PrivacyRequestStatus,
} from "../../features/privacy/PrivacyCenter";
import { AsyncState, type AsyncStatus } from "../../components/AsyncState";
import { ApiClient } from "../../lib/api/client";
import dynamic from "next/dynamic";
import Link from "@/components/shared/PageLink";
import { OperationalPrivacy } from "@/features/privacy/OperationalPrivacy";

// Only the demo builds draw this; the running platform must not send its code.
const AssistantSettingsCenter = dynamic(() => import("@/features/assistance/AssistantSettingsCenter").then(module => module.AssistantSettingsCenter));

const API_BASE_URL = CAMPUS_API_BASE_URL;

interface PrivacyRequestItem {
  request_id: string;
  request_type: "EXPORT" | "CORRECTION" | "DELETION";
  status: string;
  received_at: string;
}

const REQUEST_TYPE: Record<PrivacyRequestItem["request_type"], PrivacyRequestStatus["requestType"]> = {
  EXPORT: "EXPORT_DATA",
  CORRECTION: "RECTIFY_DATA",
  DELETION: "DELETE_DATA",
};

function toRequestStatus(item: PrivacyRequestItem): PrivacyRequestStatus {
  return {
    requestId: item.request_id,
    requestType: REQUEST_TYPE[item.request_type] ?? "EXPORT_DATA",
    status: "received",
    submittedAt: new Date(item.received_at).toLocaleDateString("vi-VN"),
  };
}

interface PrivacyNoticeResponse {
  notice_id: string;
  version: string;
  effective_at: string;
  status: string;
  purposes?: string[];
}

export default function PrivacyPage() {
  if (process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true") return <OperationalPrivacy />;
  return process.env.NEXT_PUBLIC_UNIFIED_AI === "true" ? (
    <AppShell activeNav="privacy">
      <div className="campus-settings-page space-y-6">
        <header className="campus-page-heading">
          <div data-eyebrow="Bảo mật & dữ liệu">
            <h1>Cài đặt quyền riêng tư & dữ liệu cá nhân</h1>
            <p>Kiểm soát quyền truy cập, cá nhân hóa và bộ nhớ trợ lý của bạn.</p>
          </div>
        </header>
        <SettingsNavigation active="privacy" />
        <AssistantSettingsCenter inline />
        <section className="fluent-card border border-[var(--border-color)] bg-[var(--surface-card)] p-5 space-y-3 text-sm text-[var(--text-secondary)]">
          <p>
            History, cá nhân hóa và chất lượng là ba mục đích riêng. Consent không cấp quyền nghiệp vụ. Yêu cầu dữ liệu cá nhân tiếp tục theo quy trình quyền riêng tư của tài khoản.
          </p>
          <p>
            <Link href="/memory" className="font-semibold text-[var(--color-primary)] hover:underline">
              Memory: xem, sửa, quên và export phạm vi riêng
            </Link>
            . Quên chỉ suppression có phiên bản, chưa xóa vật lý history, index hoặc backup. Chat tạm thời không dùng personal memory.{" "}
            <Link href="/notifications" className="font-semibold text-[var(--color-primary)] hover:underline">
              Thông báo trong ứng dụng
            </Link>
            ; kênh ngoài chưa cấu hình.
          </p>
        </section>
      </div>
    </AppShell>
  ) : (
    <ExistingPrivacyPage />
  );
}

function ExistingPrivacyPage() {
  const [notice, setNotice] = useState<PrivacyNoticeData>({
    version: "1.0.0",
    effectiveDate: "01/10/2026",
    purpose: "Xử lý dữ liệu sinh viên phục vụ hỗ trợ đào tạo và dịch vụ Campus 24/7",
    hasConsented: false,
  });
  const [requests, setRequests] = useState<PrivacyRequestStatus[]>([]);
  const [status, setStatus] = useState<AsyncStatus>("loading");
  const [errorMessage, setErrorMessage] = useState<string>("");

  const fetchPrivacyData = useCallback(async () => {
    setStatus("loading");
    setErrorMessage("");

    try {
      const client = new ApiClient({ baseUrl: API_BASE_URL });
      const response = await client.get<PrivacyNoticeResponse>("/v1/privacy/notice");

      if (response) {
        const d = response;
        setNotice((prev) => ({
          ...prev,
          version: d.version || "1.0.0",
          effectiveDate: d.effective_at
            ? new Date(d.effective_at).toLocaleDateString("vi-VN")
            : "01/10/2026",
          purpose:
            d.purposes?.join(", ") ||
            "Xử lý dữ liệu sinh viên phục vụ hỗ trợ đào tạo và dịch vụ Campus 24/7",
        }));
      }

      // Only the requests this account really filed; never sample rows (audit 16/12).
      const mine = await client.get<{ items: PrivacyRequestItem[] }>("/v1/privacy/requests");
      setRequests((mine?.items ?? []).map(toRequestStatus));

      setStatus("success");
    } catch {
      // No made-up notice or requests when the service cannot be read: say so and offer a retry.
      setErrorMessage("Chưa đọc được thông tin quyền riêng tư. Hãy thử lại.");
      setStatus("error");
    }
  }, []);

  const handleConsentChange = useCallback(
    async (consented: boolean) => {
      setNotice((prev) => ({ ...prev, hasConsented: consented }));

      try {
        const client = new ApiClient({ baseUrl: API_BASE_URL });
        await client.post("/v1/privacy/consents", {
          purpose: "QUALITY_FEEDBACK",
          decision: consented ? "GRANTED" : "WITHDRAWN",
          notice_version: notice.version,
        });
      } catch {
        // Not saved: show the decision that is actually on record.
        setNotice((prev) => ({ ...prev, hasConsented: !consented }));
      }
    },
    [notice.version]
  );

  const handleRequestErasure = useCallback(async () => {
    try {
      const client = new ApiClient({ baseUrl: API_BASE_URL });
      // The API accepts EXPORT, CORRECTION or DELETION; the old "DELETE_DATA" was always refused and the page still
      // showed a request "in progress".
      const receipt = await client.post<PrivacyRequestItem>("/v1/privacy/requests", { request_type: "DELETION" });
      if (receipt) setRequests((prev) => [toRequestStatus(receipt), ...prev]);
    } catch {
      window.alert("Chưa gửi được yêu cầu xóa dữ liệu. Hãy thử lại sau.");
    }
  }, []);

  useEffect(() => {
    fetchPrivacyData();
  }, [fetchPrivacyData]);

  return (
    <AppShell activeNav="privacy">
      <div className="campus-settings-page">
        <AsyncState
          status={status}
          loadingMessage="Đang tải chính sách quyền riêng tư…"
          errorMessage={errorMessage}
          onRetry={fetchPrivacyData}
        >
          <PrivacyCenter
            notice={notice}
            requests={requests}
            onConsentChange={handleConsentChange}
            onRequestErasure={handleRequestErasure}
          />
        </AsyncState>
      </div>
    </AppShell>
  );
}
