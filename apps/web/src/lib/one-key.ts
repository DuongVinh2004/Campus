import { useMemo, useRef } from "react";
import { ApiClientError } from "./api/client";
import { say } from "./api/page-language";
import { wordOn } from "./mutation-feedback";
import { newIdempotencyKey } from "./training-api";

const waiting = new Map<string, string>(); // what was sent and never answered, with the key it went under
const gone = new Set<string>(); // what was taken away here since: its kind and its id

/** This thing was taken away. What an unanswered sending had made is not there any more, so the same words are meant to make another. */
export const tookAway = (kind: string, id: string) => { gone.add(`${kind} ${id}`); };

const statusOf = (error: unknown) => Number((error as { status?: unknown } | null)?.status ?? 0);
/** No word on whether it was done: no answer at all, or the server failed on the way. */
const isOpen = (error: unknown) => !(statusOf(error) >= 400 && statusOf(error) < 500);

/**
 * Sends something that makes a new record. When no answer comes, nobody knows whether it was made: sending the same thing again goes
 * under the same key, and the server gives back the record of the first time instead of making a second one.
 */
export async function underOneKey<T>(what: unknown[], send: (key: string) => Promise<T>): Promise<T> {
  const stamp = JSON.stringify(what), lost = waiting.get(stamp), key = lost ?? newIdempotencyKey();
  let answer: T;
  try {
    answer = await send(key);
    waiting.delete(stamp);
  } catch (error) {
    // Turned away now (signed out, too many requests) says nothing about the sending that was never answered.
    if (isOpen(error) || (lost && !/^IDEMPOTENCY/.test(String((error as { code?: unknown }).code)))) waiting.set(stamp, key); else waiting.delete(stamp);
    throw error;
  }
  return lost && gone.has(`${what[0]} ${(answer as { id?: unknown } | null)?.id}`) ? underOneKey(what, send) : answer;
}

const goneUnanswered = new Set<string>(); // what was being taken away when no answer came

/**
 * Takes something away. Not found any more means that it is done, by an earlier try whose answer was lost or in another window. Where the
 * thing stays with another state, `look` reads it again after a lost answer, and gives back the refusal when it is not that state. The
 * toast waits for this: a refusal that means "done" is told as done.
 */
export async function takeAway<T, L = undefined>(kind: string, id: string, send: () => Promise<T>, look?: (refused: unknown) => Promise<L>): Promise<T | L> {
  const stamp = `${kind} ${id}`, lost = goneUnanswered.has(stamp), tell = wordOn(id);
  let answer: T | L;
  try { answer = await send(); } catch (error) {
    if (isOpen(error)) goneUnanswered.add(stamp);
    const done = look ? lost && statusOf(error) === 409 : statusOf(error) === 404;
    try { if (!done) throw error; answer = look ? await look(error) : undefined as L; } catch (refused) { tell(false); throw refused; }
  }
  tell(true);
  goneUnanswered.delete(stamp);
  tookAway(kind, id);
  return answer;
}

/**
 * Saves a thing over the version last seen of it. A save that was never answered may have been done, and the next one would be turned
 * away as if somebody else had changed the thing. So that one is sent again first: the server knows it, and answers with what to go on
 * from. `send` takes that answer, or nothing when there is none.
 */
export function useSaveOver<T>() {
  const unanswered = useRef(new Map<string, { stamp: string; again: () => Promise<T> }>());
  const save = async (id: string, what: unknown, send: (before?: T) => Promise<T>): Promise<T> => {
    const stamp = JSON.stringify(what), lost = unanswered.current.get(id);
    let before: T | undefined;
    if (lost) {
      try { before = await lost.again(); } catch (error) { if (isOpen(error) || [401, 403, 408, 425, 429].includes(statusOf(error))) throw error; }
      unanswered.current.delete(id);
      if (before !== undefined && lost.stamp === stamp) return before;
    }
    const again = () => send(before), known = before;
    try { return await again(); } catch (error) {
      if (isOpen(error)) unanswered.current.set(id, { stamp, again });
      // These words were turned away, the ones before them were not: the next try still goes on from those.
      else if (lost && known !== undefined && statusOf(error) !== 409) unanswered.current.set(id, { stamp: lost.stamp, again: async () => known });
      throw error;
    }
  };
  return useMemo(() => Object.assign(save, { /** A save of this one was never answered: what stands there now is not known. */ waits: (id: string) => unanswered.current.has(id) }), []); // eslint-disable-line react-hooks/exhaustive-deps -- reads the ref only
}

/**
 * Sends a confirmation. The answer can be lost after the server has saved: asking once more with the same key brings that same
 * answer back (or does the work now), while starting again from a new preview would do it a second time. Null when it is still
 * not known whether anything was saved; `tell` then has said so.
 */
export async function confirmOnce<T>(send: (idempotencyKey: string) => Promise<T>, tell: (text: string) => void): Promise<T | null> {
  const key = newIdempotencyKey();
  const unknown = (caught: unknown) => caught instanceof ApiClientError && caught.status === 0;
  try { return await send(key); } catch (caught) {
    if (!unknown(caught)) throw caught;
    tell(say("Mất kết nối. Đang kiểm tra kết quả…", "Connection lost. Checking what happened…"));
    try { return await send(key); } catch (again) {
      if (!unknown(again)) throw again;
      tell(say("Mất kết nối nên chưa rõ đã ghi hay chưa. Hãy tải lại trang để xem trước khi làm lại.",
        "The connection was lost, so it is not known whether this was saved. Reload the page to check before trying again."));
      return null;
    }
  }
}
