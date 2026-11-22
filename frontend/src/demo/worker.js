import { apiRoute } from "./paths.mjs";
import { handle } from "./api.mjs";
import { initialState } from "./state.mjs";

// Only browser-owned synthetic state is stored here; never contacts an API server.
const CACHE = "declarack-browser-demo-v1";
const KEY = new URL("./__demo_state__", self.registration.scope).href;
let queue = Promise.resolve();
self.addEventListener("install", (event) =>
  event.waitUntil(self.skipWaiting()),
);
self.addEventListener("activate", (event) =>
  event.waitUntil(self.clients.claim()),
);
self.addEventListener("fetch", (event) => {
  const route = apiRoute(event.request.url, self.registration.scope);
  if (route === null) return;
  const response = queue.then(async () => {
    const cache = await caches.open(CACHE);
    const stored = await cache.match(KEY);
    const state = stored ? await stored.json() : initialState();
    try {
      const body =
        event.request.method === "GET" ? {} : await event.request.json();
      const result = await handle(state, route, event.request.method, body);
      await cache.put(KEY, Response.json(state));
      return Response.json(result, {
        headers: { "Cache-Control": "no-store", "X-Declarack-Demo": "1" },
      });
    } catch (error) {
      return Response.json(
        { error: error.message },
        { status: error.status || 400 },
      );
    }
  });
  queue = response.catch(() => {});
  event.respondWith(response);
});
