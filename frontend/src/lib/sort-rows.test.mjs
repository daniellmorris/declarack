import test from "node:test";
import assert from "node:assert/strict";
import { sortRows } from "./sort-rows.mjs";
const rows = (values) => values.map((value) => ({ cells: [value] }));
const values = (items) => items.map((row) => row.cells[0]);

test("sorts numeric values and natural names without changing inventory order", () => {
  const original = rows([10, 2, 100]);
  assert.deepEqual(values(sortRows(original, 0)), [2, 10, 100]);
  assert.deepEqual(values(sortRows(original, 0, "desc")), [100, 10, 2]);
  assert.deepEqual(values(original), [10, 2, 100]);
  assert.deepEqual(
    values(sortRows(rows(["worker-10", "worker-2", "worker-1"]), 0)),
    ["worker-1", "worker-2", "worker-10"],
  );
});
test("uses raw byte values instead of formatted MB or GB labels", () => {
  const input = [
    { cells: ["2 GB"], sortValues: [2000000000] },
    { cells: ["900 MB"], sortValues: [900000000] },
  ];
  assert.deepEqual(values(sortRows(input, 0)), ["900 MB", "2 GB"]);
});
test("keeps missing values last and preserves ties", () => {
  assert.deepEqual(values(sortRows(rows([null, 2, undefined, 1]), 0, "desc")), [
    2,
    1,
    null,
    undefined,
  ]);
  const input = [
    { cells: [1], id: "first" },
    { cells: [1], id: "second" },
  ];
  assert.deepEqual(
    sortRows(input, 0).map((row) => row.id),
    ["first", "second"],
  );
});
test("sorting precedes pagination across the full inventory", () => {
  assert.deepEqual(
    values(sortRows(rows([40, 30, 20, 10]), 0).slice(0, 2)),
    [10, 20],
  );
});
