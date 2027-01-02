"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleHelp, Lock, RefreshCw, XOctagon } from "lucide-react";
import { ApiClientError } from "../../lib/api/client";
import { IconButton } from "@/components/shared/IconButton";
import { assessStatus, overallLevel, type Finding, type Level } from "../../lib/ops-assess";
import { opsStatusApi, type OpsAgent, type OpsStatus } from "../../lib/ops-status-api";
import { clock } from "../../lib/vn-date";

const REFRESH_MS = 30_000;

const LEVEL_TEXT: Record<Level, string> = { ok: "Bình thường", warn: "Có mục cần chú ý", crit: "Có mục nghiêm trọng", unknown: "Chưa đủ dữ liệu để đánh giá" };
const LEVEL_TONE: Record<Level, string> = { ok: "success", warn: "warning", crit: "danger", unknown: "neutral" };
const LEVEL_ICON = { ok: CheckCircle2, warn: AlertTriangle, crit: XOctagon, unknown: CircleHelp };
const LEVEL_WORD: Record<Level, string> = { ok: "Bình thường", warn: "Cần chú ý", crit: "Nghiêm trọng", unknown: "Chưa đủ dữ liệu" };
const GROUPS: { title: string; levels: Level[] }[] = [
  { title: "Cần xem ngay", levels: ["crit", "warn"] },
  { title: "Bình thường", levels: ["ok"] },
  { title: "Chưa có số liệu", levels: ["unknown"] },
];

