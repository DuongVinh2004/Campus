// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { beforeEach, describe, expect, it } from "vitest";

const SOURCE = readFileSync(path.resolve(__dirname, "../../public/sw.js"), "utf8");
const ORIGIN = "https://chat.example.edu.vn";

class FakeResponse {
  status: number;
  type = "basic";
  headers: Map<string, string>;
  constructor(public body: string, init: { status?: number; headers?: Record<string, string> } = {}) {
    this.status = init.status ?? 200;
    this.headers = new Map(Object.entries(init.headers ?? {}).map(([k, v]) => [k.toLowerCase(), v]));
  }
  clone() {
    return new FakeResponse(this.body, { status: this.status, headers: Object.fromEntries(this.headers) });
  }
}
Object.assign(FakeResponse.prototype, { headers: undefined });

const offlineHtml = '<link href="/_next/static/css/a.css"/><script src="/_next/static/chunks/b.js"></script><script>push("static/chunks/b.js")</script>';

/** Loads sw.js into an isolated context with a fake Cache Storage and a fake network, then returns the listeners it registered. */
function load(network: (url: string, request: FakeRequest) => FakeResponse | Promise<FakeResponse>) {
  const stores = new Map<string, Map<string, FakeResponse>>();
  const listeners: Record<string, (event: any) => void> = {};
  const fetched: string[] = [];
  const preload = { enabled: false };
  const caches = {
    open: async (name: string) => {
      if (!stores.has(name)) stores.set(name, new Map());
      const store = stores.get(name)!;
      return {
        addAll: async (urls: string[]) => urls.forEach((u) => store.set(ORIGIN + u, new FakeResponse("precached " + u))),
        add: async (url: string) => { store.set(ORIGIN + url, new FakeResponse("precached " + url)); },
        match: async (url: string) => { const page = store.get(ORIGIN + url); return page && { text: async () => page.body + offlineHtml }; },
        put: async (request: FakeRequest | string, response: FakeResponse) => store.set(typeof request === "string" ? request : request.url, response),
      };
    },
    match: async (request: FakeRequest | string) => {
      const key = typeof request === "string" ? (request.startsWith("http") ? request : ORIGIN + request) : request.url;
      for (const store of stores.values()) if (store.has(key)) return store.get(key);
      return undefined;
    },
    keys: async () => [...stores.keys()],
    delete: async (name: string) => stores.delete(name),
  };
  const context = {
    self: { location: { origin: ORIGIN }, addEventListener: (type: string, fn: (e: any) => void) => (listeners[type] = fn), skipWaiting: async () => undefined, clients: { claim: async () => undefined }, registration: { navigationPreload: { enable: async () => { preload.enabled = true; } } } },
    caches,
    fetch: async (request: FakeRequest) => {
      fetched.push(request.url);
      return network(request.url, request);
    },
    Response: Object.assign(FakeResponse, { error: () => new FakeResponse("network error", { status: 0 }) }),
    URL,
  };
  vm.runInNewContext(SOURCE, context);
  return { listeners, stores, fetched, preload };
}

interface FakeRequest {
  url: string;
  method: string;
  mode: string;
  headers: { has: (name: string) => boolean };
}
const request = (pathname: string, over: Partial<FakeRequest> & { range?: boolean } = {}): FakeRequest => ({
  url: ORIGIN + pathname, method: "GET", mode: "no-cors", headers: { has: (name) => name === "range" && !!over.range }, ...over,
});

/** Fires a fetch event; returns the response if the worker answered, or "passthrough" if it left the request to the browser. */
async function dispatch(listeners: Record<string, (e: any) => void>, req: FakeRequest, preloadResponse?: Promise<FakeResponse | undefined>) {
  let answer: Promise<FakeResponse> | undefined;
  listeners.fetch({ request: req, preloadResponse, respondWith: (promise: Promise<FakeResponse>) => (answer = promise) });
  return answer ? await answer : "passthrough";
}

