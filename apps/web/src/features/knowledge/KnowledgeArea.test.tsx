import React from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ShellActorContext } from "@/lib/shell-actor";

vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useFeatureCheck: () => () => true }));
import { KnowledgeArea, type KnowledgePage } from "./KnowledgeArea";

afterEach(cleanup);
const open = (current: KnowledgePage, roles: string[]) => render(
  <ShellActorContext.Provider value={{ loaded: true, roles }}>
    <KnowledgeArea current={current} title="Trang" description=""><p>Nội dung trang</p></KnowledgeArea>
  </ShellActorContext.Provider>);

it("gives a contributor the two pages the API answers them, and nothing else", () => {
  const view = open("policy-rules", ["KNOWLEDGE_CONTRIBUTOR"]);
  expect(screen.getByText("Nội dung trang")).toBeTruthy();
  expect(within(screen.getByRole("navigation")).getAllByRole("link").map(link => link.textContent)).toEqual(["Thêm tài liệu", "Luật từ quy chế"]);
  view.unmount();
  open("sources", ["KNOWLEDGE_CONTRIBUTOR"]);
  expect(screen.queryByText("Nội dung trang")).toBeNull();
  expect(screen.getByRole("alert").textContent).toContain("Trang này dành cho quản trị tri thức");
});

it("shows no row of pages to a role that has none of them", () => {
  open("documents", ["STUDENT"]);
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.getByRole("alert")).toBeTruthy();
});
