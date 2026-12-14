import { RefreshCw, WifiOff } from "lucide-react";

export const metadata = { title: "Không có kết nối — Campus 24/7" };

/** Shown by the service worker when a page cannot be loaded. Static on purpose: it must work with no network and holds no personal data. */
export default function OfflinePage() {
  return (
    <main className="mx-auto flex min-h-[70dvh] max-w-lg flex-col items-center justify-center p-6">
      <section className="campus-panel w-full space-y-4 border border-[var(--border-color)] bg-[var(--surface-card)] p-8 text-center shadow-sm rounded-2xl">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--color-warning-subtle)] text-[var(--color-warning)] border border-[var(--color-warning-border)]">
          <WifiOff className="h-7 w-7" aria-hidden="true" />
        </div>
        <div className="space-y-2">
          <h1 className="text-xl font-bold tracking-tight text-[var(--text-primary)]">Bạn đang ngoại tuyến</h1>
          <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
            Không kết nối được tới Campus 24/7. Hãy kiểm tra mạng rồi thử lại. Nội dung cá nhân không được lưu trên thiết bị khi ngoại tuyến.
          </p>
        </div>
        <div className="pt-2">
          <a href="/" className="fluent-btn-primary inline-flex min-h-[44px] items-center justify-center gap-2 px-6 text-sm font-semibold">
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Thử lại</span>
          </a>
        </div>
      </section>
    </main>
  );
}
