"use client";

import React, { type ReactNode, type ReactElement } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Clock, ShieldAlert } from "lucide-react";
import { AppShell, type Role } from "../../components/AppShell";

export interface AdminLayoutProps {
  children?: ReactNode;
  userRole?: Role;
  capabilities?: string[];
  sessionStatus?: "authenticated" | "unauthenticated" | "expired";
}

function AdminLayoutComponent({
  children,
  userRole = "admin",
  capabilities = ["ADMIN_ACCESS"],
  sessionStatus = "authenticated",
}: AdminLayoutProps): ReactElement | null {
  const features = usePathname() === "/admin/features";
  // AC-TASK-WEB-ADMIN-001-03: Session expiry check
  if (sessionStatus === "expired") {
    return (
      <AppShell userRole="admin" activeNav="admin">
        <div role="alert" className="campus-empty-state" data-tone="warning">
          <Clock aria-hidden="true" />
          <h1>Phiên làm việc đã hết hạn</h1>
          <p>Phiên quản trị đã hết hạn hoặc quyền của bạn vừa thay đổi. Hãy đăng nhập lại để tiếp tục.</p>
          <Link href="/login" className="fluent-btn-primary">Đăng nhập lại</Link>
        </div>
      </AppShell>
    );
  }

  // AC-TASK-WEB-ADMIN-001-01 & AC-TASK-WEB-ADMIN-001-02: Deny-by-default capability boundary
  const hasAdminCapability = userRole === "admin" && capabilities.includes("ADMIN_ACCESS");

  if (!hasAdminCapability) {
    return (
      <AppShell userRole={userRole} activeNav="home">
        <div role="alert" className="campus-empty-state">
          <ShieldAlert aria-hidden="true" />
          <h1>Không tìm thấy trang hoặc bạn không có thẩm quyền truy cập</h1>
          <p>Trang này chỉ dành cho quản trị viên hệ thống. Nếu bạn cần quyền này, hãy liên hệ quản trị viên của trường.</p>
          <Link href="/" className="fluent-btn-primary">Quay về trang chủ</Link>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell userRole="admin" activeNav="admin" title={features ? "Bật tắt tính năng" : undefined}>
      {children}
    </AppShell>
  );
}

const AdminLayout = AdminLayoutComponent as React.ComponentType<AdminLayoutProps> &
  ((props: any) => ReactElement | null);

export default AdminLayout;