/** A small line drawn as one SVG path; no chart library. `null` points leave a gap. */
export function Sparkline({ values, label, max }: { values: Array<number | null>; label: string; max?: number }) {
  const width = 240;
  const height = 56;
  const ceiling = max ?? Math.max(1, ...values.map((v) => v ?? 0));
  const step = values.length > 1 ? width / (values.length - 1) : width;
  let path = "";
  let pen = false;
  values.forEach((value, index) => {
    if (value === null) {
      pen = false;
      return;
    }
    const x = (index * step).toFixed(1);
    const y = (height - 2 - (Math.min(value, ceiling) / ceiling) * (height - 4)).toFixed(1);
    path += `${pen ? "L" : "M"}${x} ${y} `;
    pen = true;
  });
  return (
    <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none">
      <path d={path.trim() || `M0 ${height - 2}`} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function Hour({ title, values, none, unit, tone }: { title: string; values: Array<number | null>; none: string; unit: string; tone?: string }) {
  const top = Math.max(0, ...values.map((value) => value ?? 0));
  return (
    <figure className="campus-panel adm-hour" data-tone={tone}>
      <figcaption>{title}{top > 0 && <small>nhiều nhất {top} {unit}</small>}</figcaption>
      {top === 0 ? <p>{none}</p> : (
        <>
          <Sparkline values={values} label={`${title}, theo từng phút`} />
          <p aria-hidden="true"><span>60 phút trước</span><span>Bây giờ</span></p>
        </>
      )}
    </figure>
  );
}

function Check({ finding }: { finding: Finding }) {
  const Icon = LEVEL_ICON[finding.level];
  return (
    <li data-testid={`ops-${finding.id}`} data-level={finding.level}>
      <Icon size={20} aria-hidden="true" />
      <div><strong>{finding.label}</strong><span className="sr-only">: {LEVEL_WORD[finding.level]}</span>{finding.detail && <small>{finding.detail}</small>}</div>
      <span>{finding.value}</span>
    </li>
  );
}

const AGENT_LABEL: Record<string, string> = {
  planner: "Hỏi kèm nhờ làm thủ tục", rules: "Kiểm điều kiện theo quy tắc", timetable: "Lịch học, lịch thi", records: "Hỏi về hồ sơ học tập của mình", staff_brief: "Tóm tắt hồ sơ cho cán bộ",
  knowledge_ops: "Rà soát tài liệu mới", policy_explainer: "Nhắc quy định thay đổi",
};

/** What each part of the assistant did in the last hour. "Dự phòng" rises when the model does not answer: replies still look normal then. */
function AgentTable({ agents }: { agents: Record<string, OpsAgent> }) {
  const rows = Object.entries(agents);
  return (
    <section data-testid="ops-agents" className="campus-panel adm-agents">
      <h2>Trợ lý trong 60 phút qua</h2>
      {rows.length === 0 ? <p>Chưa có lượt nào.</p> : (
        <>
          <p>Dự phòng là lượt mô hình không trả lời được nên hệ thống làm theo quy tắc có sẵn. Số này tăng thì nên kiểm tra mô hình.</p>
          <table className="campus-table campus-rows">
            <thead><tr><th scope="col">Phần việc</th><th scope="col">Đã xem xét</th><th scope="col">Có đóng góp</th><th scope="col">Dự phòng</th><th scope="col">Lỗi</th><th scope="col">95% xong trong</th></tr></thead>
            <tbody>
              {rows.map(([name, agent]) => (
                <tr key={name}>
                  <th scope="row">{AGENT_LABEL[name] ?? name}</th>
                  <td data-label="Đã xem xét">{agent.runs}</td>
                  <td data-label="Có đóng góp">{agent.used}</td>
                  <td data-label="Dự phòng">{agent.fallback}</td>
                  <td data-label="Lỗi">{agent.errors}</td>
                  <td data-label="95% xong trong">{agent.p95_s_le === null ? "Chưa đo được" : `${String(agent.p95_s_le).replace(".", ",")} giây`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

export function OperationsPanel({ refreshMs = REFRESH_MS }: { refreshMs?: number }) {
  const [status, setStatus] = useState<OpsStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [loading, setLoading] = useState(true);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      setStatus(await opsStatusApi.get());
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.problem.status === 403) setForbidden(true);
      else setError(caught instanceof ApiClientError ? caught.message : "Không tải được trạng thái máy chủ.");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, refreshMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") void load();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [load, refreshMs]);

  if (forbidden) {
    return <section data-testid="ops-forbidden" role="alert" className="campus-panel campus-empty-state" data-tone="warning"><Lock aria-hidden="true" /><h2>Bạn chưa có quyền xem</h2><p>Chỉ quản trị viên mới xem được trạng thái máy chủ.</p></section>;
  }
  if (loading && !status) {
    return <section data-testid="ops-loading" role="status" className="campus-panel"><span className="sr-only">Đang tải trạng thái máy chủ…</span>{[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="campus-skeleton adm-row-skeleton" aria-hidden="true" />)}</section>;
  }
  if (!status) {
    return (
      <section data-testid="ops-error" role="alert" className="campus-panel campus-empty-state" data-tone="danger">
        <AlertTriangle aria-hidden="true" />
        <h2>Chưa tải được trạng thái máy chủ</h2>
        <p>{error}</p>
        <button type="button" className="fluent-btn-secondary" onClick={() => void load()}>Thử lại</button>
      </section>
    );
  }

  const findings = assessStatus(status);
  const overall = overallLevel(findings);
  return (
    <section data-testid="ops-panel" aria-label="Trạng thái máy chủ" className="adm">
      <div className="adm-bar">
        <p data-testid="ops-overall" data-level={overall} className="campus-pill adm-overall" data-tone={LEVEL_TONE[overall]}>{LEVEL_TEXT[overall]}</p>
        <p className="adm-fresh"><span>Cập nhật lúc {clock(status.generated_at)}, tự tải lại mỗi 30 giây</span><IconButton label="Tải lại trạng thái máy chủ" onClick={() => void load()} icon={<RefreshCw size={18} />} /></p>
      </div>
      {error && <p role="alert" className="campus-alert" data-tone="warning"><AlertTriangle size={18} aria-hidden="true" /><span>Chưa tải lại được: {error} Đang hiện số liệu lần trước.</span></p>}
      {GROUPS.map(({ title, levels }) => {
        const items = findings.filter((finding) => levels.includes(finding.level)).sort((a, b) => levels.indexOf(a.level) - levels.indexOf(b.level));
        return items.length > 0 && (
          <section key={title} className="campus-panel">
            <h2>{title} <small>{items.length}</small></h2>
            <ul className="adm-checks">{items.map((finding) => <Check key={finding.id} finding={finding} />)}</ul>
          </section>
        );
      })}
      <div className="adm-pair">
        <Hour title="Lượt hỏi trong 60 phút qua" values={status.series.turns} unit="lượt mỗi phút" none="Chưa có lượt hỏi nào." />
        <Hour title="Lượt lỗi trong 60 phút qua" values={status.series.errors} unit="lượt mỗi phút" none="Không có lượt lỗi nào." tone="danger" />
      </div>
      {status.turns.last_60m.agents && <AgentTable agents={status.turns.last_60m.agents} />}
    </section>
  );
}
