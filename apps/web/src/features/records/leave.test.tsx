import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { useUnsaved } from "./shared";

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, "", "/"); });

const followed = vi.fn();
function Typing() {
  useUnsaved(true);
  // Stands for Next's Link, which hears of the click through React.
  return <a href="/classes?id=s1&tab=students" onClick={event => { event.preventDefault(); followed(); }}>Sinh viên</a>;
}
const answer = async (name: string) => fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name }));

it("asks before a link leaves unsaved input, and follows it only on yes", async () => {
  followed.mockReset();
  render(<ConfirmProvider><Typing /></ConfirmProvider>);
  fireEvent.click(screen.getByRole("link", { name: "Sinh viên" }));
  expect(followed).not.toHaveBeenCalled();
  await answer("Ở lại");
  expect(followed).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("link", { name: "Sinh viên" }));
  await answer("Rời trang");
  await waitFor(() => expect(followed).toHaveBeenCalledOnce());
});

it("puts the page back on Back, out of the router's hearing, and goes back only on yes", async () => {
  window.history.replaceState({ __NA: true }, "", "/classes?id=s1&tab=grades");
  const router = vi.fn(), back = vi.spyOn(window.history, "back").mockImplementation(() => {});
  window.addEventListener("popstate", router);
  render(<ConfirmProvider><Typing /></ConfirmProvider>);
  const press = () => { History.prototype.replaceState.call(window.history, null, "", "/classes"); fireEvent.popState(window); };
  press();
  expect(router).not.toHaveBeenCalled();
  expect(window.location.search).toBe("?id=s1&tab=grades");
  await answer("Ở lại");
  expect(back).not.toHaveBeenCalled();
  press();
  await answer("Rời trang");
  await waitFor(() => expect(back).toHaveBeenCalledOnce());
  window.removeEventListener("popstate", router);
});
