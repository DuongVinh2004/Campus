// Who is asked first when the browser goes back or forward.
// Browsers call the popstate listeners of the window in the order they were added, capture or not, and the router adds its own when the
// application starts. This one is added while the root layout's scripts are read (ConfirmProvider imports it), which is before that.
type Guard = (event: PopStateEvent) => void;

let guard: Guard | null = null;
if (typeof window !== "undefined") window.addEventListener("popstate", event => guard?.(event));

/** One screen at a time; returns what lets go of it again. */
export function guardHistory(next: Guard): () => void {
  guard = next;
  return () => { if (guard === next) guard = null; };
}
