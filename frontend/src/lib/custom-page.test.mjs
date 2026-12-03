import test from "node:test";
import assert from "node:assert/strict";
import jsonata from "jsonata";
import {
  collectPageSources,
  dependencyState,
  mapPageMetric,
  pageContext,
} from "./custom-page.mjs";
import { createLimiter } from "./environment-summary.mjs";
const evaluate = (query, context) => jsonata(query).evaluate(context);

test("custom cards can combine results from different targets and unavailable data never becomes zero", async () => {
  const card = {
    sources: ["services", "containers"],
    value:
      '$sum(data.services.running) + $count(data.containers[State="running"])',
  };
  let context = pageContext({
    services: { state: "ready", result: [{ running: 3 }] },
    containers: {
      state: "ready",
      result: [{ State: "running" }, { State: "exited" }],
    },
  });
  assert.equal((await mapPageMetric(card, context, evaluate)).value, 4);
  context = pageContext({
    services: { state: "error", error: "Disconnected" },
    containers: { state: "ready", result: [] },
  });
  const mapped = await mapPageMetric(card, context, evaluate);
  assert.equal(mapped.state, "error");
  assert.equal(mapped.value, undefined);
  assert.equal(
    (
      await mapPageMetric(
        { ...card, sources: ["containers"], value: "$count(data.containers)" },
        context,
        evaluate,
      )
    ).value,
    0,
  );
});

test("source failure is isolated, manual queries stay idle, explicit collection uses configured inputs", async () => {
  const sources = {
    local: { target: "lab", operation: "containers.list" },
    remote: { target: "prod", operation: "services.list" },
    metrics: {
      target: "prod",
      operation: "metrics",
      manual: true,
      inputs: { node_id: "all" },
    },
  };
  const results = {};
  const calls = [];
  const options = {
    signal: new AbortController().signal,
    limit: createLimiter(2),
    update: (name, value) => (results[name] = value),
    api: async (path, method, inputs) => {
      calls.push({ path, inputs });
      if (path.includes("services.list")) throw Error("Disconnected");
      return { result: [] };
    },
  };
  await collectPageSources(sources, options);
  assert.equal(calls.length, 2);
  assert.equal(results.local.state, "ready");
  assert.equal(results.remote.state, "error");
  assert.equal(results.metrics, undefined);
  await collectPageSources(sources, { ...options, selected: "metrics" });
  assert.equal(calls.length, 3);
  assert.deepEqual(calls[2].inputs, { node_id: "all" });
  assert.equal(results.metrics.state, "ready");
});

test("cancelled pages cannot publish stale source results and dependency state respects unknown/manual sources", async () => {
  const controller = new AbortController();
  const updates = [];
  controller.abort();
  await collectPageSources(
    { a: { target: "lab", operation: "list" } },
    {
      api: () => {
        throw Error("Must not run");
      },
      signal: controller.signal,
      limit: createLimiter(),
      update: (...args) => updates.push(args),
    },
  );
  assert.deepEqual(updates, []);
  assert.equal(
    dependencyState(["manual"], { manual: { state: "idle" } }),
    "idle",
  );
  assert.equal(
    dependencyState(["pending"], { pending: { state: "loading" } }),
    "loading",
  );
});

test("cached child rows scope the existing page data to their parent without refetching", async () => {
  const { mapTableRows } = await import("./table-rows.mjs");
  const definition = {
    rows: "($id := parent.id; data.inventory.items[owner=$id])",
    columns: [{ label: "Size", value: "size", format: "bytes" }],
    row_tone: 'size > 1000 ? "warning" : "default"',
  };
  const context = pageContext({
    inventory: {
      state: "ready",
      result: {
        items: [
          { owner: "a", size: 2049 },
          { owner: "b", size: 0 },
          { owner: "a", size: 1024 },
        ],
      },
    },
  });
  const a = await mapTableRows(
    definition,
    { ...context, parent: { id: "a" } },
    evaluate,
  );
  const b = await mapTableRows(
    definition,
    { ...context, parent: { id: "b" } },
    evaluate,
  );
  assert.deepEqual(
    a.map((row) => row.cells[0]),
    [2049, 1024],
  );
  assert.deepEqual(
    b.map((row) => row.cells[0]),
    [0],
  );
  assert.equal(a[0].rowTone, "warning");
});
