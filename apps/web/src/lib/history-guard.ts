// Who is asked first when the browser goes back or forward.
// Browsers call the popstate listeners of the window in the order they were added, capture or not, and the router adds its own when the
// application starts. This one is added while the root layout's scripts are read (ConfirmProvider imports it), which is before that.
/** True when it dealt with the move itself. */
type Guard = (event: PopStateEvent) => boolean;

const guards: Guard[] = [];

/** What takes the place of a list and has its own address: the name it goes by there, and whether the list keeps it when it closes. */
const over = new Map<string, boolean>();
export function openedOver(name: string, keeps: boolean): () => void {
  over.set(name, keeps);
  return () => { over.delete(name); };
}
/** What a move does: it leaves the page, puts another item of its list in the place of the open one, or only closes one that is kept. */
export function moveOf(from: URL, to: URL): "leave" | "switch" | "close" {
  if (from.pathname !== to.pathname) return "leave";
  const name = [...over.keys()].find(key => from.searchParams.get(key) !== to.searchParams.get(key));
  return !name ? "leave" : over.get(name) && !to.searchParams.has(name) ? "close" : "switch";
}

let own = false;
/** A step back the screen takes by itself, after it has asked what there was to ask. */
export function stepBack() { own = true; window.history.back(); }

/** The address on show. When a move back is announced the browser has it already changed, and a guard has to put this one back. */
let place = { href: "", state: null as unknown };
export const placeOnShow = () => place;

if (typeof window !== "undefined") {
  const look = () => { place = { href: window.location.href, state: window.history.state }; };
  look();
  for (const name of ["pushState", "replaceState"] as const) {
    const write = window.history[name];
    window.history[name] = function (...args) { write.apply(this, args); look(); };
  }
  window.addEventListener("popstate", event => {
    const asked = own; own = false;
    if (!asked) for (const guard of [...guards].reverse()) if (guard(event)) return;
    look();
  });
}

/** The newest is asked first, the ones before it when it has nothing to say; returns what lets go of it again. */
export function guardHistory(next: Guard): () => void {
  guards.push(next);
  return () => { const at = guards.indexOf(next); if (at >= 0) guards.splice(at, 1); };
}
