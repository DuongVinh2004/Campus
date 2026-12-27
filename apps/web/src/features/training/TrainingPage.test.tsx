import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock("../../lib/features", async original => ({ ...(await original<object>()), FeatureGate: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
import { TrainingPage } from "./TrainingPage";
import { Empty } from "./shared";

afterEach(cleanup);

describe("TrainingPage", () => {
  // jsdom does not load the app stylesheet, so the test ties the page frame to the rule that pads its cards.
  it("frames every training screen so that its cards get inner padding", () => {
    render(<TrainingPage activeNav="training" title="Đào tạo" description="Mô tả" feature="training.office"><Empty>Chưa có lớp.</Empty></TrainingPage>);
    expect(screen.getByTestId("empty").closest(".campus-training")).not.toBeNull();
    const css = readFileSync(resolve(__dirname, "../../app/globals.css"), "utf-8");
    expect(css).toMatch(/\.campus-training \.campus-card\s*\{\s*padding:/);
  });
});
