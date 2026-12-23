import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ShortcutsDialog } from "@/components/ShortcutsDialog";
import { rowKeys, setShortcutsOn, useShortcuts } from "./shortcuts";

const run = vi.fn();
function Page({ dialog = false }: { dialog?: boolean }) {
  useShortcuts({ j: run, ArrowRight: run });
  return <><input aria-label="Ô nhập" /><div role="tablist"><button role="tab" aria-selected="true">Thẻ</button></div>{dialog && <div role="dialog" aria-modal="true" />}</>;
}

describe("single-key shortcuts", () => {
  afterEach(() => { cleanup(); vi.clearAllMocks(); setShortcutsOn(true); });

  it("run on the page, whatever the case of the letter", () => {
    render(<Page />);
    fireEvent.keyDown(document.body, { key: "J" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("stay out of the way of typing, browser shortcuts, tabs and open dialogs", () => {
    const { rerender } = render(<Page />);
    fireEvent.keyDown(screen.getByLabelText("Ô nhập"), { key: "j" });
    fireEvent.keyDown(document.body, { key: "j", ctrlKey: true });
    fireEvent.keyDown(screen.getByRole("tab"), { key: "ArrowRight" });
    rerender(<Page dialog />);
    fireEvent.keyDown(document.body, { key: "j" });
    expect(run).not.toHaveBeenCalled();
  });

  it("can be switched off from the list of keys, which names only the keys of the person's own pages", () => {
    render(<><Page /><ShortcutsDialog open onClose={() => undefined} pages={["schedule"]} /></>);
    expect(screen.getByText("Tuần sau")).toBeDefined();
    expect(screen.queryByText("Hồ sơ kế tiếp")).toBeNull();
    const off = screen.getByRole("switch", { name: /Dùng phím tắt một phím/ });
    fireEvent.click(off);
    cleanup();
    render(<Page />);
    fireEvent.keyDown(document.body, { key: "j" });
    expect(run).not.toHaveBeenCalled();
  });
});

describe("rowKeys", () => {
  it("opens the next and the previous row and stops at both ends", () => {
    const open = vi.fn();
    rowKeys(["a", "b"], null, open, "row-").j();
    rowKeys(["a", "b"], "a", open, "row-").j();
    rowKeys(["a", "b"], "b", open, "row-").j();
    rowKeys(["a", "b"], "b", open, "row-").k();
    rowKeys(["a", "b"], "a", open, "row-").k();
    expect(open.mock.calls.map(([id]) => id)).toEqual(["a", "b", "a"]);
  });
});
