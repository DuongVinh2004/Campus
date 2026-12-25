"use client";

import { PageMark } from "@/components/brand/page-mark";
import React from "react";
import { AdminOnly, AdminTabs } from "../../../features/admin/AdminTabs";
import { FeatureFlagsPanel } from "../../../features/admin/FeatureFlagsPanel";

// The admin layout already wraps every /admin page in the AppShell; a second one drew the header twice.
export default function AdminFeaturesPage() {
  return (
    <div className="campus-page">
      <header className="campus-page-heading">
        <div>
          <h1><PageMark />Bật tắt tính năng</h1>
          <p>Tắt một tính năng thì mọi người không mở được nữa, dữ liệu vẫn được giữ.</p>
        </div>
      </header>
      <AdminOnly>
        <AdminTabs current="features" />
        <FeatureFlagsPanel />
      </AdminOnly>
    </div>
  );
}
