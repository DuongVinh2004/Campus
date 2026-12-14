import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { OpenRequestNotice } from "./OpenRequestNotice";
import { ticketsApi } from "@/lib/campus-ops-api";

vi.mock("@/lib/campus-ops-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/campus-ops-api")>();
  return { ...actual, OPS_ENABLED: true, ticketsApi: { ...actual.ticketsApi, mine: vi.fn() } };
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const t = (id: string, kind: string, status: string) => ({ id, code: `HS-${id}`, service_kind: kind, status });

describe("OpenRequestNotice", () => {
  it("names only open cases of the same kind", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [t("1", "STUDENT_CERTIFICATE", "IN_REVIEW"), t("2", "STUDENT_CERTIFICATE", "RESOLVED"),
      t("3", "GRADE_APPEAL", "SUBMITTED")] } as never);
    render(<OpenRequestNotice kind="STUDENT_CERTIFICATE" />);
    const notice = await screen.findByTestId("open-request-notice");
    expect(notice).toHaveTextContent("HS-1");
    expect(notice).not.toHaveTextContent("HS-2");
    expect(notice).not.toHaveTextContent("HS-3");
    expect(screen.getByRole("link", { name: "HS-1" }).getAttribute("href")).toBe("/tickets?id=1");
  });

  it("shows nothing when there is no open case of that kind", async () => {
    vi.mocked(ticketsApi.mine).mockResolvedValue({ items: [t("2", "STUDENT_CERTIFICATE", "CANCELLED")] } as never);
    const { container } = render(<OpenRequestNotice kind="STUDENT_CERTIFICATE" />);
    await waitFor(() => expect(ticketsApi.mine).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });
});
