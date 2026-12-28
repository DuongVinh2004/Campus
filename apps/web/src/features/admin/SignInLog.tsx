"use client";

import React, { useCallback, useRef, useState } from "react";
import { adminApi, problemMessage, type SignInEntry } from "@/lib/campus-ops-api";
import { clock, fullDate } from "@/lib/vn-date";

const OUTCOME: Record<SignInEntry["outcome"], { label: string; tone?: string }> = {
  OK: { label: "Đăng nhập được" },
  WRONG: { label: "Sai tài khoản hoặc mật khẩu", tone: "warning" },
  THROTTLED: { label: "Bị chặn vì sai nhiều lần", tone: "danger" },
  WRONG_CODE: { label: "Đúng mật khẩu, sai mã xác thực", tone: "danger" },
  CODE_ASKED: { label: "Đúng mật khẩu, được hỏi mã xác thực" },
  LOCKED: { label: "Bị từ chối: tài khoản đang khóa", tone: "danger" },
};

/** Who signed in and who was refused, newest first. Read only when somebody opens it. */
export function SignInLog() {
  const [items, setItems] = useState<SignInEntry[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(0);

  const load = useCallback(async (before?: number) => {
    const request = ++latest.current;
    setBusy(true); setError("");
    try {
      const page = await adminApi.signIns(before);
      if (request !== latest.current) return;
      setItems((all) => (before && all ? [...all, ...page.items] : page.items));
      setNext(page.next);
    } catch (err) {
      if (request === latest.current) setError(problemMessage(err, "Không tải được nhật ký đăng nhập."));
    } finally {
      if (request === latest.current) setBusy(false);
    }
  }, []);

  return (
    <details className="campus-panel adm-signins" data-testid="sign-in-log" onToggle={(event) => { if (event.currentTarget.open) void load(); }}>
      <summary>Nhật ký đăng nhập</summary>
      <p className="campus-data-note">Giữ trong 90 ngày. Địa chỉ chỉ ghi đến mức mạng, và tên gõ sai không thuộc tài khoản nào thì không hiện ra, vì có người gõ nhầm mật khẩu vào ô đó.</p>
      {items && items.length === 0 && <p className="case-none">Chưa có lần đăng nhập nào.</p>}
      {items && items.length > 0 && (
        <table className="campus-table adm-table">
          <caption className="sr-only">Các lần đăng nhập gần đây</caption>
          <thead><tr><th scope="col">Lúc</th><th scope="col">Tài khoản</th><th scope="col">Kết quả</th><th scope="col">Mạng</th></tr></thead>
          <tbody>
            {items.map((item, index) => (
              <tr key={`${item.cursor}-${index}`}>
                <td><time dateTime={item.at}>{clock(item.at)}, {fullDate(item.at)}</time></td>
                <th scope="row">{item.display_name ?? (item.subject_id ? "Tài khoản đã bỏ" : "Tên không có trong danh sách")}{item.admin && <span className="campus-pill">Quản trị</span>}</th>
                <td><span className="campus-pill" data-tone={OUTCOME[item.outcome].tone}>{OUTCOME[item.outcome].label}</span></td>
                <td>{item.network === "loopback" ? "Chính máy chủ" : item.network || "Không rõ"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {error && <p role="alert" className="campus-field-error">{error}</p>}
      {busy && <p role="status">Đang tải…</p>}
      {!busy && error && <button type="button" className="fluent-btn-secondary" onClick={() => void load()}>Thử lại</button>}
      {next !== null && !busy && !error && <button type="button" className="fluent-btn-secondary adm-more" onClick={() => void load(next)}>Xem các lần cũ hơn</button>}
    </details>
  );
}
