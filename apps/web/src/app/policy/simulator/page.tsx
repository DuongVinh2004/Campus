"use client";

import { PageMark } from "@/components/brand/page-mark";
import React from "react";
import { AppShell } from "../../../components/AppShell";
import { PolicySimulator } from "../../../features/policy/PolicySimulator";
import { useShellRole } from "../../../lib/shell-actor";

/** One page, worded for who opens it: a student checks themself; lecturers and officers check a student they advise. */
const SIMULATOR_INTRO: Record<string, string> = {
  student: "Điền số liệu của bạn để biết có đạt hay không, vướng ở điều kiện nào và theo điều khoản nào. Số liệu không được lưu.",
  lecturer: "Điền số liệu của sinh viên bạn đang tư vấn để biết có đạt hay không và theo điều khoản nào. Số liệu không được lưu.",
  staff: "Điền số liệu từ hồ sơ của sinh viên để đối chiếu với quy chế trước khi trả lời. Số liệu không được lưu.",
  admin: "Thử quy định đang áp dụng với số liệu mẫu để xem kết quả và điều khoản căn cứ. Số liệu không được lưu.",
};

function SimulatorHeading() {
  const role = useShellRole();
  return (
    <header className="campus-page-heading">
      <div>
        <h1><PageMark />Kiểm tra điều kiện theo quy chế</h1>
        <p data-testid="simulator-intro">{SIMULATOR_INTRO[role ?? "student"] ?? SIMULATOR_INTRO.student}</p>
      </div>
    </header>
  );
}

export default function PolicySimulatorPage() {
  return (
    <AppShell activeNav="policySimulator">
      <div className="campus-page">
        <SimulatorHeading />
        <PolicySimulator />
      </div>
    </AppShell>
  );
}
