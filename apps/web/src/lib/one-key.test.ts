import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { scheduleApi, staffApi, ticketsApi } from "./campus-ops-api";
import { installMutationObserver, type MutationOutcome } from "./mutation-feedback";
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
  const keysSent = async (answers: ("lost" | "ok")[], send: (keys: (string | null)[]) => Promise<unknown>) => {
    const keys: (string | null)[] = [];
    window.fetch = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      keys.push(new Headers(init?.headers).get("Idempotency-Key"));
      if (answers[keys.length - 1] === "lost") throw new TypeError("Failed to fetch");
      return new Response(JSON.stringify({ id: `made ${keys.at(-1)}` }), { headers: { "content-type": "application/json" } });
    }) as typeof fetch;
    stop = installMutationObserver(() => {});
    for (const _ of answers) await send(keys).catch(() => undefined);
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

  it("makes a new one once the one of the lost sending was deleted: what is written again is meant to be there", async () => {
    let n = 0;
    const [lost, , again, anew] = await keysSent(["lost", "ok", "ok", "ok"], keys => (n++ === 1 ? scheduleApi.remove(`made ${keys[0]}`) : n > 3 ? Promise.resolve() : scheduleApi.create(event)));
    expect(again).toBe(lost); // the server still knows the first one, and it is the one that was deleted
    expect(anew).toBeTruthy();
    expect(anew).not.toBe(lost);
  });

  it("keeps the key when something else was deleted, of the same kind or another", async () => {
    let n = 0;
    const [lost, , again, after] = await keysSent(["lost", "ok", "ok", "ok"], () => (n++ === 1 ? scheduleApi.remove("another") : scheduleApi.create(event)));
    expect(again).toBe(lost);
    expect(after).not.toBe(lost);
    stop(); n = 0;
    const [note, , found] = await keysSent(["lost", "ok", "ok"], () => (n++ === 1 ? staffApi.archiveTemplate("m1") : staffApi.note("t1", "Đã gọi điện.")));
    expect(found).toBe(note);
  });

  it("does the same on a lecture, where things are put away by a write", async () => {
    const lecture = new LearningGateway(undefined, "sv1"); let n = 0;
    const [lost, , again, anew] = await keysSent(["lost", "ok", "ok", "ok"], keys => (n++ === 1 ? lecture.write(`/me/annotations/made ${keys[0]}`, { status: "ARCHIVED", revision: 1 }, "PATCH")
      : n > 3 ? Promise.resolve() : lecture.write("/me/annotations", { body: "x" })));
    expect(again).toBe(lost);
    expect(anew).not.toBe(lost);
  });
});

describe("what is said when something is taken away", () => {
  const original = window.fetch;
  let stop = () => {};
  afterEach(() => { stop(); window.fetch = original; });
  const told = async (answers: (number | "lost")[], look?: () => Promise<string>) => {
    const said: MutationOutcome[] = [];
    window.fetch = vi.fn(async () => {
      const answer = answers.shift()!;
      if (answer === "lost") throw new TypeError("Failed to fetch");
      return new Response(JSON.stringify({ detail: "Hồ sơ đã đóng, không hủy được." }), { status: answer });
    }) as typeof fetch;
    stop = installMutationObserver(outcome => said.push(outcome));
    const send = async () => { const answer = await window.fetch("/v1/tickets/c 1/cancel".replace(" ", "%20"), { method: "POST" }); if (!answer.ok) throw failure(answer.status); return "ok"; };
    for (const _ of [...answers]) await takeAway("case", "c 1", send, look).catch(() => undefined);
    await new Promise(done => setTimeout(done, 0));
    return said.map(outcome => `${outcome.kind}: ${outcome.message}`);
  };

  it("tells a refusal that means done as done, and a real one in the words of the server", async () => {
    const [lost, done] = await told(["lost", 409], async () => "CANCELLED");
    expect(lost).toMatch(/^error: /);
    expect(done).toBe("success: Đã hủy hồ sơ.");
    expect(await told([409], async () => "CANCELLED")).toEqual(["error: Hồ sơ đã đóng, không hủy được."]);
    expect((await told(["lost", 409], async () => { throw failure(409); }))[1]).toBe("error: Hồ sơ đã đóng, không hủy được.");
    expect(await told([200])).toEqual(["success: Đã hủy hồ sơ."]);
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

  it("still goes on from the first ones when the new words are turned away, and knows whether one was never answered", async () => {
    const save = saver(), first = vi.fn<(before?: number) => Promise<number>>().mockRejectedValueOnce(failure(0)).mockResolvedValue(2);
    expect(save.waits("d1")).toBe(false);
    await save("d1", "one", first).catch(() => undefined);
    expect(save.waits("d1")).toBe(true);
    await expect(save("d1", "not a date", () => Promise.reject(failure(422)))).rejects.toMatchObject({ status: 422 });
    const right = vi.fn(async (before?: number) => (before ?? 0) + 1);
    await expect(save("d1", "a date", right)).resolves.toBe(3);
    expect(right).toHaveBeenCalledTimes(1);
    expect(save.waits("d1")).toBe(false);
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