async function lifecycle(listeners: Record<string, (e: any) => void>, type: "install" | "activate") {
  let work: Promise<unknown> = Promise.resolve();
  listeners[type]({ waitUntil: (promise: Promise<unknown>) => (work = promise) });
  await work;
}

describe("service worker", () => {
  let sw: ReturnType<typeof load>;
  beforeEach(() => {
    sw = load((url) => new FakeResponse("network " + url));
  });

  it("precaches the offline page, the files it needs and the icons on install", async () => {
    await lifecycle(sw.listeners, "install");
    expect([...sw.stores.get("campus247-sw-v1-static")!.keys()].sort()).toEqual([
      "/_next/static/chunks/b.js", "/_next/static/css/a.css", "/icons/icon-192.png", "/icons/icon-512.png", "/offline",
    ].map((path) => ORIGIN + path));
  });

  it("uses the page the browser asked for while the worker was starting, and the offline page when that failed", async () => {
    const sw = load(() => new FakeResponse("second request"));
    await lifecycle(sw.listeners, "install");
    await lifecycle(sw.listeners, "activate");
    expect(sw.preload.enabled).toBe(true);
    const page = request("/chat", { mode: "navigate" });
    expect(((await dispatch(sw.listeners, page, Promise.resolve(new FakeResponse("preloaded")))) as FakeResponse).body).toBe("preloaded");
    expect(sw.fetched).not.toContain(ORIGIN + "/chat");
    expect(((await dispatch(sw.listeners, page, Promise.reject(new Error("offline")))) as FakeResponse).body).toBe("precached /offline");
    expect(((await dispatch(sw.listeners, page, Promise.resolve(undefined))) as FakeResponse).body).toBe("second request");
  });

  it("on activate deletes caches of older versions and keeps its own", async () => {
    await lifecycle(sw.listeners, "install");
    sw.stores.set("campus247-sw-v0-static", new Map());
    sw.stores.set("something-else", new Map());
    await lifecycle(sw.listeners, "activate");
    expect([...sw.stores.keys()]).toEqual(["campus247-sw-v1-static"]);
  });

  it.each(["/v1/conversations", "/v1/auth/oidc/start", "/api/anything", "/health/live", "/metrics"])("never touches %s", async (pathname) => {
    expect(await dispatch(sw.listeners, request(pathname))).toBe("passthrough");
    expect(sw.fetched).toEqual([]);
  });

  it("never touches non-GET requests, downloads with Range, or other origins", async () => {
    expect(await dispatch(sw.listeners, request("/_next/static/a.js", { method: "POST" }))).toBe("passthrough");
    expect(await dispatch(sw.listeners, request("/_next/static/a.js", { range: true }))).toBe("passthrough");
    expect(await dispatch(sw.listeners, { ...request("/x"), url: "https://evil.example/_next/static/a.js" })).toBe("passthrough");
  });

  it("shows the offline page when a navigation fails, and never stores a page it did load", async () => {
    await lifecycle(sw.listeners, "install");
    const online = await dispatch(sw.listeners, request("/chat", { mode: "navigate" }));
    expect((online as FakeResponse).body).toBe("network " + ORIGIN + "/chat");
    expect([...sw.stores.keys()]).toEqual(["campus247-sw-v1-static"]);
    expect([...sw.stores.get("campus247-sw-v1-static")!.keys()]).not.toContain(ORIGIN + "/chat");
    const offline = load(() => { throw new Error("offline"); });
    await lifecycle(offline.listeners, "install");
    expect(((await dispatch(offline.listeners, request("/chat", { mode: "navigate" }))) as FakeResponse).body).toBe("precached /offline");
  });

  it("caches hashed static files and serves them from the cache next time", async () => {
    const first = await dispatch(sw.listeners, request("/_next/static/chunks/app-123.js"));
    expect((first as FakeResponse).body).toContain("network");
    await new Promise((resolve) => setTimeout(resolve, 0));
    await dispatch(sw.listeners, request("/_next/static/chunks/app-123.js"));
    expect(sw.fetched.filter((url) => url.endsWith("app-123.js"))).toHaveLength(1);
  });

  it.each([
    [{ headers: { "Cache-Control": "no-store" } }, "no-store"],
    [{ headers: { "Cache-Control": "private, max-age=60" } }, "private"],
    [{ headers: { "Set-Cookie": "auth_token=x" } }, "a cookie"],
    [{ status: 500 }, "an error"],
  ])("does not keep a static response with %j (%s)", async (init: { headers?: Record<string, string>; status?: number }, _label: string) => {
    const worker = load(() => new FakeResponse("body", init));
    await dispatch(worker.listeners, request("/_next/static/x.js"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(worker.stores.size === 0 || ![...worker.stores.values()].some((store) => store.has(ORIGIN + "/_next/static/x.js"))).toBe(true);
  });

  it("forgets every cache when the page asks, for example after signing out", async () => {
    await lifecycle(sw.listeners, "install");
    let work: Promise<unknown> = Promise.resolve();
    sw.listeners.message({ data: { type: "campus247:clear-caches" }, waitUntil: (p: Promise<unknown>) => (work = p) });
    await work;
    expect(sw.stores.size).toBe(0);
    sw.listeners.message({ data: { type: "other" }, waitUntil: () => { throw new Error("must not run"); } });
  });
});

describe("service worker push", () => {
  function withPush() {
    const shown: Array<{ title: string; options: any }> = [];
    const opened: string[] = [];
    const navigated: string[] = [];
    const listeners: Record<string, (event: any) => void> = {};
    let windows: Array<{ url: string; focus: () => Promise<any> }> = [];
    const context = {
      self: {
        location: { origin: ORIGIN },
        addEventListener: (type: string, fn: (e: any) => void) => (listeners[type] = fn),
        registration: { showNotification: async (title: string, options: any) => void shown.push({ title, options }) },
        clients: {
          claim: async () => undefined,
          matchAll: async () => windows,
          openWindow: async (url: string) => void opened.push(url),
        },
      },
      caches: {}, URL,
    };
    vm.runInNewContext(SOURCE, context);
    const fire = async (type: string, event: any) => {
      let work: Promise<unknown> = Promise.resolve();
      listeners[type]({ ...event, waitUntil: (p: Promise<unknown>) => (work = p) });
      await work;
    };
    const setWindows = (urls: string[]) => {
      windows = urls.map((url) => ({ url, focus: async () => ({ navigate: async (to: string) => void navigated.push(to) }) }));
    };
    return { shown, opened, navigated, fire, setWindows };
  }

  it("shows only the title and a same-site link, never content it was not sent", async () => {
    const sw = withPush();
    await sw.fire("push", { data: { json: () => ({ title: "Hồ sơ HS-1 có phản hồi", link: "/tickets?id=1", tag: "campus247-9" }) } });
    expect(sw.shown).toHaveLength(1);
    expect(sw.shown[0].title).toBe("Hồ sơ HS-1 có phản hồi");
    expect(sw.shown[0].options.data.link).toBe("/tickets?id=1");
    expect(sw.shown[0].options.tag).toBe("campus247-9");
  });

  it("replaces a link to another site with the inbox, and survives an unreadable payload", async () => {
    const sw = withPush();
    await sw.fire("push", { data: { json: () => ({ title: "x", link: "https://evil.example/phish" }) } });
    expect(sw.shown[0].options.data.link).toBe("/notifications");
    await sw.fire("push", { data: { json: () => { throw new Error("not json"); } } });
    expect(sw.shown[1].title).toBe("Campus 24/7 có thông báo mới");
  });

  it("opens the link in an open tab of the app, or in a new window", async () => {
    const sw = withPush();
    const notification = (link: string) => ({ close: () => undefined, data: { link } });
    await sw.fire("notificationclick", { notification: notification("/tickets?id=1") });
    expect(sw.opened).toEqual(["/tickets?id=1"]);
    sw.setWindows([ORIGIN + "/chat"]);
    await sw.fire("notificationclick", { notification: notification("//evil.example/x") });
    expect(sw.navigated).toEqual(["/notifications"]);
  });
});
