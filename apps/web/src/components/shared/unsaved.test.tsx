import React, { useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { guardHistory } from "@/lib/history-guard";
import { installMutationObserver } from "@/lib/mutation-feedback";
import { ChatDraftSessionProvider, useActorRouteState, useUnsentDraft } from "@/features/chat/draft-store";
import { ConfirmProvider } from "./ConfirmProvider";
import { leaveBy, TypedTextGuard, useUnsaved } from "./unsaved";

let here = "/privacy";
vi.mock("next/navigation", () => ({ usePathname: () => here }));

const followed = vi.fn();
const Menu = () => <a href="/schedule" onClick={event => { event.preventDefault(); followed(); }}>Lịch học</a>;
function Form({ own = false, ...box }: { own?: boolean } & React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const [text, setText] = useState("");
  useUnsaved(own && !!text);
  return <><textarea aria-label="Nội dung" {...box} value={text} onChange={event => setText(event.target.value)} /><button onClick={() => setText("")}>Xóa chữ</button></>;
}
/** The browser moves by itself: nobody calls replaceState, so the page hears of it from popstate only. */
const moveTo = (path: string) => History.prototype.replaceState.call(window.history, null, "", path);
const open = (form: React.ReactNode) => render(<ConfirmProvider><TypedTextGuard /><Menu />{form}</ConfirmProvider>);
const write = (value = "Em xin bản sao dữ liệu của mình") => { fireEvent.focusIn(screen.getByLabelText("Nội dung")); fireEvent.input(screen.getByLabelText("Nội dung"), { target: { value } }); };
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
  await new Promise(resolve => window.setTimeout(resolve, 1100));
});

