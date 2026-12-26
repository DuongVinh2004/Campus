import React, { useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { guardHistory } from "@/lib/history-guard";
import { installMutationObserver } from "@/lib/mutation-feedback";
import { ConfirmProvider } from "./ConfirmProvider";
import { TypedTextGuard, useUnsaved } from "./unsaved";

let here = "/privacy";
vi.mock("next/navigation", () => ({ usePathname: () => here }));

const followed = vi.fn();
const Menu = () => <a href="/schedule" onClick={event => { event.preventDefault(); followed(); }}>Lịch học</a>;
function Form({ own = false, ...box }: { own?: boolean } & React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const [text, setText] = useState("");
  useUnsaved(own && !!text);
  return <><textarea aria-label="Nội dung" {...box} value={text} onChange={event => setText(event.target.value)} /><button onClick={() => setText("")}>Xóa chữ</button></>;
}
const open = (form: React.ReactNode) => render(<ConfirmProvider><TypedTextGuard /><Menu />{form}</ConfirmProvider>);
const write = (value = "Em xin bản sao dữ liệu của mình") => { fireEvent.focusIn(screen.getByLabelText("Nội dung")); fireEvent.change(screen.getByLabelText("Nội dung"), { target: { value } }); };
const leave = () => fireEvent.click(screen.getByRole("link", { name: "Lịch học" }));

beforeEach(() => { followed.mockReset(); here = "/privacy"; window.history.replaceState(null, "", "/privacy"); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("asks before a paragraph typed in any form of the site is lost, once, and lets go on yes", async () => {
  open(<Form own />); // the form's own guard and the one of the site must not both ask
  leave();
  expect(followed).toHaveBeenCalledOnce(); // nothing typed yet
  write(); leave();
  expect(followed).toHaveBeenCalledOnce();
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rời trang" }));
  await waitFor(() => expect(followed).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("asks nothing once the text is gone, was sent, or comes back by itself", async () => {
  const { unmount } = open(<Form />);
  write(); fireEvent.click(screen.getByRole("button", { name: "Xóa chữ" })); leave();
  expect(followed).toHaveBeenCalledTimes(1);
  const original = window.fetch;
  window.fetch = vi.fn(async () => new Response("{}", { status: 200 })) as typeof fetch;
  const stop = installMutationObserver(() => {});
  write();
  await act(async () => { await window.fetch("/v1/privacy/requests", { method: "POST" }); });
  stop(); window.fetch = original;
  leave();
  expect(followed).toHaveBeenCalledTimes(2);
  unmount();
  open(<Form data-keeps-text />);
  write(); leave();
  expect(followed).toHaveBeenCalledTimes(3);
  cleanup(); here = "/chat"; // this page keeps its drafts itself
  open(<Form />);
  write(); leave();
  expect(followed).toHaveBeenCalledTimes(4);
});

it("asks the older guard when the newest has nothing to say about a step back", () => {
  const older = vi.fn(() => true), newest = vi.fn(() => false);
  const letGo = [guardHistory(older), guardHistory(newest)];
  fireEvent.popState(window);
  expect(newest).toHaveBeenCalledOnce();
  expect(older).toHaveBeenCalledOnce();
  letGo[1](); fireEvent.popState(window);
  expect(newest).toHaveBeenCalledOnce();
  expect(older).toHaveBeenCalledTimes(2);
  letGo[0]();
});
