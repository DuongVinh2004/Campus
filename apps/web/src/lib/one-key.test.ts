import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { scheduleApi, staffApi, ticketsApi } from "./campus-ops-api";
import { installMutationObserver } from "./mutation-feedback";
import { LearningGateway } from "./data/api/learning-gateway";
import { takeAway, underOneKey, useSaveOver } from "./one-key";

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

  it("keeps the key of an unanswered sending when the next one is turned away at the door", async () => {
    const [lost, limited, signedOut, found, next] = await keysOf([failure(0), failure(429), failure(401), "ok", "ok"], Array(5).fill("e"));
    expect(new Set([lost, limited, signedOut, found]).size).toBe(1);
    expect(next).not.toBe(found);
  });

  it("lets go of a key the server knows for something else", async () => {
    const [lost, reused, next] = await keysOf([failure(0), Object.assign(failure(409), { code: "IDEMPOTENCY_KEY_REUSED" }), "ok"], ["f", "f", "f"]);
    expect(reused).toBe(lost);
    expect(next).not.toBe(lost);
  });

  it("gives back what the server answered", async () => {
    await expect(underOneKey(["d"], vi.fn(async () => 7))).resolves.toBe(7);
  });
});

describe("writes that make something new", () => {
  const original = window.fetch;
  let stop = () => {};
  afterEach(() => { stop(); window.fetch = original; });
  const event = { title: "Họp nhóm", starts_at: "2026-12-28T08:00:00+07:00", ends_at: "2026-12-28T09:00:00+07:00" };
  /** The keys the writes went out with, when these are the answers. */
  const keysSent = async (answers: ("lost" | "ok")[], send: () => Promise<unknown>) => {
    const keys: (string | null)[] = [];
    window.fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      keys.push(new Headers(init?.headers).get("Idempotency-Key"));
      if (answers[keys.length - 1] === "lost") throw new TypeError("Failed to fetch");
      return new Response("{}", { headers: { "content-type": "application/json" } });
    }) as typeof fetch;
    stop = installMutationObserver(() => {});
    for (const _ of answers) await send().catch(() => undefined);
    return keys;
  };

  it.each<[string, () => Promise<unknown>]>([
    ["a reply of the student", () => ticketsApi.reply("t1", "Em cảm ơn.")],
    ["a reply of the officer", () => staffApi.reply("t1", "Đã nhận được.")],
    ["one's own event", () => scheduleApi.create(event)],
  ])("sends %s again under the same key, and the same words on purpose under a new one", async (_name, send) => {
    const [lost, found, onPurpose] = await keysSent(["lost", "ok", "ok"], send);
    expect(lost).toBeTruthy();
    expect(found).toBe(lost);
    expect(onPurpose).not.toBe(lost);
  });

  it("takes a new key once something was deleted: what is written again is meant to be there", async () => {
    let n = 0;
    const keys = await keysSent(["lost", "ok", "ok"], () => (n++ === 1 ? scheduleApi.remove("e1") : scheduleApi.create(event)));
    expect(keys[2]).toBeTruthy();
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("keeps the key of something of another kind", async () => {
    let n = 0;
    const [lost, , again] = await keysSent(["lost", "ok", "ok"], () => (n++ === 1 ? staffApi.archiveTemplate("m1") : staffApi.note("t1", "Đã gọi điện.")));
    expect(again).toBe(lost);
  });

  it("knows a note that was put away from a question that was not, on a lecture", async () => {
    const lecture = new LearningGateway(undefined, "sv1"); let n = 0;
    const away = () => lecture.write("/me/annotations/a1", { status: "ARCHIVED", revision: 1 }, "PATCH");
    const note = await keysSent(["lost", "ok", "ok"], () => (n++ === 1 ? away() : lecture.write("/me/annotations", { body: "x" })));
    expect(note[2]).not.toBe(note[0]);
    stop(); n = 0;
    const question = await keysSent(["lost", "ok", "ok"], () => (n++ === 1 ? away() : lecture.write("/versions/v1/questions", { body: "x" })));
    expect(question[2]).toBe(question[0]);
  });
});

describe("saving over a save that was never answered", () => {
  const saver = () => renderHook(() => useSaveOver<number>()).result.current;

  it("sends the first one again and goes on from the version it answers with", async () => {
    const save = saver(), sent: string[] = [];
    const over = (words: string, answer: () => number) => save("d1", words, async before => { sent.push(`${words} over ${before ?? 1}`); return answer(); });
    let arrived = false;
    await over("one", () => { if (arrived) return 2; arrived = true; throw failure(0); }).catch(() => undefined);
    await expect(over("one and two", () => 3)).resolves.toBe(3);
    expect(sent).toEqual(["one over 1", "one over 1", "one and two over 2"]);
  });

  it("sends the same words once more only, and keeps them apart from another thing", async () => {
    const save = saver(), send = vi.fn(async (_before?: number) => 2);
    send.mockRejectedValueOnce(failure(0));
    await save("d1", "one", send).catch(() => undefined);
    await save("d2", "other", async before => { expect(before).toBeUndefined(); return 1; });
    await expect(save("d1", "one", send)).resolves.toBe(2);
    expect(send).toHaveBeenCalledTimes(2);
  });

  it("goes on with the new words when the first ones are refused, and waits when nobody can tell", async () => {
    const save = saver(), first = vi.fn<(before?: number) => Promise<number>>();
    first.mockRejectedValueOnce(failure(0)).mockRejectedValueOnce(failure(429)).mockRejectedValueOnce(failure(422));
    await save("d1", "one", first).catch(() => undefined);
    const second = vi.fn(async (_before?: number) => 5);
    await expect(save("d1", "two", second)).rejects.toMatchObject({ status: 429 });
    expect(second).not.toHaveBeenCalled();
    await expect(save("d1", "two", second)).resolves.toBe(5);
    expect(second).toHaveBeenCalledWith(undefined);
  });
});

describe("taking something away", () => {
  it("counts what is not there any more as done, and nothing else", async () => {
    await expect(takeAway("draft", "a", () => Promise.reject(failure(404)))).resolves.toBeUndefined();
    await expect(takeAway("draft", "a", () => Promise.reject(failure(409)))).rejects.toMatchObject({ status: 409 });
    await expect(takeAway("draft", "a", () => Promise.reject(failure(403)))).rejects.toMatchObject({ status: 403 });
  });

  it("looks at what stays with another state only after an answer that never came", async () => {
    const look = vi.fn(async () => "cancelled"), refuse = () => Promise.reject(failure(409));
    await expect(takeAway("case", "b", refuse, look)).rejects.toMatchObject({ status: 409 });   // closed by somebody else
    expect(look).not.toHaveBeenCalled();
    await takeAway("case", "b", () => Promise.reject(failure(0)), look).catch(() => undefined);
    await expect(takeAway("case", "b", refuse, look)).resolves.toBe("cancelled");
    await expect(takeAway("case", "b", refuse, look)).rejects.toMatchObject({ status: 409 });
  });
});
