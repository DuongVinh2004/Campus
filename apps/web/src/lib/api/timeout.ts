import { say } from "./page-language";

/** How long a request may go unanswered before the page says so. Without it a stalled connection left "đang gửi" on
 *  screen until the proxy gave up after two minutes. */
export const ANSWER_WITHIN_MS = 30_000;
/** The few calls that wait for a language model, build something, or send a file and wait for its scan. */
export const SLOW_ANSWER_WITHIN_MS = 110_000;
const SLOW = /\/(files|agent-brief|build|document-assistant|service-assistant|resolve-preview|publish-preview)$|:(from-text|publish-confirm)$|^\/v1\/training\/.*:(confirm|publish|finalize|import)$/;

export function answerWithin(path: string): AbortSignal | undefined {
  const limit = SLOW.test(path.split("?")[0]) ? SLOW_ANSWER_WITHIN_MS : ANSWER_WITHIN_MS;
  return typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(limit) : undefined;
}

export const isTimeout = (error: unknown) => (error as { name?: string } | null)?.name === "TimeoutError";

export const noConnection = () => say("Chưa kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại.", "Cannot reach the server. Check your connection and try again.");

/** A read changed nothing, so asking again is safe; after a write nobody knows yet whether it went through. */
export function unanswered(method: string): string {
  return method === "GET"
    ? say("Máy chủ chưa trả lời. Hãy thử lại sau ít phút.", "The server has not answered. Please try again in a few minutes.")
    : say("Máy chủ chưa trả lời nên chưa rõ đã ghi hay chưa. Hãy tải lại trang để xem trước khi làm lại.",
      "The server has not answered, so it is not known whether this was saved. Reload the page to check before trying again.");
}
