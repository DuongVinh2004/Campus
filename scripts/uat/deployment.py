"""What a visitor can check on the deployed site without an account: headers, certificate, caching, speed, refusals, public pages.

  python scripts/uat/deployment.py https://campus247.duckdns.org --out var/uat-20261224/deploy
Read-only and light: a few hundred requests, at most 6 at a time.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import socket
import ssl
import statistics
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

warnings.simplefilter("ignore", DeprecationWarning)  # old TLS versions are named here to see them refused
PAGES = ("/", "/login", "/chat", "/privacy", "/rooms", "/schedule", "/tickets", "/services", "/learning", "/registration", "/training", "/training/approvals",
         "/training/assignments", "/admin", "/staff", "/knowledge/sources", "/announcements", "/notifications", "/memory", "/policy/simulator", "/offline")
HEADERS = {"content-security-policy": r"default-src|script-src", "strict-transport-security": r"max-age=\d{8}", "x-content-type-options": "nosniff",
           "x-frame-options": "DENY|SAMEORIGIN", "referrer-policy": r"\w", "permissions-policy": r"\w"}
LEAKS = ("/.env", "/.git/config", "/.git/HEAD", "/openapi.json", "/docs", "/redoc", "/metrics", "/server-status", "/config.json", "/backup.sql", "/campus-ops.sqlite3", "/infra/local", "/package.json",
         "/_next/static/../../package.json", "/..%2f..%2fetc%2fpasswd", "/.well-known/security.txt", "/api/health", "/debug", "/admin.php", "/v1/openapi.json", "/__nextjs_original-stack-frame")


def main() -> int:
    ask = argparse.ArgumentParser()
    ask.add_argument("base")
    ask.add_argument("--out", required=True)
    options = ask.parse_args()
    base, host, rows, cases = options.base.rstrip("/"), urlparse(options.base).hostname, [], []
    web = httpx.Client(base_url=base, timeout=30, follow_redirects=False, headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})  # what a browser asks for

    def case(number, level, technique, title, expected, good, got=""):
        key = f"TRIENKHAI-UAT-{number:03d}"
        cases.append({"id": key, "kind": "TRIENKHAI", "module": "TRIENKHAI", "priority": level, "role": "Khách chưa đăng nhập", "title": title, "data": technique, "expected": expected})
        rows.append({"id": key, "env": "TRIEN_KHAI", "status": "DAT" if good else "LOI", "code": 0, "ms": 0, "detail": "" if good else str(got)[:400]})

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        answers = dict(zip(PAGES, pool.map(web.get, PAGES), strict=True))
        leaks = dict(zip(LEAKS, pool.map(web.get, LEAKS), strict=True))
    n = 0
    for page, answer in answers.items():
        n += 1
        case(n, "P1", "Trang", f"Mở {page}", "200, có tiêu đề, có tiếng Việt", answer.status_code == 200 and re.search("<title>[^<]{4,}", answer.text) and 'lang="vi"' in answer.text, answer.status_code)
    for page, answer in answers.items():
        n += 1
        lacking = [h for h, want in HEADERS.items() if not re.search(want, answer.headers.get(h, ""))]
        case(n, "P0", "Bảo mật", f"Tiêu đề bảo mật của {page}", "Đủ 6 tiêu đề", not lacking, lacking)
    for page, answer in answers.items():
        n += 1
        script = next((d for d in answer.headers.get("content-security-policy", "").split(";") if "script-src" in d), "")
        case(n, "P0", "Bảo mật", f"CSP của {page} không cho mã lạ", "script-src không có unsafe-inline, unsafe-eval hay *", script and not re.search(r"'unsafe-inline'|'unsafe-eval'|\s\*(\s|$)", script), script[:200])
    for path, answer in leaks.items():
        n += 1
        text = answer.text[:4000]
        leaked = answer.status_code == 200 and re.search(r"root:|\[core\]|DB_|SECRET|\"openapi\"|\"dependencies\"|SQLite format|ref: refs|swagger|process_cpu", text)
        case(n, "P0", "Bảo mật", f"Mở địa chỉ nhạy cảm {path}", "Không lộ tệp, cấu hình hay tài liệu API", not leaked, (answer.status_code, text[:150]))
    files = sorted({m for a in answers.values() for m in re.findall(r'/_next/static/[^"\\ ]+\.(?:js|css|woff2)', a.text)})
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        loaded = dict(zip(files, pool.map(lambda f: web.get(f, headers={"Accept-Encoding": "gzip, br"}), files), strict=True))
    n += 1
    case(n, "P1", "Tệp tĩnh", f"{len(files)} tệp mã và kiểu chữ của các trang", "Tệp nào cũng tải được", files and all(a.status_code == 200 for a in loaded.values()), [f for f, a in loaded.items() if a.status_code != 200][:5])
    n += 1
    case(n, "P2", "Tệp tĩnh", "Tệp tĩnh có mã băm trong tên", "Lưu đệm lâu dài, immutable", all("immutable" in a.headers.get("cache-control", "") for a in loaded.values()), {a.headers.get("cache-control") for a in loaded.values()})
    n += 1
    big = [f for f, a in loaded.items() if f.endswith((".js", ".css")) and len(a.content) > 2000 and a.headers.get("content-encoding") not in ("gzip", "br", "zstd")]
    case(n, "P2", "Tốc độ", "Tệp mã trên 2 KB được nén", "Có gzip hoặc br", not big, big[:4])
    n += 1
    maps = [web.get(f + ".map").status_code for f in [f for f in files if f.endswith(".js")][:12]]
    case(n, "P2", "Bảo mật", "Bản đồ mã nguồn (.map) của 12 tệp", "Không phát hành", 200 not in maps, maps)
    heavy = {page: sum(len(loaded[f].content) for f in set(re.findall(r'/_next/static/[^"\\ ]+\.js', a.text)) if f in loaded) for page, a in answers.items()}
    n += 1
    case(n, "P2", "Tốc độ", "Mã JavaScript một trang phải tải (chưa nén)", "Dưới 1,5 MB", max(heavy.values()) < 1_500_000, sorted(heavy.items(), key=lambda x: -x[1])[:3])
    for page in ("/", "/login", "/chat", "/rooms", "/tickets"):
        times = []
        for _ in range(12):
            begun = time.perf_counter()
            web.get(page)
            times.append((time.perf_counter() - begun) * 1000)
        n += 1
        case(n, "P1", "Tốc độ", f"12 lần tải khung trang {page}", "Trung vị dưới 500 ms, lần chậm nhất dưới 1.500 ms", statistics.median(times) < 500 and max(times) < 1500, [round(t) for t in times])
    for path in ("/v1/features", "/health/live", "/v1/announcements/public", "/v1/privacy/notice"):
        times = []
        for _ in range(12):
            begun = time.perf_counter()
            web.get(path)
            times.append((time.perf_counter() - begun) * 1000)
        n += 1
        case(n, "P1", "Tốc độ", f"12 lần gọi {path}", "Trung vị dưới 400 ms", statistics.median(times) < 400, [round(t) for t in times])
    old_tls = []
    for version in (ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1):
        context = ssl._create_unverified_context()  # noqa: S323 -- only asks whether an old protocol is refused; nothing is sent
        try:
            context.minimum_version = context.maximum_version = version
            context.set_ciphers("ALL:@SECLEVEL=0")
            with socket.create_connection((host, 443), 10) as raw, context.wrap_socket(raw, server_hostname=host):
                old_tls.append(version.name)
        except (ssl.SSLError, OSError):
            pass
    n += 1
    case(n, "P0", "Bảo mật", "Kết nối bằng TLS 1.0 và 1.1", "Bị từ chối", not old_tls, old_tls)
    modern = ssl.create_default_context()
    modern.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection((host, 443), 10) as raw, modern.wrap_socket(raw, server_hostname=host) as secure:
        ends = datetime.fromtimestamp(ssl.cert_time_to_seconds(secure.getpeercert()["notAfter"]), timezone.utc)
        n += 1
        case(n, "P0", "Vận hành", "Chứng chỉ của trang", "Đúng tên miền, còn trên 14 ngày, TLS 1.2 trở lên", (ends - datetime.now(timezone.utc)).days > 14 and secure.version() in ("TLSv1.2", "TLSv1.3"), (ends, secure.version()))
    foreign = web.get("/v1/features", headers={"Origin": "https://evil.example"})
    n += 1
    case(n, "P0", "Bảo mật", "Trang web khác đọc API bằng trình duyệt", "Không có Access-Control-Allow-Origin cho trang lạ", "access-control-allow-origin" not in foreign.headers, foreign.headers.get("access-control-allow-origin"))
    for method in ("TRACE", "PUT", "DELETE", "PROPFIND"):
        n += 1
        answer = web.request(method, "/")
        case(n, "P1", "Giao thức", f"{method} vào trang chủ", "Bị từ chối 4xx", 400 <= answer.status_code < 500, answer.status_code)
    for bad in ("//evil.example", "/\\evil.example", "/login?next=https://evil.example", "/login?next=//evil.example", "/login?return=javascript:alert(1)"):
        n += 1
        answer = web.get(bad)
        case(n, "P0", "Bảo mật", f"Chuyển hướng ra ngoài qua {bad}", "Không chuyển sang tên miền khác", "evil.example" not in answer.headers.get("location", "") or answer.headers.get("location", "").startswith("/"), answer.headers.get("location"))
    n += 1
    faked = web.get("/", headers={"X-Forwarded-Host": "evil.example", "X-Forwarded-Proto": "http"})
    case(n, "P0", "Bảo mật", "Tiêu đề X-Forwarded-Host giả", "Không xuất hiện trong trang hay địa chỉ chuyển hướng", "evil.example" not in faked.text + faked.headers.get("location", ""))
    n += 1
    lost = web.get("/trang-khong-co-" + str(int(time.time())))
    case(n, "P1", "Lỗi", "Trang không có", "404, có lối về trang chủ, tiếng Việt", lost.status_code == 404 and 'href="/"' in lost.text, lost.status_code)
    n += 1
    ready = web.get("/health/ready")
    case(n, "P0", "Vận hành", "Kiểm tra sẵn sàng", "200, mọi phần phụ thuộc bắt buộc sẵn sàng", ready.status_code == 200 and ready.json()["status"] == "ready", ready.text[:300])
    n += 1
    case(n, "P1", "Bảo mật", "Trang kiểm tra sức khỏe", "Không có địa chỉ nội bộ, tên người dùng hay khóa", not re.search(r"password|secret|postgres://|10\.\d+\.\d+\.\d+|/home/|/opt/", ready.text), ready.text[:300])
    n += 1
    manifest = web.get("/manifest.webmanifest")
    icons = [web.get(i["src"]).status_code for i in manifest.json().get("icons", [])] if manifest.status_code == 200 else []
    case(n, "P2", "Cài ứng dụng", "Tệp manifest và biểu tượng", "Có tên, có biểu tượng, tải được", manifest.status_code == 200 and icons and set(icons) == {200}, (manifest.status_code, icons))
    n += 1
    cookies = [c for a in [*answers.values(), web.get("/v1/features")] for c in a.headers.get_list("set-cookie")]
    case(n, "P1", "Riêng tư", "Khách chỉ xem trang", "Không bị đặt cookie nào trước khi đồng ý", not cookies, [c[:60] for c in cookies])
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "visitor-checks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "visitor-cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(rows), {s: sum(r["status"] == s for r in rows) for s in ("DAT", "LOI")})
    for c, r in zip(cases, rows, strict=True):
        if r["status"] != "DAT":
            print("  ", c["id"], c["title"], "→", r["detail"][:260])
    return 0


if __name__ == "__main__":
    sys.exit(main())
