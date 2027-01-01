"use client";

import React from "react";
import Link from "@/components/shared/PageLink";
import { GraduationCap, ShieldCheck, FileCheck2, BookOpen, ArrowLeft } from "lucide-react";
import { ThemeToggle } from "./ThemeToggle";
import { LanguageToggle } from "./LanguageToggle";
import { useT } from "../lib/i18n";

interface AuthLayoutProps { children: React.ReactNode; introContent?: React.ReactNode; }

export function AuthLayout({ children, introContent }: AuthLayoutProps) {
  const t = useT();
  return <div className="campus-auth">
    <header className="campus-auth-header"><span><GraduationCap size={17} />{t("auth.headerTitle")}</span><span><Link href="/chat" prefetch={false}>{t("auth.guide")}</Link><LanguageToggle /><ThemeToggle /></span></header>
    <main className="campus-auth-main"><div className="campus-auth-frame">
      <section className="campus-auth-intro">
        <Link href="/" className="campus-auth-brand"><GraduationCap size={28} /><div><strong>Campus 24/7</strong><small>ĐẠI HỌC XÂY DỰNG HÀ NỘI</small></div></Link>
        {introContent || <><p>Không gian số Dịch vụ sinh viên & Học vụ trực tuyến · ĐH Xây dựng Hà Nội (HUCE). Tra cứu thông tin và chuẩn bị thủ tục học vụ trong cùng một không gian.</p>
          <div className="campus-auth-benefits">
            <div><BookOpen size={22} /><section><strong>Trợ lý học vụ có nguồn</strong><p>Tra cứu quy chế đào tạo và đối chiếu căn cứ văn bản.</p></section></div>
            <div><ShieldCheck size={22} /><section><strong>Kiểm soát thông tin cá nhân</strong><p>Quản lý quyền riêng tư và lựa chọn sử dụng dữ liệu của bạn.</p></section></div>
            <div><FileCheck2 size={22} /><section><strong>Dịch vụ một cửa</strong><p>Chuẩn bị bản nháp, xem trước và xác nhận trước khi gửi hồ sơ.</p></section></div>
          </div></>}
        <Link href="/" className="inline-flex items-center gap-2 text-sm mt-auto"><ArrowLeft size={16} />{t("auth.back")}</Link>
      </section>
      <section className="campus-auth-form">{children}</section>
    </div></main>
    <footer className="campus-auth-footer"><span>{t("auth.footer")}</span><Link href="/privacy">{t("auth.privacyPolicy")}</Link></footer>
  </div>;
}
