import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { ConfirmProvider } from "@/components/shared/ConfirmProvider";
import { TrainingApiError, type WriteAction } from "@/lib/training-api";
import { useLoad, useTrainingWrite } from "./shared";

afterEach(cleanup);
const lost = () => new TrainingApiError({ type: "", title: "", status: 0, detail: "Mất mạng", code: "NETWORK_ERROR" });
const refused = () => new TrainingApiError({ type: "", title: "", status: 409, detail: "Đợt này đang mở.", code: "ROUND_ALREADY_OPEN" });

function Button({ confirm, onDone }: { confirm: WriteAction<{ id: string }>["confirm"]; onDone: (result: unknown) => void }) {
  const write = useTrainingWrite();
  const action = { method: "POST", path: "/x", body: {}, preview: async () => ({ preview_id: "pv", can_confirm: true, findings: [], effects: [] }), confirm } as WriteAction<{ id: string }>;
  return <><button onClick={() => void write.run(action, { title: "Ghi?", confirmLabel: "Đồng ý" }).then(onDone)}>Ghi</button><p data-testid="error">{write.error}</p></>;
}
const press = async (confirm: WriteAction<{ id: string }>["confirm"]) => {
  const done = vi.fn();
  render(<ConfirmProvider><Button confirm={confirm} onDone={done} /></ConfirmProvider>);
  fireEvent.click(screen.getByText("Ghi"));
  fireEvent.click(await screen.findByRole("button", { name: "Đồng ý" }));
  await waitFor(() => expect(done).toHaveBeenCalled());
  return done.mock.calls[0][0];
};

it("asks again with the same key when the answer is lost, so the work is not done twice", async () => {
  const confirm = vi.fn().mockRejectedValueOnce(lost()).mockResolvedValueOnce({ id: "r1" });
  expect(await press(confirm)).toEqual({ id: "r1" });
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(confirm.mock.calls[1]).toEqual(confirm.mock.calls[0]);
  expect(confirm.mock.calls[0][1]).toBeTruthy();
  expect(screen.getByTestId("error").textContent).toBe("");
});

it("says that the result is not known when both answers are lost", async () => {
  const confirm = vi.fn().mockRejectedValue(lost());
  expect(await press(confirm)).toBeNull();
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(screen.getByTestId("error").textContent).toContain("chưa rõ đã ghi hay chưa");
});

it("does not repeat a refusal", async () => {
  const confirm = vi.fn().mockRejectedValue(refused());
  expect(await press(confirm)).toBeNull();
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(screen.getByTestId("error").textContent).toBe("Đợt này đang mở.");
});

it("takes the rows of the old term away at once, and keeps them while the same term is read again", async () => {
  let answer: (rows: string[]) => void = () => {};
  const load = vi.fn(() => new Promise<string[]>(resolve => { answer = resolve; }));
  const { result, rerender } = renderHook(({ key }) => useLoad(key, load), { initialProps: { key: "term-1" } });
  await act(async () => answer(["đợt kỳ 1"]));
  act(() => result.current.reload());
  expect(result.current).toMatchObject({ data: ["đợt kỳ 1"], loading: true });
  await act(async () => answer(["đợt kỳ 1"]));
  rerender({ key: "term-2" });
  expect(result.current).toMatchObject({ data: null, loading: true });
  await act(async () => answer(["đợt kỳ 2"]));
  expect(result.current.data).toEqual(["đợt kỳ 2"]);
});
