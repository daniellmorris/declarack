import test from "node:test";
import assert from "node:assert/strict";
import jsonata from "jsonata";
import {
  collectEnvironment,
  createLimiter,
  environmentStatus,
} from "./environment-summary.mjs";
const evaluate = (query, raw) => jsonata(query).evaluate(raw);
const feature = (id, cards) => ({ id, operation: id, environment: { cards } });

test("environment failures remain isolated and on-demand or parameterized features never run", async () => {
  const updates = {};
  const called = [];
  const target = {
    id: "prod",
    features: [
      feature("services", [{ label: "Count", value: "$count($)" }]),
      feature("broken", []),
      { ...feature("metrics", []), manual: true },
      { ...feature("node", []), inputs: { node_id: { type: "string" } } },
    ],
  };
  await collectEnvironment(target, {
    evaluate,
    limit: createLimiter(),
    signal: new AbortController().signal,
    api: async (path) => {
      called.push(path);
      if (path.includes("broken")) throw Error("Disconnected");
      return { result: [{}, {}] };
    },
    update: (id, value) => (updates[id] = value),
  });
  assert.equal(called.length, 2);
  assert.equal(updates.services.cards[0].value, 2);
  assert.equal(updates.broken.error, "Disconnected");
  assert.equal(environmentStatus(updates), "Partial");
});

test("queue bounds concurrency across targets and cancellation prevents stale updates", async () => {
  const limit = createLimiter(2);
  let active = 0,
    maximum = 0,
    updates = 0;
  const controller = new AbortController();
  const api = async () => {
    maximum = Math.max(maximum, ++active);
    await new Promise((resolve) => setTimeout(resolve, 5));
    active--;
    return { result: [] };
  };
  const targets = Array.from({ length: 6 }, (_, id) => ({
    id: String(id),
    features: [feature("list", [])],
  }));
  await Promise.all(
    targets.map((target) =>
      collectEnvironment(target, {
        api,
        evaluate,
        limit,
        signal: controller.signal,
        update: () => updates++,
      }),
    ),
  );
  assert.equal(maximum, 2);
  assert.equal(updates, 6);
  controller.abort();
  updates = 0;
  await collectEnvironment(targets[0], {
    api,
    evaluate,
    limit,
    signal: controller.signal,
    update: () => updates++,
  });
  assert.equal(updates, 0);
});

test("statuses distinguish no summary, pending, total failure, and success", () => {
  assert.equal(environmentStatus({}), "No summary");
  assert.equal(
    environmentStatus({ a: { state: "loading" }, b: { state: "error" } }),
    "Checking",
  );
  assert.equal(environmentStatus({ a: { state: "error" } }), "Unavailable");
  assert.equal(environmentStatus({ a: { state: "ready" } }), "Loaded");
});

test("environment previews reuse summary panels with bounded rows and scoped resource identities", async () => {
  const updates = {};
  const overview = {
    ...feature("overview", [{ label: "Count", value: "$count(items)" }]),
    panels: [
      {
        title: "Items",
        feature: "items",
        rows: "items",
        row_id: "id",
        columns: [
          {
            label: "Name",
            value: "name",
            tone: 'name = "First" ? "destructive" : null',
          },
        ],
      },
    ],
  };
  let requests = 0;
  await collectEnvironment(
    { id: "swarm_a", features: [overview] },
    {
      evaluate,
      limit: createLimiter(),
      signal: new AbortController().signal,
      api: async () => {
        requests++;
        return {
          result: {
            items: Array.from({ length: 8 }, (_, i) => ({
              id: String(i),
              name: i ? "Other" : "First",
            })),
          },
        };
      },
      update: (id, value) => (updates[id] = value),
    },
  );
  assert.equal(requests, 1);
  assert.equal(updates.overview.cards[0].value, 8);
  assert.equal(updates.overview.panels[0].items.length, 5);
  assert.equal(updates.overview.panels[0].total, 8);
  assert.equal(updates.overview.panels[0].items[0].id, "0");
  assert.equal(updates.overview.panels[0].items[0].tones[0], "destructive");
});
