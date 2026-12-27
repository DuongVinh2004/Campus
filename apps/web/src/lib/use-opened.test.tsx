import React, { useState } from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { TypedTextGuard } from "@/components/shared/unsaved";
import { useOpened } from "./use-opened";

vi.mock("next/navigation", () => ({ usePathname: () => "/tickets" }));

/** A list and what is opened from it. `keeps`: closed, the item is only covered. `over` false: they stand side by side. */
function Board({ keeps = false, over = true }: { keeps?: boolean; over?: boolean }) {
  const [id, setId] = useState<string | null>(null), [last, setLast] = useState("");
  const show = (next: string | null) => { setId(next); if (next) setLast(next); };
  const address = useOpened("id", show, { keeps, along: ["page"] });
  const open = (next: string) => { show(next); address(next, { over, more: { page: `${next}1` } }); };
  const item = keeps ? last : id;
  return <><p>{id ? `đang mở ${id}` : "danh sách"}</p><button onClick={() => open("a")}>A</button><button onClick={() => open("b")}>B</button>
    <button onClick={() => { show(null); address(null); }}>Về danh sách</button>{item && <textarea key={item} aria-label="Lời nhắn" />}</>;
}
const draw = (props: React.ComponentProps<typeof Board> = {}) => render(<ConfirmProvider><TypedTextGuard /><Board {...props} /></ConfirmProvider>);
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const at = () => window.location.pathname + window.location.search;
const write = () => { const box = screen.getByLabelText("Lời nhắn"); fireEvent.focusIn(box); fireEvent.input(box, { target: { value: "Em muốn mở lại hồ sơ" } }); };

beforeEach(() => { window.history.pushState(null, "", "/"); window.history.pushState(null, "", "/tickets"); });
afterEach(cleanup);

it("returns to the list with a step back, and opens the same item again with a step forward", async () => {
  draw(); press("A");
  expect(at()).toBe("/tickets?id=a&page=a1");
  window.history.back();
  await screen.findByText("danh sách"); expect(at()).toBe("/tickets");
  window.history.forward();
  await screen.findByText("đang mở a");
});

it("leaves no dead step behind: the button back to the list takes the item out of the history", async () => {
  draw();
  for (const name of ["A", "B"]) { press(name); press("Về danh sách"); await waitFor(() => expect(at()).toBe("/tickets")); }
  window.history.back();
  await waitFor(() => expect(at()).toBe("/"));
});

it("takes one step for all items looked at in a row, and none where the list stays beside them", async () => {
  draw(); press("A"); press("B"); expect(at()).toBe("/tickets?id=b&page=b1");
  window.history.back(); await waitFor(() => expect(at()).toBe("/tickets")); cleanup();
  draw({ over: false }); press("A"); expect(at()).toBe("/tickets?id=a&page=a1");
  window.history.back(); await waitFor(() => expect(at()).toBe("/"));
});

it("came by a link of its own: the button puts the list in its place", async () => {
  window.history.replaceState(null, "", "/tickets?id=a&page=a1");
  draw(); press("Về danh sách"); expect(at()).toBe("/tickets");
  window.history.back(); await waitFor(() => expect(at()).toBe("/"));
});

it("asks before a step back that drops what was typed, and not where the list only covers it", async () => {
  draw(); press("A"); write(); window.history.back();
  const card = await screen.findByRole("dialog"); expect(at()).toBe("/tickets?id=a&page=a1"); expect(screen.getByText("đang mở a")).toBeTruthy();
  fireEvent.click(within(card).getByRole("button", { name: "Rời trang" }));
  await screen.findByText("danh sách"); expect(at()).toBe("/tickets"); cleanup();
  await new Promise(resolve => window.setTimeout(resolve, 1100)); // the "yes" has been used up
  draw({ keeps: true }); press("A"); write(); window.history.back();
  await screen.findByText("danh sách"); expect(screen.queryByRole("dialog")).toBeNull();
  expect((screen.getByLabelText("Lời nhắn") as HTMLTextAreaElement).value).toBe("Em muốn mở lại hồ sơ");
});
