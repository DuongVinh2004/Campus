import type { ReactNode } from "react";
import "./globals.css";
import { StoreProvider } from "@/lib/store";
import { DraftSessionProvider } from "@/lib/draft-context";
import { DataSourceError } from "@/components/shared/DataSourceError";
import { UnifiedAssistantProvider } from "@/lib/unified-assistant-runtime";
import { ChatDraftSessionProvider } from "@/features/chat/route-drafts";
import { KnowledgeWorkspaceSession } from "@/features/knowledge/KnowledgeWorkspaceSession";
import { PwaRegister } from "@/components/PwaRegister";
import { ThemeProvider } from "@/lib/theme";
import { LanguageProvider } from "@/lib/i18n";
import { ToastProvider } from "@/components/Toast";
import { MutationToaster } from "@/components/MutationToaster";
import { FormValidationVi } from "@/components/FormValidationVi";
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

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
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
        <FormValidationVi />
        {process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true" ? <ChatDraftSessionProvider><div className="knowledge-operational"><div className="knowledge-operational-content"><KnowledgeWorkspaceSession>{children}</KnowledgeWorkspaceSession></div></div></ChatDraftSessionProvider> : <StoreProvider>
          <DraftSessionProvider>
            <DataSourceError />
            <div className="flex-1 flex flex-col min-h-0">
              {process.env.NEXT_PUBLIC_UNIFIED_AI === "true" ? <UnifiedAssistantProvider>{children}</UnifiedAssistantProvider> : children}
            </div>
          </DraftSessionProvider>
        </StoreProvider>}
        </ConfirmProvider>
        </ToastProvider>
        </ThemeProvider>
        </LanguageProvider>
        <PwaRegister />
      </body>
    </html>
  );
}
