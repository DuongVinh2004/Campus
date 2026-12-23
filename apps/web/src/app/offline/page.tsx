import { RefreshCw, WifiOff } from "lucide-react";

export const metadata = { title: "Không có kết nối · Campus 24/7" };

/** Shown by the service worker when a page cannot be loaded. Static on purpose: it must work with no network and holds no personal data. */
export default function OfflinePage() {
  return (
    <main className="offline">
      <section>
        <span className="offline-mark"><WifiOff size={30} aria-hidden="true" /></span>
        <h1>Bạn đang ngoại tuyến</h1>
        <p>Chưa kết nối được tới Campus 24/7. Hãy bật Wi-Fi hoặc dữ liệu di động rồi thử lại.</p>
        <a href="/" className="fluent-btn-primary"><RefreshCw size={18} aria-hidden="true" />Thử lại</a>
        <small>Để giữ riêng tư, nội dung cá nhân không được lưu trên thiết bị khi ngoại tuyến.</small>
        <small lang="en">You are offline. Turn on Wi-Fi or mobile data, then try again.</small>
      </section>
    </main>
  );
}
