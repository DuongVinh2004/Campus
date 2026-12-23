import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AccessibleDialog } from "./AccessibleDialog";

// jsdom lays nothing out: without a box every button counts as hidden.
beforeEach(() => { vi.spyOn(HTMLElement.prototype, "getClientRects").mockReturnValue([{}] as unknown as DOMRectList); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function Stacked({ onCloseBelow }: { onCloseBelow: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <AccessibleDialog open onClose={onCloseBelow} labelledBy="below">
      <h2 id="below">Sửa thông báo</h2>
      <button type="button" onClick={() => setAsking(true)}>Lưu</button>
      <AccessibleDialog open={asking} onClose={() => setAsking(false)} labelledBy="above">
        <h2 id="above">Thu hồi?</h2>
        <button type="button" data-autofocus>Quay lại</button>
        <button type="button">Thu hồi</button>
      </AccessibleDialog>
    </AccessibleDialog>
  );
}

describe("a dialog opened over another", () => {
  it("is the only one that takes Escape and Tab; the one underneath takes them again when it closes", () => {
    const closeBelow = vi.fn();
    render(<Stacked onCloseBelow={closeBelow} />);
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    const back = screen.getByRole("button", { name: "Quay lại" });
    expect(document.activeElement).toBe(back);
    // Not prevented: the browser moves on to the next button.
    expect(fireEvent.keyDown(back, { key: "Tab" })).toBe(true);
    fireEvent.keyDown(back, { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Quay lại" })).toBeNull();
    expect(closeBelow).not.toHaveBeenCalled();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(closeBelow).toHaveBeenCalledOnce();
  });
});
