import React from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { installMutationObserver } from "@/lib/mutation-feedback";
import { HeldWhileSending } from "./HeldWhileSending";

const original = window.fetch;
let answer: (status?: number) => Promise<void>, stop = () => {};
beforeEach(() => {
  vi.useFakeTimers();
  window.fetch = vi.fn(() => new Promise<Response>(done => { answer = status => act(async () => { done(new Response("{}", { status })); await vi.advanceTimersByTimeAsync(200); }); })) as typeof fetch;
  stop = installMutationObserver(() => {});
});
afterEach(() => { cleanup(); stop(); window.fetch = original; vi.useRealTimers(); });

const send = (url: string, body: unknown) => void window.fetch(url, { method: "POST", body: JSON.stringify(body) });
const page = (url: string, body: unknown) => render(<><HeldWhileSending />
  <form onSubmit={event => { event.preventDefault(); send(url, body); }}><textarea aria-label="trong" /><input aria-label="ngày" /><button type="submit">Gửi</button></form>
  <textarea aria-label="ngoài" /><button type="button" onClick={() => send(url, body)}>Lưu</button></>);
const box = (name: string) => screen.getByLabelText(name) as HTMLTextAreaElement;
const type = (name: string, value: string) => fireEvent.input(box(name), { target: { value } });

it("holds the form that is being sent until it is answered, whether it went through or not", async () => {
  page("/v1/staff/tickets/t1/note", { body: "Đã gọi" });
  for (const status of [200, 409]) {
    type("trong", "Đã gọi điện"); type("ngoài", "Chuyện khác");
    fireEvent.click(screen.getByText("Gửi"));
    expect([box("trong").readOnly, box("ngày").readOnly, box("ngoài").readOnly]).toEqual([true, true, false]);
    await answer(status);
    expect(box("trong").readOnly || box("trong").hasAttribute("data-held")).toBe(false);
  }
});

it("holds a box outside a form when its words are the ones that go out", async () => {
  page("/v1/staff/tickets/t1/note", { body: "Đã gọi điện" });
  type("ngoài", "Đã gọi điện"); type("trong", "Chuyện khác");
  fireEvent.click(screen.getByText("Lưu"));
  expect([box("trong").readOnly, box("ngoài").readOnly]).toEqual([false, true]);
  await answer(200);
  expect(box("ngoài").readOnly).toBe(false);
});

it("holds nothing for a question to the assistant, or a draft kept while one types", async () => {
  page("/v1/chat/stream", { message: "Đã gọi điện" });
  type("trong", "Đã gọi điện");
  fireEvent.click(screen.getByText("Gửi"));
  expect(box("trong").readOnly).toBe(false);
  await answer(200);
  type("trong", "Đã gọi điện cho");
  send("/v1/student-preparations/save", { body: "Đã gọi điện cho" });
  expect(box("trong").readOnly).toBe(false);
  await answer(200);
});

it("holds the choices of the form too, a list the phone opens by itself, and a line added meanwhile", async () => {
  const body = { note: "Đã gọi điện" };
  const view = (more: boolean) => <><HeldWhileSending /><form onSubmit={event => { event.preventDefault(); send("/v1/exam-lists/previews/p1:confirm", body); }}>
    <input type="checkbox" aria-label="vắng" /><input type="radio" name="r" aria-label="muộn" /><select aria-label="phòng" defaultValue="a"><option value="a">A</option><option value="b">B</option></select>
    {more && <input aria-label="dòng mới" />}<button type="submit">Gửi</button></form><input type="checkbox" aria-label="nơi khác" /></>;
  const { rerender } = render(view(false));
  const ticked = (name: string) => (screen.getByLabelText(name) as HTMLInputElement).checked, list = () => screen.getByLabelText("phòng") as HTMLSelectElement;
  fireEvent.click(screen.getByText("Gửi"));
  for (const name of ["vắng", "muộn", "nơi khác"]) fireEvent.click(screen.getByLabelText(name));
  expect([ticked("vắng"), ticked("muộn"), ticked("nơi khác")]).toEqual([false, false, true]);
  expect(fireEvent.mouseDown(list())).toBe(false);
  fireEvent.change(list(), { target: { value: "b" } });
  expect(list().value).toBe("a");
  rerender(view(true));
  act(() => screen.getByLabelText("dòng mới").focus());
  expect(box("dòng mới").readOnly).toBe(true);
  await answer(200);
  fireEvent.click(screen.getByLabelText("vắng")); fireEvent.change(list(), { target: { value: "b" } });
  expect([ticked("vắng"), list().value, box("dòng mới").readOnly]).toEqual([true, "b", false]);
});

