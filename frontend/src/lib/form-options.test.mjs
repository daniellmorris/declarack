import test from "node:test";
import assert from "node:assert/strict";
import jsonata from "jsonata";
import { dependentFields, optionQuery, loadOptions } from "./form-options.mjs";
import { normalizeForm } from "./workflow-values.mjs";
const evaluate = (query, data) => jsonata(query).evaluate(data);
const field = {
  key: "item",
  type: "select",
  options_from: {
    operation: "items.list",
    inputs: { project: "form.project" },
    depends_on: ["project"],
    rows: "items",
    value: "id",
    label: "name",
    limit: 2,
  },
};
test("dependent options wait for inputs and query with typed mappings", async () => {
  assert.equal(
    (await optionQuery(field, { form: {} }, evaluate)).blocked,
    true,
  );
  const query = await optionQuery(field, { form: { project: "a" } }, evaluate);
  assert.deepEqual(query.inputs, { project: "a" });
  const fields = [
    { key: "project" },
    field,
    { key: "detail", options_from: { depends_on: ["item"] } },
  ];
  assert.deepEqual(dependentFields(fields, ["project"]), ["item", "detail"]);
});
test("options preserve labels enforce unique identities and report limits", async () => {
  const result = await loadOptions(
    field,
    { project: "a" },
    {
      evaluate,
      run: async (name, inputs) => {
        assert.equal(name, "items.list");
        assert.deepEqual(inputs, { project: "a" });
        return {
          items: [
            { id: "x", name: "First" },
            { id: "y", name: "Second" },
            { id: "z", name: "Hidden" },
          ],
        };
      },
    },
  );
  assert.deepEqual(result, {
    options: [
      { value: "x", label: "First" },
      { value: "y", label: "Second" },
    ],
    truncated: true,
  });
  await assert.rejects(
    loadOptions(
      field,
      {},
      { evaluate, run: async () => ({ items: [{ id: "x" }, { id: "x" }] }) },
    ),
    /unique/,
  );
  const controller = new AbortController();
  controller.abort();
  let called = false;
  await assert.rejects(
    loadOptions(
      field,
      {},
      {
        evaluate,
        signal: controller.signal,
        run: async () => {
          called = true;
        },
      },
    ),
  );
  assert.equal(called, false);
});
test("scalar validation handles required zero false patterns bounds and syntax", () => {
  const fields = [
    {
      key: "zero",
      type: "number",
      required: true,
      min: 0,
      max: 10,
      integer: true,
    },
    { key: "flag", type: "checkbox", required: true },
    { key: "id", pattern: "^[a-z]+$" },
    { key: "query", format: "jsonata" },
  ];
  assert.deepEqual(
    normalizeForm(fields, { zero: 0, flag: false, id: "valid", query: "items" })
      .errors,
    {},
  );
  const errors = normalizeForm(fields, {
    zero: 1.5,
    id: "bad id",
    query: "[[",
  }).errors;
  assert.ok(errors.zero);
  assert.ok(errors.id);
  assert.ok(errors.query);
  assert.ok(errors.flag);
});
test("an aborted in-flight result cannot populate newer options", async () => {
  let finish;
  const controller = new AbortController();
  const result = loadOptions(
    field,
    {},
    {
      evaluate,
      signal: controller.signal,
      run: () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    },
  );
  controller.abort();
  finish({ items: [{ id: "stale", name: "Old" }] });
  await assert.rejects(result);
});
