"use client";

import React from "react";
import { AppShell } from "../../../components/AppShell";
import { PolicySimulator } from "../../../features/policy/PolicySimulator";
import { useShellRole } from "../../../lib/shell-actor";

/** One page, worded for who opens it: a student checks themself; lecturers and officers check a student they advise. */
const SIMULATOR_INTRO: Record<string, string> = {
  student: "Nhập số liệu của bạn để biết có đạt điều kiện hay không, kèm điều khoản làm căn cứ và ngưỡng cần đạt.",
  lecturer: "Nhập số liệu của sinh viên bạn đang tư vấn (điểm, tín chỉ, số buổi vắng…) để biết sinh viên đó có đạt điều kiện hay không, kèm điều khoản làm căn cứ. Số liệu không được lưu.",
  staff: "Nhập số liệu từ hồ sơ của sinh viên để đối chiếu điều kiện theo quy chế trước khi trả lời, kèm điều khoản làm căn cứ. Số liệu không được lưu.",
  admin: "Kiểm tra luật quy chế đang chạy với số liệu mẫu: kết quả, điều khoản căn cứ và ngưỡng cần đạt. Số liệu không được lưu.",
};

function SimulatorHeading() {
  const role = useShellRole();
  return (
    <header className="campus-page-heading">
      <div data-eyebrow="Quy chế đào tạo">
        <h1>Kiểm tra điều kiện theo quy chế</h1>
        <p data-testid="simulator-intro">{SIMULATOR_INTRO[role ?? "student"] ?? SIMULATOR_INTRO.student}</p>
      </div>
    </header>
  );
}

export default function PolicySimulatorPage() {
  return (
    <AppShell activeNav="policySimulator">
      <div className="campus-knowledge space-y-6">
        <SimulatorHeading />
        <PolicySimulator />
      </div>
    </AppShell>
  );
}