it("holds all of a part that is saved as one, also the boxes that are still empty and through its question", async () => {
  render(<><HeldWhileSending /><section data-one-save><textarea aria-label="nội dung" /><input aria-label="giờ" /><button type="button" onClick={() => send("/v1/announcements/a1/publish-preview", {})}>Gửi</button></section>
    <div role="dialog"><button type="button" onClick={() => send("/v1/announcements/a1/publish-confirm", {})}>Đồng ý</button></div><input aria-label="tìm" /></>);
  for (const step of ["Gửi", "Đồng ý"]) {
    fireEvent.click(screen.getByText(step));
    expect([box("nội dung").readOnly, box("giờ").readOnly, box("tìm").readOnly]).toEqual([true, true, false]);
    await answer(200);
    expect(box("giờ").readOnly).toBe(false);
  }
});

it("leaves a box shut that the page itself has shut meanwhile, and opens it when the page does", async () => {
  const view = (locked: boolean) => <><HeldWhileSending /><form onSubmit={event => { event.preventDefault(); send("/v1/learning/exit-tickets/t1/attempts", {}); }}><textarea aria-label="câu trả lời" readOnly={locked} /><button type="submit">Nộp</button></form></>;
  const { rerender } = render(view(false));
  fireEvent.click(screen.getByText("Nộp"));
  rerender(view(true));
  await answer(503);
  expect([box("câu trả lời").readOnly, box("câu trả lời").hasAttribute("data-held")]).toEqual([true, false]);
  rerender(view(false));
  expect(box("câu trả lời").readOnly).toBe(false);
});

it("holds nothing while the page only looks something up, and leaves the keys that change nothing alone", async () => {
  page("/v1/announcements:audience-preview", { body: "Đã gọi" });
  type("trong", "Đã gọi"); fireEvent.click(screen.getByText("Gửi"));
  expect(box("trong").readOnly).toBe(false);
  await answer();
  cleanup();
  render(<><HeldWhileSending /><form onSubmit={event => { event.preventDefault(); send("/v1/exam-lists/previews/p1:confirm", {}); }}>
    <select aria-label="danh sách"><option>một</option><option>hai</option></select><input type="checkbox" aria-label="dấu" /><button type="submit">Gửi</button></form></>);
  fireEvent.click(screen.getByText("Gửi"));
  const passes = (name: string, init: object) => fireEvent.keyDown(screen.getByLabelText(name), init); // false: it was stopped
  expect(["F5", "Tab", "Escape", "Shift"].map(key => passes("danh sách", { key }))).toEqual([true, true, true, true]);
  expect(passes("danh sách", { key: "f", ctrlKey: true })).toBe(true);
  expect(["ArrowDown", "h", " ", "PageDown"].map(key => passes("danh sách", { key }))).toEqual([false, false, false, false]);
  expect([" ", "PageDown", "h"].map(key => passes("dấu", { key }))).toEqual([false, true, true]);
  await answer();
  expect(passes("danh sách", { key: "ArrowDown" })).toBe(true);
});

it("holds every step of one save, also when the person clicks or types elsewhere between two of them", async () => {
  const ask = () => send("/v1/training/terms/t1/sections", { note: "Đã gọi" }), yes = () => send("/v1/exam-lists/previews/p1:confirm", {});
  render(<><HeldWhileSending /><h1>Trang</h1><textarea aria-label="nơi khác" />
    <form onSubmit={event => { event.preventDefault(); ask(); }}><textarea aria-label="trong" /><input type="checkbox" aria-label="dấu" /><button type="submit">Lưu</button></form>
    <div role="dialog"><button type="button" onClick={yes}>Đồng ý</button></div></>);
  const shut = () => [box("trong").readOnly, !fireEvent.click(screen.getByLabelText("dấu"))];
  for (const between of [() => fireEvent.click(screen.getByText("Trang")), () => type("nơi khác", "Chuyện khác"), () => fireEvent.click(screen.getByLabelText("trong"))]) {
    fireEvent.click(screen.getByText("Lưu"));
    expect(shut()).toEqual([true, true]);
    between();
    await answer();
    expect(shut()).toEqual([false, false]);
    fireEvent.click(screen.getByText("Đồng ý"));
    expect(shut()).toEqual([true, true]);
    expect(box("nơi khác").readOnly).toBe(false);
    await answer();
  }
});

