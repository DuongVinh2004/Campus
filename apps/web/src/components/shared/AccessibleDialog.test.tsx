import React, { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

function Steps() {
  const [step, setStep] = useState(1), [busy, setBusy] = useState(false);
  return (
    <AccessibleDialog open onClose={() => undefined} labelledBy="step">
      <h2 id="step">{step === 1 ? "Chọn giờ" : "Kiểm tra lại"}</h2>
      {step === 1 ? <button key="1" type="button" disabled={busy} onClick={() => setBusy(true)}>Tiếp tục</button> : <button key="2" type="button">Xác nhận</button>}
      <button type="button" onClick={() => setStep(2)}>Câu trả lời đến</button>
    </AccessibleDialog>
  );
}

describe("a dialog that goes on to its next step", () => {
  it("puts focus on the heading of the new step once the pressed button is gone, and not while it waits", () => {
    render(<Steps />);
    const go = screen.getByRole("button", { name: "Tiếp tục" });
    go.focus();
    fireEvent.click(go);
    expect(screen.getByRole("heading")).not.toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "Câu trả lời đến" })); // the answer, not a press: focus is not moved by fireEvent
    expect(screen.getByRole("heading", { name: "Kiểm tra lại" })).toHaveFocus();
  });
});

function Opener({ gone }: { gone?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <section aria-label="Vùng">
      {!(gone && open) && <button type="button" onClick={() => setOpen(true)}>Mở</button>}
      {open && <AccessibleDialog open onClose={() => setOpen(false)} labelledBy="t"><h2 id="t">Sửa</h2><input autoFocus aria-label="Ô" /></AccessibleDialog>}
    </section>
  );
}

describe("focus after a dialog closes", () => {
  it("goes back to a button that was disabled while it prepared the question, once that is free again", async () => {
    function Asks() {
      const [step, setStep] = useState<"" | "busy" | "asked">("");
      return <main><section aria-label="Soạn"><button type="button" disabled={step !== ""} onClick={() => { setStep("busy"); setTimeout(() => setStep("asked"), 20); }}>Gửi</button></section>
        {step === "asked" && <AccessibleDialog open onClose={() => setTimeout(() => setStep(""), 0)} labelledBy="t"><h2 id="t">Gửi?</h2><button type="button">Quay lại</button></AccessibleDialog>}</main>;
    }
    render(<Asks />);
    const button = screen.getByRole("button", { name: "Gửi" });
    button.focus();
    fireEvent.click(button);
    button.blur(); // what a browser does to a button that becomes disabled; jsdom does not
    await screen.findByRole("dialog");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(button));
  });

  it.each([false, true])("goes to the opener, or to the part around it when the opener has gone (%s)", gone => {
    render(<Opener gone={gone} />);
    const button = screen.getByRole("button", { name: "Mở" });
    button.focus();
    fireEvent.click(button);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(document.activeElement).toBe(gone ? screen.getByRole("region", { name: "Vùng" }) : screen.getByRole("button", { name: "Mở" }));
  });
});

it("lets the second tap of a double tap go nowhere: what stood behind the dialog is not opened by it", async () => {
  const opened = vi.fn();
  function Page() {
    const [asking, setAsking] = useState(true);
    return <><button type="button" onClick={opened}>Lớp học</button>
      <AccessibleDialog open={asking} onClose={() => setAsking(false)} labelledBy="t"><h2 id="t">Gửi đơn?</h2><button type="button" onClick={() => setAsking(false)}>Gửi đơn</button></AccessibleDialog></>;
  }
  render(<Page />);
  const yes = screen.getByRole("button", { name: "Gửi đơn" }), at = { clientX: 180, clientY: 780 };
  fireEvent.mouseDown(yes, at);
  fireEvent.click(yes, { ...at, detail: 1 });
  const behind = screen.getByRole("button", { name: "Lớp học" });
  fireEvent.click(behind, { clientX: 184, clientY: 777, detail: 2 });
  expect(opened).not.toHaveBeenCalled();
  fireEvent.click(behind, { clientX: 20, clientY: 40, detail: 1 }); // another place is meant
  fireEvent.click(behind); // and so is the keyboard
  expect(opened).toHaveBeenCalledTimes(2);
  await new Promise(resolve => window.setTimeout(resolve, 450));
  fireEvent.click(behind, { ...at, detail: 1 });
  expect(opened).toHaveBeenCalledTimes(3);
});

it("stays open, unanswered, when the button that opens it is double-clicked", async () => {
  const yes = vi.fn();
  function Page() {
    const [asking, setAsking] = useState(false);
    return <><button type="button" onClick={() => setAsking(true)}>Gửi trả lời</button>
      <AccessibleDialog open={asking} onClose={() => setAsking(false)} labelledBy="t"><h2 id="t">Gửi?</h2><button type="button" onClick={yes}>Gửi</button></AccessibleDialog></>;
  }
  render(<Page />);
  const at = { clientX: 500, clientY: 600, detail: 1 }, opener = screen.getByRole("button", { name: "Gửi trả lời" });
  fireEvent.mouseDown(opener, at); fireEvent.click(opener, at);
  const backdrop = screen.getByRole("dialog").parentElement!, send = () => screen.getByRole("button", { name: "Gửi" });
  fireEvent.mouseDown(backdrop, at); fireEvent.click(backdrop, at);
  expect(screen.getByRole("dialog")).toBeTruthy();
  fireEvent.mouseDown(send(), at); fireEvent.click(send(), at); // it may as well land on the answer
  expect(yes).not.toHaveBeenCalled();
  await new Promise(resolve => window.setTimeout(resolve, 450));
  fireEvent.mouseDown(send(), at); fireEvent.click(send(), at);
  expect(yes).toHaveBeenCalledOnce();
  fireEvent.mouseDown(backdrop, { clientX: 5, clientY: 5 });
  expect(screen.queryByRole("dialog")).toBeNull();
});
