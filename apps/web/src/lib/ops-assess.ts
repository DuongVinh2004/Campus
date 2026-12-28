import type { OpsStatus } from "./ops-status-api";

export type Level = "ok" | "warn" | "crit" | "unknown";

export interface Finding {
  id: string;
  label: string;
  value: string;
  detail?: string;
  level: Level;
}

/**
 * Thresholds. They are the same numbers as the alert rules in the design (docs/GROUP_A_IMPLEMENTATION_PLAN_20261117.md, A3),
 * so a tile turns amber at the moment an alert would fire. A rate is judged only with enough samples behind it.
 */
export const THRESHOLDS = {
  p95SecondsWarn: 15,
  errorRateWarn: 0.02,
  admissionRateWarn: 0.02,
  minTurnsForRate: 20,
  vectorFailedRateWarn: 0.05,
  minRetrievalsForRate: 25,
  loopBlockedMsWarn: 3000,
  writeWaitMsWarn: 2000,
  capNearFraction: 0.8,
  diskWarnPct: 15,
  diskCritPct: 5,
  backupMaxAgeHours: 26,
  signInRefusedWarn: 30,
  wrongCodeWarn: 5,
} as const;

// What the two local models do for a question, in words.
const MODEL_NAME: Record<string, string> = { embedding: "Tìm theo nghĩa", reranker: "Xếp hạng lại" };
const pct = (value: number) => `${(value * 100).toFixed(1).replace(".", ",")}%`;

function rate(value: number, samples: number, minimum: number, warn: number): Level {
  if (samples < minimum) return "unknown";
  return value > warn ? "warn" : "ok";
}

function worst(levels: Level[]): Level {
  for (const level of ["crit", "warn", "ok"] as const) if (levels.includes(level)) return level;
  return "unknown";
}

