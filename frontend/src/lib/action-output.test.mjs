import assert from "node:assert/strict";
import test from "node:test";
import {
  actionOutputReducer as reduce,
  outputRowKey,
  outputValue,
  outputPresentation,
} from "./action-output.mjs";

test("row output follows stable IDs rather than order, including zero and node-qualified IDs", () => {
  assert.equal(outputRowKey({ details: { row_id: "id" } }, { id: 0 }), "0");
  const feature = { selection_key: "key" };
  assert.notEqual(
    outputRowKey(feature, { key: "node-a:data" }),
    outputRowKey(feature, { key: "node-b:data" }),
  );
  assert.equal(
    outputRowKey({ details: { row_id: "meta.id" } }, { meta: { id: "first" } }),
    "first",
  );
  assert.equal(outputRowKey({}, {}), "");
});

test("closed, replaced and refreshed output slots ignore delayed responses", () => {
  const start = (slot, request) => ({
    type: "start",
    slot,
    result: { request, state: "loading" },
  });
  const done = (slot, request, value) => ({
    type: "finish",
    slot,
    request,
    result: { state: "ready", value },
  });
  let state = reduce({}, start("row:a", 1));
  state = reduce(state, start("row:b", 2));
  state = reduce(state, start("row:a", 3));
  state = reduce(state, done("row:a", 1, "old"));
  assert.equal(state["row:a"].state, "loading");
  state = reduce(state, done("row:b", 2, "other"));
  assert.equal(state["row:b"].value, "other");
  state = reduce(state, { type: "close", slot: "row:a" });
  state = reduce(state, done("row:a", 3, "closed"));
  assert.equal(state["row:a"], undefined);
  state = reduce(state, { type: "clear" });
  assert.deepEqual(reduce(state, done("row:b", 2, "stale")), {});
});

test("output extraction preserves raw JSON and typed fields for any adapter", () => {
  const response = { zero: 0, ok: false, text: "hello" };
  assert.equal(outputValue({ output: "json" }, response), response);
  assert.equal(outputValue({ output: "$" }, response), response);
  assert.equal(outputValue({ output: "zero" }, response), 0);
  assert.equal(outputValue({ output: "ok" }, response), false);
  assert.deepEqual(outputPresentation({ output: "json" }), {
    placement: "page",
    viewer: "json",
  });
  assert.deepEqual(
    outputPresentation({
      output: "$",
      presentation: { placement: "row", viewer: "structured" },
    }),
    { placement: "row", viewer: "structured" },
  );
});
