import test from "node:test";
import assert from "node:assert/strict";
import { mapTableRows } from "./table-rows.mjs";
import { evaluate } from "./view-values.mjs";
import { link, route, workspaceRoute } from "./workspace-route.mjs";

test("all table views share cell, sort, filter, tone, link and eligibility mapping", async () => {
  const definition = {
    rows: "payload",
    columns: [
      {
        value: '$string(size) & " B"',
        sort_value: "size",
        tone: 'state = "ready" ? "active" : "muted"',
        link_when: 'state = "ready"',
      },
    ],
    filters: [{ key: "state", value: "state" }],
    actions: [
      { enabled_when: 'state = "ready"', visible_when: 'state = "ready"' },
    ],
  };
  const rows = await mapTableRows(
    definition,
    {
      payload: [
        { size: 2, state: "ready" },
        { size: 0, state: "stopped" },
      ],
    },
    evaluate,
  );
  assert.deepEqual(
    rows.map((row) => row.cells),
    [["2 B"], ["0 B"]],
  );
  assert.deepEqual(
    rows.map((row) => row.sortValues),
    [[2], [0]],
  );
  assert.deepEqual(
    rows.map((row) => row.filters),
    [{ state: "ready" }, { state: "stopped" }],
  );
  assert.deepEqual(
    rows.map((row) => row.tones),
    [["active"], ["muted"]],
  );
  assert.deepEqual(
    rows.map((row) => row.linkEnabled),
    [[true], [false]],
  );
  assert.deepEqual(
    rows.map((row) => row.visible),
    [[true], [false]],
  );
  assert.deepEqual(
    rows.map((row) => row.enabled),
    [[true], [false]],
  );
});
test("shared row mapping preserves default array and singleton result behavior", async () => {
  assert.equal(
    (await mapTableRows({ columns: [] }, [{ id: "a" }], evaluate))[0].entry.id,
    "a",
  );
  assert.equal(
    (await mapTableRows({ columns: [] }, { id: "a" }, evaluate))[0].entry.id,
    "a",
  );
  assert.deepEqual(
    await mapTableRows({ rows: "missing", columns: [] }, {}, evaluate),
    [],
  );
  await assert.rejects(mapTableRows({ rows: "(", columns: [] }, {}, evaluate));
});
test("workspace links and routes preserve encoded identities and environment page scopes", () => {
  assert.deepEqual(route(link("api", "records", "a/b")), [
    "api",
    "records",
    "a/b",
  ]);
  assert.deepEqual(route("#/environments/production/pages/overview"), [
    "environments",
    "production",
    "pages",
    "overview",
  ]);
  assert.deepEqual(route("#nodes/metrics/worker"), [
    "",
    "host_metrics",
    undefined,
    "worker",
  ]);
  assert.deepEqual(route("#/%broken"), []);
});

test("environment resource routes retain scope through encoded detail and selector values", () => {
  const href = link("swarm/a", "services", "app/name", "production/eu");
  assert.deepEqual(workspaceRoute(href), {
    environmentId: "production/eu",
    parts: ["swarm/a", "services", "app/name"],
  });
  assert.deepEqual(
    workspaceRoute("#/environments/prod/targets/ssh/metrics/item/node"),
    { environmentId: "prod", parts: ["ssh", "metrics", "item", "node"] },
  );
  assert.deepEqual(workspaceRoute("#/engine/items"), {
    environmentId: undefined,
    parts: ["engine", "items"],
  });
});
