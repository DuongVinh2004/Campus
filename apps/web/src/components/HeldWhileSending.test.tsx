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