const MEASURES: Record<string, string> = { fused_top8: "Câu có đúng nguồn", survive: "Câu giữ được nguồn sau khi xếp hạng lại" };
/** The nightly check writes its findings for its log, in English (evals/runners/nightly_retrieval.py). */
function regressionText(found?: string): string | undefined {
  if (found?.startsWith("the baseline was measured with other retrieval settings")) return "Mốc so sánh được đo với cài đặt tra cứu cũ. Hãy lấy lần kiểm này hoặc lần sau làm mốc mới.";
  const drop = found?.match(/^(\w+) fell ([\d.]+) points \(baseline ([\d.]+)%, now ([\d.]+)%/);
  return drop ? `${MEASURES[drop[1]] ?? drop[1]}: giảm từ ${drop[3]}% xuống ${drop[4]}%.`.replace(/(\d)\.(\d)/g, "$1,$2") : found;
}

/** Turns the status document into the tiles of the operations page. Pure: same input, same tiles. */
export function assessStatus(status: OpsStatus): Finding[] {
  const five = status.turns.last_5m;
  const ten = status.turns.last_10m;
  const findings: Finding[] = [];

  const workers = status.workers_reporting;
  findings.push({ id: "workers", label: "Tiến trình máy chủ đang chạy", value: String(workers), level: workers > 0 ? "ok" : "crit",
    detail: workers > 0 ? undefined : "Không có tiến trình nào báo số liệu trong 60 giây gần nhất." });

  findings.push({ id: "turns", label: "Lượt hỏi trong 5 phút", value: String(five.turns), level: "ok",
    detail: five.abstained ? `${five.abstained} lượt trợ lý chủ động từ chối` : undefined });

  const p95 = ten.p95_s_le;
  const p95Level: Level = ten.turns < THRESHOLDS.minTurnsForRate ? "unknown"
    : p95 === null ? (ten.p95_s_le_over ? "warn" : "unknown") : p95 > THRESHOLDS.p95SecondsWarn ? "warn" : "ok";
  findings.push({ id: "p95", label: "Thời gian trả lời của 95% lượt hỏi", level: p95Level,
    value: ten.p95_s_le !== null ? `≤ ${ten.p95_s_le} giây` : ten.p95_s_le_over ? `> ${ten.p95_s_le_over} giây` : "Chưa có số liệu" });

  findings.push({ id: "errors", label: "Tỉ lệ lỗi trong 10 phút", value: ten.turns ? pct(ten.error_rate) : "Chưa có số liệu",
    level: rate(ten.error_rate, ten.turns, THRESHOLDS.minTurnsForRate, THRESHOLDS.errorRateWarn),
    detail: Object.entries(ten.errors).map(([code, count]) => `${code}: ${count}`).join(", ") || undefined });

  findings.push({ id: "busy", label: "Lượt bị từ chối vì quá tải trong 5 phút", value: String(five.admission_rejected),
    level: rate(five.admission_rejected_rate, five.turns + five.admission_rejected, THRESHOLDS.minTurnsForRate, THRESHOLDS.admissionRateWarn),
    detail: `Đang xử lý ${status.load.in_flight}/${status.load.limit}, chờ ${status.load.waiting}` });

  findings.push({ id: "vector", label: "Tra cứu theo ngữ nghĩa bị lỗi", value: status.retrieval.retrievals ? pct(status.retrieval.failed_rate) : "Chưa có số liệu",
    level: rate(status.retrieval.failed_rate, status.retrieval.retrievals, THRESHOLDS.minRetrievalsForRate, THRESHOLDS.vectorFailedRateWarn) });

  findings.push({ id: "loop", label: "Máy chủ bị nghẽn trong 5 phút", value: five.loop_blocked ? `${five.loop_blocked_max_ms} ms` : "Không",
    level: five.loop_blocked_max_ms >= THRESHOLDS.loopBlockedMsWarn ? "warn" : "ok" });

  findings.push({ id: "writes", label: "Chờ ghi vào kho nghiệp vụ trong 5 phút", value: five.write_wait_max_ms === undefined ? "Chưa có số liệu" : `lâu nhất ${five.write_wait_max_ms} ms`,
    level: five.write_wait_max_ms === undefined ? "unknown" : five.write_refused ? "crit" : five.write_wait_max_ms >= THRESHOLDS.writeWaitMsWarn ? "warn" : "ok",
    detail: five.write_refused ? `${five.write_refused} lượt ghi bị bỏ vì chờ quá lâu` : `${five.writes ?? 0} lượt ghi` });

  const models = Object.entries(status.models);
  findings.push({ id: "models", label: "Mô hình tra cứu", level: models.length === 0 ? "unknown" : models.some(([, s]) => s !== "up") ? "crit" : "ok",
    value: models.length ? models.map(([name, state]) => `${MODEL_NAME[name] ?? name}: ${state === "up" ? "chạy" : "ngừng"}`).join(", ") : "Chưa cấu hình" });

  const gateway = status.gateway;
  const today = gateway.today ?? null;
  let gatewayLevel: Level = gateway.reachable === null ? "unknown" : gateway.reachable ? "ok" : "crit";
  let gatewayValue = gateway.reachable === null ? "Chưa cấu hình" : gateway.reachable ? "Kết nối được" : "Không kết nối được";
  let gatewayDetail: string | undefined;
  if (gateway.reachable && today?.cap_enabled) {
    const usdUsed = Number(today.usd) / (Number(today.usd_cap) || Infinity);
    const callsUsed = today.call_cap ? today.calls / today.call_cap : 0;
    const used = Math.max(Number.isFinite(usdUsed) ? usdUsed : 0, callsUsed);
    gatewayLevel = today.cap_reached ? "crit" : used >= THRESHOLDS.capNearFraction ? "warn" : "ok";
    gatewayValue = `${today.calls}/${today.call_cap || "∞"} lần gọi, $${Number(today.usd).toFixed(2)}/${Number(today.usd_cap) ? today.usd_cap : "∞"}`;
    gatewayDetail = today.cap_reached ? "Đã chạm trần trong ngày: lượt mới bị từ chối." : undefined;
  }
  findings.push({ id: "gateway", label: "Mô hình trả phí hôm nay", value: gatewayValue, level: gatewayLevel, detail: gatewayDetail });

  const quality = status.quality;
  if (quality?.configured) {
    const metrics = quality.metrics;
    const regressions = quality.regressions ?? [];
    findings.push({
      id: "quality",
      label: "Chất lượng tra cứu, lần kiểm gần nhất",
      value: !quality.ran ? "Chưa chạy lần nào" : quality.skipped ? "Bị bỏ qua" : metrics ? `${pct(metrics.fused_top8)} câu có đúng nguồn` : "Chưa có số liệu",
      level: !quality.ran || quality.skipped || !quality.ok ? "unknown" : regressions.length ? "warn" : "ok",
      detail: regressionText(regressions[0]) ?? (quality.skipped === "models_down" ? "Mô hình tra cứu không chạy nên không kiểm được." : quality.ran && !quality.has_baseline ? "Chưa có mốc so sánh." : undefined),
    });
  }

  const data = status.storage.data_free_pct;
  findings.push({ id: "disk", label: "Dung lượng đĩa còn trống", value: data === null ? "Chưa có số liệu" : `${String(data).replace(".", ",")}%`,
    level: data === null ? "unknown" : data < THRESHOLDS.diskCritPct ? "crit" : data < THRESHOLDS.diskWarnPct ? "warn" : "ok" });

  const backup = status.backup;
  if (!backup.configured) {
    findings.push({ id: "backup", label: "Sao lưu", value: "Chưa cấu hình", level: "unknown" });
  } else {
    const records = [backup.last, backup.offsite, backup.offsite_check, backup.rehearsal].filter((r): r is NonNullable<typeof r> => r != null);
    const lastLevel: Level = !backup.last ? "warn" : !backup.last.ok || (backup.last.age_hours ?? Infinity) > THRESHOLDS.backupMaxAgeHours ? "warn" : "ok";
    const failed = records.some((record) => !record.ok);
    findings.push({ id: "backup", label: "Sao lưu", level: worst([lastLevel, failed ? "warn" : "ok"]),
      value: backup.last ? `${String(backup.last.age_hours ?? "?").replace(".", ",")} giờ trước${backup.last.ok ? "" : " (lỗi)"}` : "Chưa có bản nào",
      detail: !backup.offsite ? "Chưa có bản sao ngoài máy."
        : backup.offsite_check && !backup.offsite_check.ok ? "Bản sao ngoài máy không đọc lại được." : undefined });
  }
  const signIn = status.sign_in;
  if (signIn?.minutes) {
    const refused = (signIn.wrong ?? 0) + (signIn.throttled ?? 0) + (signIn.wrong_code ?? 0);
    findings.push({ id: "sign_in", label: `Đăng nhập sai trong ${signIn.minutes} phút`, value: `${refused} lần`,
      level: refused >= THRESHOLDS.signInRefusedWarn || signIn.admin_new_network || (signIn.wrong_code ?? 0) >= THRESHOLDS.wrongCodeWarn ? "warn" : "ok",
      detail: (signIn.wrong_code ?? 0) >= THRESHOLDS.wrongCodeWarn ? "Có người biết mật khẩu nhưng không có mã xác thực." : signIn.admin_new_network ? "Có quản trị viên vừa đăng nhập từ mạng chưa từng dùng." : refused ? `${signIn.names_refused} tên tài khoản` : undefined });
  }
  const features = status.features;
  if (features) {
    const ending = features.expiring_soon ?? [];
    const level: Level = features.store_error ? "crit" : features.restart_required || ending.length ? "warn" : "ok";
    findings.push({ id: "features", label: "Tính năng", level,
      value: `${features.off} đang tắt, ${features.overrides} do quản trị đổi`,
      detail: features.store_error ? "Chưa đọc được các thay đổi đã lưu: đang dùng giá trị mặc định."
        : [features.restart_required ? `${features.restart_required} tính năng cần khởi động lại mới có tác dụng.` : "",
           ending.length ? `Sắp hết hạn trong 24 giờ: ${ending.map((e) => e.key).join(", ")}.` : ""].filter(Boolean).join(" ") || undefined });
  }
  return findings;
}

/** The single most urgent level on the page, for the page header. */
export function overallLevel(findings: Finding[]): Level {
  return worst(findings.map((finding) => finding.level));
}
