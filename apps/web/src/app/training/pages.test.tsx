import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import TrainingOfficePage from "./page";
import TrainingApprovalsPage from "./approvals/page";
import TrainingAssignmentsPage from "./assignments/page";
import RegistrationPage from "../registration/page";
import { section, term, year } from "../../features/training/test-api";

// Feature flags on unless a test turns them off; the menu shows what the roles allow.
const flags = { on: true };
vi.mock("../../lib/features", async (original) => ({
  ...(await original<typeof import("../../lib/features")>()),
  useNavEnabled: () => () => flags.on,
  useFeaturesLoaded: () => true,
  FeatureGate: ({ children, fallback }: { children: React.ReactNode; fallback?: React.ReactNode }) => <>{flags.on ? children : fallback}</>,
}));

let roles: string[] = [];
const urls: string[] = [];
const API: Record<string, unknown> = {
  "/v1/training/years": [year()],
  "/v1/training/years/y1/terms": [term()],
  "/v1/training/terms/t1/sections": [section()],
  "/v1/training/terms/t1/sync": { term_id: "t1", pending: {}, total: 0, errors: [] },
  "/v1/training/approvals": [],
  "/v1/training/assignments?term=t1": { term_id: "t1", term: "Học kỳ II", scope: "MEMBER", departments: ["CNPM"], sections: [section()], lecturers: [] },
  "/v1/registration/current": { student_code: "SIM-SV-0001", program: null, limits: { average: 20, minimum: 13.3, maximum: 30 },
    terms: [{ ...term({ status: "PUBLISHED", rounds: [{ id: "r1", kind: "ENROL", is_open: true }] }), credits: 15, enrolments: [], sections: [] }] },
  "/v1/registration/wishes": [],
};

beforeEach(() => {
  flags.on = true;
  urls.length = 0;
  vi.stubEnv("NEXT_PUBLIC_KNOWLEDGE_PLATFORM", "true");
  vi.stubGlobal("BroadcastChannel", undefined);
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input).replace(/^https?:\/\/[^/]+/, "");
    urls.push(url);
    const body = url in API ? API[url] : { user_id: "019a0000-0000-7000-8000-000000000001", display_name: "Synthetic owner", roles };
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

describe("training office pages per role", () => {
  it("/training: the training officer gets the nine-tab workspace", async () => {
    roles = ["TRAINING_OFFICER"];
    render(<TrainingOfficePage />);
    expect(await heading("Phòng Đào tạo")).toBeInTheDocument();
    expect(await screen.findByRole("tablist", { name: "Việc của Phòng Đào tạo" })).toBeInTheDocument();
    expect(await screen.findByText(/Tiến độ Học kỳ II/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Phòng Đào tạo" }).length).toBeGreaterThan(0);
  });

  it("/training/approvals: the academic board sees the plans waiting (none here)", async () => {
    roles = ["ACADEMIC_BOARD"];
    render(<TrainingApprovalsPage />);
    expect(await heading("Phê duyệt kế hoạch")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Không có kế hoạch nào đang chờ duyệt" })).toBeInTheDocument();
  });

  it("/training/assignments?term=: the department head sees their department's sections for that term", async () => {
    roles = ["LECTURER", "DEPARTMENT_HEAD"];
    render(await TrainingAssignmentsPage({ searchParams: Promise.resolve({ term: "t1" }) }));
    expect(await heading("Phân công giảng dạy")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "1 lớp chưa có giảng viên" })).toBeInTheDocument();
    expect(screen.getByText(/^1 lớp học phần của bộ môn CNPM/)).toBeInTheDocument();
    expect(urls).toContain("/v1/training/assignments?term=t1");
  });

  it("/registration: the student gets the credit bar while a round is open, and the menu entry with it", async () => {
    roles = ["STUDENT"];
    render(<RegistrationPage />);
    expect(await heading("Đăng ký học phần")).toBeInTheDocument();
    expect(await screen.findByTestId("credit-bar")).toHaveTextContent("15 tín chỉ");
    await waitFor(() => expect(screen.getAllByRole("link", { name: "Đăng ký học phần" }).length).toBeGreaterThan(0));
  });

  it("says the feature is off instead of loading the screen", async () => {
    flags.on = false;
    roles = ["TRAINING_OFFICER"];
    render(<TrainingOfficePage />);
    expect(await screen.findByText(/Tính năng này đang tắt/)).toBeInTheDocument();
    expect(urls.some(u => u.startsWith("/v1/training"))).toBe(false);
  });
});
