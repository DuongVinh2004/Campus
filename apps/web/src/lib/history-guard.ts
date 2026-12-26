// Who is asked first when the browser goes back or forward.
// Browsers call the popstate listeners of the window in the order they were added, capture or not, and the router adds its own when the
// application starts. This one is added while the root layout's scripts are read (ConfirmProvider imports it), which is before that.
/** True when it dealt with the move itself. */
type Guard = (event: PopStateEvent) => boolean;

const guards: Guard[] = [];
if (typeof window !== "undefined") window.addEventListener("popstate", event => { for (const guard of [...guards].reverse()) if (guard(event)) return; });

/** The newest is asked first, the ones before it when it has nothing to say; returns what lets go of it again. */
export function guardHistory(next: Guard): () => void {
  guards.push(next);
  return () => { const at = guards.indexOf(next); if (at >= 0) guards.splice(at, 1); };
}
