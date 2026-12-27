import type { ReactNode } from "react";
import "./globals.css";
import { PwaRegister } from "@/components/PwaRegister";
import { ThemeProvider } from "@/lib/theme";
import { LanguageProvider } from "@/lib/i18n";
import { ToastProvider } from "@/components/Toast";
import { HeldWhileSending } from "@/components/HeldWhileSending";
import { MutationToaster } from "@/components/MutationToaster";
import { FormValidationVi } from "@/components/FormValidationVi";
import { FIRST_REQUEST_SCRIPT } from "@/lib/first-request";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";

// No title here: AppShell and the sign-in page each name their own page, and a title from this list would replace theirs.
export const metadata = {
  description:
    "Trợ lý học vụ và cổng dịch vụ số cho sinh viên HUCE: hỏi quy chế, làm thủ tục, xem lịch và học liệu. Bản thử nghiệm, không phải dịch vụ chính thức của nhà trường.",
  icons: {
    icon: [{ url: "/icons/favicon.svg", type: "image/svg+xml" }, { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }],
    apple: "/icons/apple-touch-icon.png",
  },
  keywords: ["campus", "HUCE", "AI", "trợ lý", "một cửa", "thời khóa biểu"],
};

// Every client component a layout imports is sent with every page, drawn or not. Only the branch this build uses is imported,
// so the running platform does not send the prototype's store and sample data.
const loadShell = async () => process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true"
  ? (await import("@/components/shells/PlatformShell")).PlatformShell
  : (await import("@/components/shells/PrototypeShell")).PrototypeShell;

export default async function RootLayout({ children }: { children: ReactNode }) {
  const Shell = await loadShell();
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        {process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" && <script dangerouslySetInnerHTML={{ __html: FIRST_REQUEST_SCRIPT }} />}
        <script
          dangerouslySetInnerHTML={{
            __html: `
              (function() {
                try {
                  var stored = localStorage.getItem('campus247_theme_v2');
                  var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
                  if (stored === 'dark' || (!stored && prefersDark)) {
                    document.documentElement.classList.add('dark');
                  } else {
                    document.documentElement.classList.remove('dark');
                  }
                } catch (e) {}
              })();
            `,
          }}
        />
      </head>
      <body className="min-h-screen flex flex-col font-sans antialiased selection:bg-blue-600 selection:text-white transition-colors" style={{ backgroundColor: "var(--bg-page)", color: "var(--text-primary)" }}>
        <LanguageProvider>
        <ThemeProvider>
        <ToastProvider>
        <ConfirmProvider>
        <MutationToaster />
        <HeldWhileSending />
        <FormValidationVi />
        <Shell>{children}</Shell>
        </ConfirmProvider>
        </ToastProvider>
        </ThemeProvider>
        </LanguageProvider>
        <PwaRegister />
      </body>
    </html>
  );
}
