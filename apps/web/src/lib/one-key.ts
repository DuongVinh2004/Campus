import { ApiClientError } from "./api/client";
import { say } from "./api/page-language";
import { newIdempotencyKey } from "./training-api";

const waiting = new Map<string, string>(); // what was sent and never answered, with the key it went under

/**
 * Sends something that makes a new record. When no answer comes, nobody knows whether it was made: sending the same thing again goes
 * under the same key, and the server gives back the record of the first time instead of making a second one.
 */
export async function underOneKey<T>(what: unknown[], send: (key: string) => Promise<T>): Promise<T> {
  const stamp = JSON.stringify(what), key = waiting.get(stamp) ?? newIdempotencyKey();
  try {
    const answer = await send(key);
    waiting.delete(stamp);
    return answer;
  } catch (error) {
    const status = Number((error as { status?: unknown } | null)?.status ?? 0);
    if (status >= 400 && status < 500) waiting.delete(stamp); else waiting.set(stamp, key);
    throw error;
  }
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
