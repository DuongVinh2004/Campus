import { describe, expect, it, vi } from "vitest";
import { underOneKey } from "./one-key";

const failure = (status?: number) => Object.assign(new Error("x"), status === undefined ? {} : { status });
const keysOf = async (answers: (Error | "ok")[], whats: string[]) => {
  const keys: string[] = [];
  for (const [i, answer] of answers.entries()) await underOneKey([whats[i]], async key => { keys.push(key); if (answer !== "ok") throw answer; }).catch(() => undefined);
  return keys;
};

describe("one key for one sending", () => {
  it("sends the same thing again under the same key while no answer has come", async () => {
    const [first, again, server, after] = await keysOf([failure(0), failure(), failure(503), "ok"], ["a", "a", "a", "a"]);
    expect(new Set([first, again, server, after]).size).toBe(1);
  });

  it("takes a new key once there was an answer, and for anything else that is sent", async () => {
    const [lost, other, found, next, refused, corrected] = await keysOf([failure(0), "ok", "ok", "ok", failure(422), "ok"], ["b", "c", "b", "b", "b", "b"]);
    expect(found).toBe(lost);
    expect(new Set([lost, other, next, refused, corrected]).size).toBe(5);
  });

  it("gives back what the server answered", async () => {
    await expect(underOneKey(["d"], vi.fn(async () => 7))).resolves.toBe(7);
  });
});
