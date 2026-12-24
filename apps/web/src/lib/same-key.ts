import { useRef } from "react";
import { newIdempotencyKey } from "./training-api";

/** The key of one sending: the same while the same thing is sent again, a new one as soon as anything in it changes. */
export function useSameKey(): (what: string) => string {
  const last = useRef({ what: "", key: "" });
  return (what) => {
    if (last.current.what !== what || !last.current.key) last.current = { what, key: newIdempotencyKey() };
    return last.current.key;
  };
}
