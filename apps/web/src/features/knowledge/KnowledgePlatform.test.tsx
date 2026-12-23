import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { KnowledgePlatform } from "./KnowledgePlatform";

vi.mock("../../components/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <>{children}</> }));

function setup({ serving = false, denied = false, author = false, runtime = [] as unknown[] } = {}) {
  const calls: Array<{ url: string; body: unknown }> = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url); const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ url: path, body });
    let value: unknown = {};
    if (path.endsWith("/users/me")) value = { user_id: author ? "editor" : "reviewer", roles: ["KNOWLEDGE_ADMIN"] };
    else if (path.endsWith("/state")) value = { mode: "postgres_bge", sources: [{ id: "source", title: "Văn bản", canonical_uri: "urn:test" }],
      versions: [{ version_id: "version", source_id: "source", filename: "document.txt", created_by: "editor", revision: 2,
        review_state: "APPROVED", publication_state: "DRAFT", original_sha256: "hash", rendition_sha256: "rendition", revoked_at: null, index_version: "bge-index" }],
      jobs: [{ id: "job", version_id: "version", state: "SUCCEEDED", stage: "REVIEW", progress: 100 }],
      desired: { release_id: "release", generation: 2, policy_generation: 0 }, is_serving: serving,
      serving: [], runtime, releases: [{ id: "release", document_count: 1, membership_sha256: "hash" }, { id: "next", document_count: 2, membership_sha256: "hash-2", predecessor_id: "release" }, { id: "older", document_count: 1, membership_sha256: "hash-0", predecessor_id: null }] };
    else if (path.endsWith("/rendition")) value = { pages: [{ page: null, text: "Evidence nguyên văn." }], issues: [] };
    else if (path.endsWith("/previews")) value = { preview_id: "preview", confirmation_token: "signed", expires_at: "2030-01-01T00:00:00Z",
      payload: { operation: "activate", target_id: "release", generation: 2, members: [{ version_id: "version" }] } };
    else if (path.endsWith("/confirmations")) value = { serving_confirmed: false };
    return new Response(JSON.stringify(denied ? { detail: "Không có quyền quản trị", code: "KNOWLEDGE_FORBIDDEN" } : value),
      { status: denied ? 403 : 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}
beforeEach(() => { localStorage.clear(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Real knowledge administration", () => {
  it("waits for runtime acknowledgement after explicit preview and confirmation", async () => {
    const calls = setup(); render(<KnowledgePlatform />);
    await screen.findByText("Chưa có xác nhận trợ lý đang dùng bản phát hành này");
    fireEvent.click(screen.getByRole("button", { name: "Phát hành" }));
    fireEvent.change(screen.getByLabelText("Bản phát hành"), { target: { value: "next" } });
    fireEvent.click(screen.getByText("Phát hành bản này"));
    const change = await screen.findByRole("region", { name: "Phát hành bản này?" });
    expect(calls.some(c => c.url.endsWith("/confirmations"))).toBe(false);
    fireEvent.click(within(change).getByRole("button", { name: "Phát hành" }));
    await screen.findByText(/Đã ghi thay đổi. Trợ lý chuyển sang bộ tài liệu mới khi hệ thống xác nhận/);
    expect(screen.queryByText("Trợ lý đang trả lời từ bản phát hành hiện tại")).toBeNull();
  });
  it("offers for each release only what the server would accept", async () => {
    setup(); render(<KnowledgePlatform />);
    fireEvent.click(await screen.findByRole("button", { name: "Phát hành" }));
    const desk = () => within(screen.getByRole("region", { name: "Phát hành" }));
    const choose = (value: string) => fireEvent.change(screen.getByLabelText("Bản phát hành"), { target: { value } });
    choose("release");
    expect(desk().getByText("Đây là bản đang được chọn cho trợ lý.")).toBeTruthy();
    expect(desk().queryByRole("button", { name: /bản này/ })).toBeNull();
    choose("older");
    expect(desk().getByRole("button", { name: "Quay về bản này" })).toBeEnabled();
    expect(desk().queryByRole("button", { name: "Phát hành bản này" })).toBeNull();
    choose("next");
    expect(desk().getByRole("button", { name: "Phát hành bản này" })).toBeEnabled();
    expect(desk().queryByRole("button", { name: "Quay về bản này" })).toBeNull();
  });

  it("shows a runtime error only for an instance that is still alive", async () => {
    setup({ runtime: [
      { instance_id: "old-dead-instance", error_code: "RELEASE_PREPARE_FAILED", live: false },
      { instance_id: "live-instance", error_code: "RELEASE_PREPARE_FAILED", live: true },
    ] });
    render(<KnowledgePlatform />);
    expect(await screen.findByText(/live-instance/)).toBeInTheDocument();
    expect(screen.queryByText(/old-dead-instance/)).toBeNull();
  });

  it("names the review and publication state of each document in words, and still finds it by code", async () => {
    setup(); render(<KnowledgePlatform />);
    expect(await screen.findByText("Đã duyệt, chưa phát hành")).toBeTruthy();
    expect(screen.queryByText(/APPROVED|DRAFT/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Tìm tài liệu"), { target: { value: "chua phat hanh" } });
    expect(screen.getByRole("button", { name: /document.txt/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Tìm tài liệu"), { target: { value: "DRAFT" } });
    expect(screen.getByRole("button", { name: /document.txt/ })).toBeTruthy();
  });

  it("does not offer authors independent review", async () => {
    setup({ author: true }); render(<KnowledgePlatform />);
    fireEvent.click(await screen.findByRole("button", { name: /document.txt/ }));
    await screen.findByText("Evidence nguyên văn.");
    expect(screen.queryByText("Duyệt nội dung")).toBeNull();
  });
  it("shows authorization failure without mock sources", async () => {
    setup({ denied: true }); render(<KnowledgePlatform />);
    await screen.findByRole("alert");
    expect(screen.queryByText("Tiếp nhận tài liệu")).toBeNull();
    expect(screen.queryByText("document.txt")).toBeNull();
  });

  it("opens the actual rendition when returning from a resolved intake", async () => {
    const calls = setup({ author: true });
    const originalFetch = global.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("/intakes")) return new Response(JSON.stringify({ items: [{
        id: "intake", filename: "received.pdf", version_id: "version", state: "SUCCEEDED", stage: "METADATA_RESOLVED",
        progress: 100, revision: 2, job_id: "intake-job", observed_at: "2026-10-26T00:00:00Z", hints: {}, issues: [] }] }));
      return originalFetch(url, init);
    }));
    render(<KnowledgePlatform />);
    fireEvent.click(await screen.findByRole("button", { name: "Tiếp nhận" }));
    fireEvent.click(await screen.findByRole("button", { name: /Mở để đối chiếu/ }));
    await screen.findByText("Evidence nguyên văn.");
    expect(calls.some(call => call.url.endsWith("/versions/version/rendition"))).toBe(true);
  });

  it("says a version without a rendition is not processed yet instead of showing an error", async () => {
    setup();
    const originalFetch = global.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("/rendition")) return new Response(JSON.stringify({ code: "ARTIFACT_NOT_FOUND", detail: "Chưa có artifact này." }),
        { status: 404, headers: { "Content-Type": "application/json" } });
      return originalFetch(url, init);
    }));
    render(<KnowledgePlatform />);
    fireEvent.click(await screen.findByRole("button", { name: /^Văn bản/ }));
    expect((await screen.findByTestId("rendition-missing")).textContent).toContain("chưa xử lý xong");
    expect(screen.queryByText("Chưa có artifact này.")).toBeNull();
  });
});