it("goes on holding the form for a second step that follows by itself, and not for something else done later", async () => {
  render(<><HeldWhileSending /><h1>Trang</h1><button type="button" onClick={() => send("/v1/staff/tickets/t1/note", { body: "Khác" })}>Việc khác</button>
    <form onSubmit={event => { event.preventDefault(); void window.fetch("/v1/announcements/drafts", { method: "POST", body: "{}" }).then(() => send("/v1/announcements/a1:publish-preview", {})); }}><textarea aria-label="trong" /><button type="submit">Gửi đi</button></form></>);
  fireEvent.click(screen.getByText("Gửi đi")); fireEvent.click(screen.getByText("Trang"));
  await answer();
  expect(box("trong").readOnly).toBe(true);
  await answer();
  expect(box("trong").readOnly).toBe(false);
  fireEvent.click(screen.getByText("Việc khác"));
  expect(box("trong").readOnly).toBe(false);
  await answer();
});

it("holds what was checked while it is confirmed, whatever was started between, and nothing of what was started before", async () => {
  const reply = (body: unknown) => act(async () => { replies.shift()!(Response.json(body)); await vi.advanceTimersByTimeAsync(200); }), replies: ((response: Response) => void)[] = [];
  stop(); window.fetch = vi.fn(() => new Promise<Response>(done => { replies.push(done); })) as typeof fetch; stop = installMutationObserver(() => {});
  render(<><HeldWhileSending /><button type="button">Trang khác</button>
    <section data-one-save><textarea aria-label="nháp" /><button type="button" onClick={() => send("/v1/announcements/drafts", { title: "Nháp" })}>Lưu nháp</button></section>
    <form onSubmit={event => { event.preventDefault(); send("/v1/training/terms/t1/sections", { note: "Lớp" }); }}><textarea aria-label="lớp" /><button type="submit">Mở lớp</button></form>
    <div role="dialog"><section data-one-save><input type="checkbox" aria-label="quan trọng" /><button type="button" onClick={() => send("/v1/announcements/a1:revision-preview", { body: "Sửa" })}>Lưu bản sửa</button></section>
      <button type="button" onClick={() => send("/v1/training/previews/p7:confirm", {})}>Đồng ý</button></div></>);
  const shut = () => [box("nháp").readOnly, box("lớp").readOnly, !fireEvent.click(screen.getByLabelText("quan trọng"))];
  // The draft is still on its way when a dialog of something else is opened and sent.
  fireEvent.click(screen.getByText("Lưu nháp")); fireEvent.click(screen.getByText("Trang khác")); fireEvent.click(screen.getByText("Lưu bản sửa"));
  expect(shut()).toEqual([true, false, true]);
  await reply({});
  expect(shut()).toEqual([false, false, true]);
  await reply({});
  // Another button was pressed while the class was checked; the confirmation is still for the class.
  fireEvent.click(screen.getByText("Mở lớp")); fireEvent.click(screen.getByText("Trang khác"));
  await reply({ preview_id: "p7" });
  expect(shut()).toEqual([false, false, false]);
  fireEvent.click(screen.getByText("Đồng ý"));
  expect(shut()).toEqual([false, true, false]);
  await reply({});
  expect(shut()).toEqual([false, false, false]);
});

it("does not take a short text for a part of other words that go out", async () => {
  page("/v1/me", { phone: "0901 234 511", address: "Số 12 phố Thử" });
  for (const [text, held] of [["1", false], ["0901 234 51", false], ["phố Thử", true]] as const) {
    type("ngoài", text);
    fireEvent.click(screen.getByText("Lưu"));
    expect([text, box("ngoài").readOnly]).toEqual([text, held]);
    await answer();
  }
});
