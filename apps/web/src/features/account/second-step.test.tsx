import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { fakeApi, type Routes } from "../training/test-api";
import { SecondStep } from "./SecondStep";

const CODES = ["abcde-fghjk", "mnpqr-stuvw"];
const off = { on: false, since: null, recovery_left: 0, required: false };
const on = { on: true, since: "2026-12-28T03:00:00+00:00", recovery_left: 7, required: false };
const open = (state: object, routes: Routes = {}, props: { forced?: boolean; onDone?: () => void; onTurnedOn?: () => void } = {}) => {
  const api = fakeApi({
    "GET /v1/account/second-step": () => state, "POST /v1/account/second-step:begin": () => ({ secret: "ABCDEFGH", link: "otpauth://totp/x?secret=ABCDEFGH" }),
    "POST /v1/account/second-step:confirm": () => ({ recovery_codes: CODES }), "POST /v1/account/second-step:recovery-codes": () => ({ recovery_codes: CODES }),
    "POST /v1/account/second-step:turn-off": () => ({ on: false }), ...routes });
  render(<SecondStep {...props} />);
  return api;
};
const enter = (label: string, value: string) => { const box = screen.getByLabelText(new RegExp(`^${label}`)); fireEvent.change(box, { target: { value } }); fireEvent.submit(box.closest("form")!); };
beforeEach(() => { vi.stubGlobal("BroadcastChannel", undefined); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("shows the square and the key, confirms with a code, then shows the recovery codes once", async () => {
  const done = vi.fn(), turnedOn = vi.fn();
  const api = open({ ...off, required: true }, {}, { forced: true, onDone: done, onTurnedOn: turnedOn });
  fireEvent.click(await screen.findByRole("button", { name: "Bật xác thực hai bước" }));
  expect(await screen.findByRole("img", { name: /Mã QR/ })).toBeTruthy();
  expect(screen.getByText("ABCD EFGH")).toBeTruthy();
  expect(screen.getByRole("link", { name: /Mở ứng dụng xác thực/ }).getAttribute("href")).toBe("otpauth://totp/x?secret=ABCDEFGH");
  enter("Mã 6 số", "123456");
  const codes = await screen.findByTestId("recovery-codes");
  expect(within(codes).getAllByRole("listitem").map(li => li.textContent)).toEqual(CODES);
  expect(screen.queryByText("ABCD EFGH")).toBeNull();
  expect(turnedOn).toHaveBeenCalledOnce(); // the list of devices next to it is read again
  expect(done).not.toHaveBeenCalled(); // not before the person says they are kept
  fireEvent.click(within(codes).getByRole("button", { name: "Tôi đã lưu" }));
  expect(done).toHaveBeenCalled();
  expect(document.body.textContent).not.toContain(CODES[0]);
  expect(api.writes().map(call => call.body)).toEqual([{ code: "" }, { code: "123456" }]);
});

it("says what is wrong with a code and keeps the square on the page", async () => {
  open(off, { "POST /v1/account/second-step:confirm": () => ({ status: 422, body: { code: "WRONG_CODE", detail: "Mã không đúng." } }) });
  fireEvent.click(await screen.findByRole("button", { name: "Bật xác thực hai bước" }));
  await screen.findByRole("img", { name: /Mã QR/ });
  enter("Mã 6 số", "000000");
  expect((await screen.findByRole("alert")).textContent).toContain("Mã không đúng.");
  expect(screen.getByRole("img", { name: /Mã QR/ })).toBeTruthy();
});

it("asks for a code before changing the phone, making new codes or turning it off", async () => {
  const api = open(on);
  expect(await screen.findByText(/Còn 7 mã dự phòng/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Tạo mã dự phòng mới" }));
  enter("Mã trong ứng dụng đang dùng", "111111");
  fireEvent.click(await screen.findByRole("button", { name: "Tôi đã lưu" }));
  fireEvent.click(await screen.findByRole("button", { name: "Đổi điện thoại" }));
  enter("Mã trong ứng dụng đang dùng", CODES[0]);
  expect(await screen.findByRole("img", { name: /Mã QR/ })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Quay lại" }));
  fireEvent.click(await screen.findByRole("button", { name: "Tắt xác thực hai bước" }));
  enter("Mã trong ứng dụng đang dùng", "222222");
  await waitFor(() => expect(api.writes().map(call => [call.path.split(":")[1], call.body])).toEqual([
    ["recovery-codes", { code: "111111" }], ["begin", { code: CODES[0] }], ["turn-off", { code: "222222" }]]));
});

it("does not offer to turn off what the account has to have", async () => {
  open({ ...on, required: true });
  expect(await screen.findByRole("button", { name: "Đổi điện thoại" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Tắt xác thực hai bước" })).toBeNull();
});
