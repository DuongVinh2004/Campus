import { CAMPUS_API_BASE_URL } from "@/lib/api/base-url";

/** How long to wait before asking again. One lost answer must not turn a member into a visitor. */
const PAUSES_MS = [600, 2000];
const again = (response: Response) => response.status >= 500 || response.status === 408;
const pause = (ms: number, signal?: AbortSignal) => new Promise<void>((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal?.addEventListener("abort", () => { clearTimeout(timer); reject(signal.reason); }, { once: true });
});

/**
 * Who is signed in, asked up to three times while the server or the network does not answer. Only 200 and 401 are answers:
 * any other status, and a throw, mean "not known", which is neither a visitor nor somebody without the right.
 */
export async function askWhoAmI({ signal, first }: { signal?: AbortSignal; first?: Promise<Response> | null } = {}): Promise<Response> {
  for (let turn = 0; ; turn++) {
    const last = turn >= PAUSES_MS.length;
    try {
      const response = await (turn === 0 && first || fetch(`${CAMPUS_API_BASE_URL}/v1/users/me`, { credentials: "include", cache: "no-store", signal }));
      if (!again(response) || last) return response;
    } catch (failure) {
      if (last || signal?.aborted) throw failure;
    }
    await pause(PAUSES_MS[turn], signal);
  }
}
