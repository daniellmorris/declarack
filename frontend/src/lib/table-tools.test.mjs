import test from "node:test";
import assert from "node:assert/strict";
import { filterRows, csvText, exportText, rowKey } from "./table-tools.mjs";
import { chartData, lineSegments } from "./chart-data.mjs";
import { startAutoRefresh } from "./auto-refresh.mjs";
import jsonata from "jsonata";
const evaluate = (query, data) => jsonata(query).evaluate(data);
test("filters combine with search without losing numeric zero or false", () => {
  const rows = [
    { entry: { id: "a" }, cells: ["Alpha", 0], filters: { state: "running" } },
    {
      entry: { id: "b" },
      cells: ["Beta", false],
      filters: { state: "stopped" },
    },
  ];
  assert.equal(filterRows(rows, "ALP", { state: "running" }).length, 1);
  assert.equal(filterRows(rows, "0").length, 1);
  assert.equal(filterRows(rows, "false").length, 1);
  assert.equal(filterRows(rows, "Beta", { state: "running" }).length, 0);
  assert.equal(rowKey(rows[0], "id"), "a");
});
test("CSV escapes quotes multiline and formula injection; JSON preserves typed source values", () => {
  const rows = [{ entry: { number: 0 }, cells: ["=1+2", 'a,"b"\nline', 0] }],
    columns = [
      { label: "Formula", index: 0 },
      { label: "Text", index: 1 },
      { label: "Number", index: 2 },
    ];
  const csv = csvText(columns, rows);
  assert.ok(csv.includes('"\'=1+2"'));
  assert.ok(csv.includes('"a,""b""\nline"'));
  assert.ok(csv.includes('"0"'));
  assert.deepEqual(JSON.parse(exportText("json", columns, rows)), [
    { number: 0 },
  ]);
});
test("charts retain negative and zero values and leave unknown values as gaps", async () => {
  const definition = {
    rows: "$",
    x: "label",
    series: [{ label: "value", value: "value" }],
    limit: 3,
  };
  const result = await chartData(
    definition,
    [
      { label: "ignored", value: 999 },
      { label: "negative", value: -4 },
      { label: "unknown", value: null },
      { label: "zero", value: 0 },
    ],
    evaluate,
  );
  assert.equal(result.min, -4);
  assert.equal(result.max, 0);
  assert.deepEqual(
    result.points.map((point) => point.values[0]),
    [-4, null, 0],
  );
  assert.equal(
    lineSegments(
      result.points,
      0,
      (i) => i,
      (v) => v,
    ).length,
    2,
  );
  assert.equal(
    (await chartData(definition, [{ label: "missing" }], evaluate)).available,
    false,
  );
});
test("auto refresh avoids hidden tabs and overlap and cancels cleanly", async () => {
  let tick,
    visible = false,
    reads = 0,
    finish,
    cancelled = false;
  const stop = startAutoRefresh({
    seconds: 5,
    visible: () => visible,
    schedule: (fn) => {
      tick = fn;
      return 1;
    },
    cancel: () => {
      cancelled = true;
    },
    read: () => {
      reads++;
      return new Promise((resolve) => {
        finish = resolve;
      });
    },
  });
  await tick();
  assert.equal(reads, 0);
  visible = true;
  const pending = tick();
  await tick();
  assert.equal(reads, 1);
  finish();
  await pending;
  stop();
  await tick();
  assert.equal(reads, 1);
  assert.equal(cancelled, true);
});

test("stacked chart scales include positive and negative totals without filling missing values", async () => {
  const { stackedValues, rangeValue } = await import("./chart-data.mjs");
  const definition = {
    chart: "stacked_bar",
    rows: "rows",
    x: "name",
    limit: 100,
    series: [{ value: "a" }, { value: "b" }, { value: "c" }],
  };
  const result = await chartData(
    definition,
    {
      rows: [
        { name: "one", a: 4, b: 6, c: -3 },
        { name: "two", a: -5, b: -7 },
      ],
    },
    async (key, row) => row[key],
  );
  assert.equal(result.max, 10);
  assert.equal(result.min, -12);
  assert.equal(result.incomplete, true);
  assert.deepEqual(stackedValues([4, -3, 6, null, -2]), [
    [0, 4],
    [0, -3],
    [4, 10],
    null,
    [-3, -5],
  ]);
  assert.deepEqual(rangeValue(150), { value: 150, ratio: 1, outside: true });
  assert.equal(rangeValue(null), null);
});

test("donuts reject negative distributions and retain unknown slices", async () => {
  const definition = {
    chart: "donut",
    rows: "rows",
    x: "name",
    limit: 100,
    series: [{ value: "value" }],
  };
  const evaluate = async (key, row) => row[key];
  await assert.rejects(
    chartData(definition, { rows: [{ name: "bad", value: -1 }] }, evaluate),
    /non-negative/,
  );
  const result = await chartData(
    definition,
    { rows: [{ name: "zero", value: 0 }, { name: "missing" }] },
    evaluate,
  );
  assert.equal(result.points[1].values[0], null);
  assert.equal(result.incomplete, true);
});
