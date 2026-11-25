import assert from "node:assert/strict";
import { before, after, test } from "node:test";
import React from "react";
import { renderToString } from "react-dom/server";
import { createServer } from "vite";
let vite, ResourceTable, ActionOutput;
before(async () => {
  vite = await createServer({
    server: { middlewareMode: true },
    appType: "custom",
  });
  ResourceTable = (
    await vite.ssrLoadModule("/src/features/resources/resource-table.jsx")
  ).default;
  ActionOutput = (
    await vite.ssrLoadModule("/src/components/ui/action-output.jsx")
  ).ActionOutput;
});
after(async () => {
  await vite?.close();
});
test("inline results remain beneath their matching row after reordering", () => {
  const action = {
    label: "Inspect",
    operation: "example.inspect",
    row: { id: "id" },
    output: "$",
    presentation: { placement: "row", viewer: "text" },
  };
  const feature = {
    id: "items",
    selection_key: "id",
    columns: [{ label: "Name", value: "name" }],
    actions: [action],
  };
  const rows = [
    { id: "b", name: "Second" },
    { id: "a", name: "First" },
    { id: "c", name: "Third" },
  ].map((entry) => ({ entry, cells: [entry.name], enabled: [true] }));
  const result = {
    title: "Inspect",
    operation: action.operation,
    state: "ready",
    viewer: "text",
    value: "Output for first resource",
  };
  const html = renderToString(
    React.createElement(ResourceTable, {
      feature,
      target: { id: "example", features: [feature] },
      visibleColumns: [{ ...feature.columns[0], index: 0 }],
      pagedRows: rows,
      filteredRows: rows,
      actions: [action],
      selected: [],
      sort: { column: null, direction: "asc" },
      currentPage: 1,
      pageSize: 25,
      outputs: { "row:a": result },
    }),
  );
  assert.ok(html.indexOf("Second") < html.indexOf("First"));
  assert.ok(html.indexOf("First") < html.indexOf("Output for first resource"));
  assert.ok(html.indexOf("Output for first resource") < html.indexOf("Third"));
  assert.match(html, /colspan="2"/i);
  assert.match(html, /Close Inspect result/);
});
test("generic viewers expose local loading, errors, structured values and JSON tools", () => {
  const render = (result) =>
    renderToString(
      React.createElement(ActionOutput, {
        result: { title: "Probe", ...result },
        onClose: () => {},
      }),
    );
  assert.match(render({ state: "loading" }), /role="status"/);
  assert.match(
    render({ state: "error", error: "Disconnected" }),
    /Disconnected/,
  );
  const structured = render({
    state: "ready",
    viewer: "structured",
    value: { count: 0, healthy: false },
  });
  assert.match(structured, />0</);
  assert.match(structured, />false</);
  const json = render({
    state: "ready",
    viewer: "json",
    value: { name: "sample" },
  });
  assert.match(json, /Search JSON/);
  assert.match(json, /Download/);
  assert.match(
    render({ state: "ready", viewer: "json", value: "hello" }),
    /&quot;hello&quot;/,
  );
  assert.match(
    render({ state: "ready", viewer: "json", value: null }),
    />null</,
  );
});

test("row forms share the stable row anchor with inline inspection", () => {
  const feature = { id: "items", selection_key: "id", columns: [{ label: "Name", value: "name" }], actions: [] };
  const rows = ["b", "a", "c"].map(id => ({ entry: { id }, cells: ["Resource " + id], enabled: [] }));
  const html = renderToString(React.createElement(ResourceTable, {
    feature, target: { id: "example", features: [feature] },
    visibleColumns: [{ ...feature.columns[0], index: 0 }],
    pagedRows: rows, filteredRows: rows, actions: [], selected: [],
    sort: { column: null, direction: "asc" }, currentPage: 1, pageSize: 25,
    inlineFormKey: "a", actionForm: React.createElement("form", {}, "Edit resource a"),
  }));
  assert.ok(html.indexOf("Resource a") < html.indexOf("Edit resource a"));
  assert.ok(html.indexOf("Edit resource a") < html.indexOf("Resource c"));
});

test("main inventory tables apply configured tones and conditional detail links", () => {
  const feature = { id: "items", details: { row_id: "id" }, columns: [{ label: "Replicas", value: "replicas" }], actions: [] };
  const rows = [{ entry: { id: "a" }, cells: ["1/2"], tones: ["destructive"], linkEnabled: [false], enabled: [] }];
  const html = renderToString(React.createElement(ResourceTable, {
    feature, target: { id: "example", features: [feature] },
    visibleColumns: [{ ...feature.columns[0], index: 0 }],
    pagedRows: rows, filteredRows: rows, actions: [], selected: [],
    sort: { column: null, direction: "asc" }, currentPage: 1, pageSize: 25,
  }));
  assert.match(html, /data-slot="badge"/);
  assert.match(html, /1\/2/);
  assert.doesNotMatch(html, /href=/);
});