it("asks nothing once the text is gone, was sent, or comes back by itself", async () => {
  const { unmount } = open(<Form />);
  write(); fireEvent.click(screen.getByRole("button", { name: "Xóa chữ" })); leave();
  expect(followed).toHaveBeenCalledTimes(1);
  const original = window.fetch;
  window.fetch = vi.fn(async () => new Response("{}", { status: 200 })) as typeof fetch;
  const stop = installMutationObserver(() => {});
  write();
  await act(async () => { await window.fetch("/v1/privacy/requests", { method: "POST", body: JSON.stringify({ kind: "COPY", detail: "Em xin bản sao dữ liệu của mình" }) }); });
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

const settled = () => new Promise(resolve => window.setTimeout(resolve, 1100)); // a "yes" lets everything pass for a second

it.each([
  ["another request is answered on the same page", [["/v1/classes/previews/7:confirm", {}]], true],
  ["a preview of the text was only looked at", [["/v1/classes/12/leave:preview", { reason: "Em xin bản sao\ndữ liệu của mình" }]], true],
  ["the preview with the text was confirmed", [["/v1/classes/12/leave:preview", { reason: "Em xin bản sao\ndữ liệu của mình" }], ["/v1/classes/previews/preview-1:confirm", {}]], false],
  ["its preview was closed and another request confirmed", [["/v1/classes/12/leave:preview", { reason: "Em xin bản sao\ndữ liệu của mình" }], ["/v1/classes/13/leave:preview", { approve: true }], ["/v1/classes/previews/preview-2:confirm", {}]], true],
  ["a ticket preview with the text was confirmed by its token", [["/v1/tickets/preview", { description: "Em xin bản sao\ndữ liệu của mình" }], ["/v1/tickets", { confirmation_token: "token-1" }]], false],
  ["a draft was saved without a word", [["/v1/announcements/drafts", { body: ["Em xin bản sao", "dữ liệu của mình"] }]], false],
])("after %s", async (_, writes, asks) => {
  open(<Form />);
  const original = window.fetch;
  let count = 0;
  window.fetch = vi.fn(async () => Response.json({ preview_id: `preview-${++count}`, summary: { confirmation_token: `token-${count}` } })) as typeof fetch;
  const stop = installMutationObserver(() => {});
  write("Em xin bản sao\ndữ liệu của mình");
  for (const [url, body] of writes) await act(async () => { await window.fetch(url as string, { method: "POST", body: JSON.stringify(body) }); });
  stop(); window.fetch = original;
  leave();
  expect(followed).toHaveBeenCalledTimes(asks ? 0 : 1);
  if (asks) fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
});

it("still asks about a short text when other words that happen to have it in them were saved", async () => {
  open(<Form />);
  const original = window.fetch;
  window.fetch = vi.fn(async () => Response.json({})) as typeof fetch;
  const stop = installMutationObserver(() => {});
  write("1A");
  await act(async () => { await window.fetch("/v1/me", { method: "PUT", body: JSON.stringify({ address: "Số 21A phố Thử" }) }); });
  leave();
  expect(followed).not.toHaveBeenCalled();
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
  await act(async () => { await window.fetch("/v1/me", { method: "PUT", body: JSON.stringify({ address: "1A" }) }); });
  stop(); window.fetch = original;
  leave();
  expect(followed).toHaveBeenCalledTimes(1);
});

it("knows a rule typed as JSON that went out as what it says", async () => {
  open(<Form />);
  const original = window.fetch;
  window.fetch = vi.fn(async () => Response.json({})) as typeof fetch;
  const stop = installMutationObserver(() => {});
  const rule = { id: "r1", limits: [{ max: 25 }], text: "Tối đa" };
  write(JSON.stringify(rule, null, 2));
  const save = (body: object) => act(async () => { await window.fetch("/v1/policy-rules/drafts/d1", { method: "PUT", body: JSON.stringify({ body, row_version: 1 }) }); });
  await save({ ...rule, limits: [{ max: 24 }] });
  leave();
  expect(followed).not.toHaveBeenCalled();
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
  await save(rule);
  stop(); window.fetch = original;
  leave();
  expect(followed).toHaveBeenCalledTimes(1);
});

it("asks about a text whose tab is not the one on show", async () => {
  open(<div hidden><Form /></div>);
  fireEvent.input(screen.getByLabelText("Nội dung"), { target: { value: "Thông báo còn soạn dở" } });
  leave();
  expect(followed).not.toHaveBeenCalled();
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
});

it("asks for a screen that leaves by itself, and only once for a step back past two guards", async () => {
  open(<Form own />);
  write();
  const go = vi.fn();
  void leaveBy(go);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(go).not.toHaveBeenCalled();
  const back = vi.spyOn(window.history, "back").mockImplementation(() => { moveTo("/schedule"); window.dispatchEvent(new PopStateEvent("popstate")); });
  moveTo("/schedule");
  act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
  expect(window.location.pathname).toBe("/privacy"); // put back until answered
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rời trang" }));
  await waitFor(() => expect(back).toHaveBeenCalledOnce());
  await act(async () => { await Promise.resolve(); });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(window.location.pathname).toBe("/schedule");
  await settled();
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

it("asks at a reload about every typed paragraph but one the browser stores: the tab's own memory ends there", () => {
  const reload = () => { const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented; };
  open(<Form data-keeps-text />);
  expect(reload()).toBe(false);
  write();
  expect(reload()).toBe(true);
  cleanup();
  open(<Form data-keeps-text="reload" />);
  write();
  expect(reload()).toBe(false);
  cleanup(); here = "/chat";
  open(<Form />);
  write();
  expect(reload()).toBe(true);
});

it("puts back the page the words stand on, not the one where something was typed first", async () => {
  here = "/chat"; window.history.replaceState(null, "", "/chat");
  const { rerender } = open(<Form data-keeps-text />);
  write("Câu hỏi còn gõ dở"); // the chat keeps it: no question on the way out
  window.history.pushState(null, "", "/privacy"); here = "/privacy";
  rerender(<ConfirmProvider><TypedTextGuard /><Menu /><section><Form key="privacy" /></section></ConfirmProvider>);
  write();
  for (const back of ["/chat", "/schedule"]) {
    moveTo(back);
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(window.location.pathname).toBe("/privacy");
  }
});

it("asks at a reload, and at a sign-out, about a draft that waits on a page that is not on show", async () => {
  const reload = () => { const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented; };
  function Service({ saved }: { saved: string }) {
    const [text, setText] = useActorRouteState("sv1", "form", "");
    useUnsentDraft("sv1", "form", !!text && text !== saved);
    return <textarea aria-label="Nội dung" data-keeps-text value={text} onChange={event => setText(event.target.value)} />;
  }
  const page = (shown: React.ReactNode) => <ChatDraftSessionProvider><ConfirmProvider><TypedTextGuard /><Menu />{shown}</ConfirmProvider></ChatDraftSessionProvider>;
  const { rerender } = render(page(<Service saved="" />));
  write();
  rerender(page(<p>Lịch học</p>));
  leave();
  expect(followed).toHaveBeenCalledOnce(); // within the site it is kept
  expect(reload()).toBe(true);
  const go = vi.fn();
  void leaveBy(go, "unload");
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(go).not.toHaveBeenCalled();
  rerender(page(<Service saved="Em xin bản sao dữ liệu của mình" />));
  expect(reload()).toBe(false); // it was saved
});

it.each([["Buổi này kiểm tra giữa kỳ"], ["kiểm tra giữa kỳ"]])("still asks about the other request whose reason has the same words: %s", async second => {
  const original = window.fetch;
  window.fetch = vi.fn(async () => new Response("{}", { status: 200 })) as typeof fetch;
  const stop = installMutationObserver(() => {});
  open(<ul><li><Form aria-label="Lý do A" /><button>Gửi A</button></li><li><Form aria-label="Lý do B" /><button>Gửi B</button></li></ul>);
  const say = (box: string, value: string) => fireEvent.input(screen.getByLabelText(box), { target: { value } });
  const send = async (button: string, reason: string) => { fireEvent.click(screen.getByRole("button", { name: button })); await act(async () => { await window.fetch("/v1/privacy/requests", { method: "POST", body: JSON.stringify({ reason }) }); }); };
  say("Lý do A", "Buổi này kiểm tra giữa kỳ"); say("Lý do B", second);
  await send("Gửi A", "Buổi này kiểm tra giữa kỳ");
  leave();
  expect(followed).not.toHaveBeenCalled();
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Ở lại" }));
  await send("Gửi B", second);
  leave();
  expect(followed).toHaveBeenCalledOnce();
  stop(); window.fetch = original;
});

it("asks before another item of the same page takes the place of a box that page keeps only for this one", async () => {
  here = "/knowledge/sources";
  open(<div data-ask="switch"><Form /></div>);
  write(); leave();
  expect(followed).toHaveBeenCalledOnce(); // it is still there on return
  const go = vi.fn();
  void leaveBy(go, "switch");
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rời trang" }));
  await waitFor(() => expect(go).toHaveBeenCalledOnce());
  await new Promise(resolve => window.setTimeout(resolve, 1100));
});

it("asks on the way back to the tab where words were typed that have been let go of", async () => {
  const { rerender } = open(<Form key="leave" />);
  const page = (form: React.ReactNode) => rerender(<ConfirmProvider><TypedTextGuard /><Menu />{form}</ConfirmProvider>);
  write();
  window.history.pushState(null, "", "/privacy?tab=marks"); // "Rời trang" to another tab of the page
  page(<Form key="marks" />);
  write("Đề nghị sửa điểm");
  moveTo("/privacy"); window.dispatchEvent(new PopStateEvent("popstate"));
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(window.location.search).toBe("?tab=marks");
});

it("still asks when the part that holds the words was drawn anew with them, and at a reload also while it is not on show", async () => {
  function Reasons() {
    const [shown, setShown] = useState(true), [text, setText] = useActorRouteState("sv", "reason", "");
    return <><button onClick={() => setShown(now => !now)}>Lọc</button>{shown && <textarea aria-label="Nội dung" value={text} onChange={event => setText(event.target.value)} />}</>;
  }
  render(<ConfirmProvider><ChatDraftSessionProvider><TypedTextGuard /><Menu /><Reasons /></ChatDraftSessionProvider></ConfirmProvider>);
  const reload = () => { const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented; };
  write();
  fireEvent.click(screen.getByRole("button", { name: "Lọc" }));
  expect(reload()).toBe(true);
  leave(); expect(followed).toHaveBeenCalledOnce(); // the page has the words; they come back with the box
  fireEvent.click(screen.getByRole("button", { name: "Lọc" }));
  expect(reload()).toBe(true);
  leave();
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(followed).toHaveBeenCalledOnce();
});

it("asks only about the words in the part that will be replaced", async () => {
  open(<><section data-testid="above"><Form /></section><section data-testid="below"><button>Mở lớp</button></section></>);
  write();
  const go = vi.fn();
  void leaveBy(go, "leave", screen.getByTestId("below"));
  expect(go).toHaveBeenCalledOnce();
  void leaveBy(go, "leave", screen.getByTestId("above"));
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(go).toHaveBeenCalledOnce();
});

it("asks about a line that takes a sentence as well, but not about a short one, a search or what signs a person in", () => {
  const Line = (box: React.InputHTMLAttributes<HTMLInputElement>) => <input aria-label="Nội dung" defaultValue="" {...box} />;
  for (const box of [{ maxLength: 40 }, {}, { maxLength: 2000, name: "q" }, { maxLength: 200, type: "search" }, { maxLength: 200, autoComplete: "new-password" }]) {
    const { unmount } = open(<Line {...box} />);
    followed.mockReset(); write(); leave(); expect(followed).toHaveBeenCalledOnce(); unmount();
  }
  open(<Line maxLength={300} />);
  followed.mockReset(); write("Người đang xử lý nghỉ phép"); leave();
  expect(followed).not.toHaveBeenCalled();
});
