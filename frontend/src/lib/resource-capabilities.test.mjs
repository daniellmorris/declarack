import test from "node:test";
import assert from "node:assert/strict";
import jsonata from "jsonata";
import { selectionOptions, terminalScope } from "./resource-capabilities.mjs";
const evaluate = (expression, data) => jsonata(expression).evaluate(data);
test("selectors support non-Docker identities and nested API shapes", async () => {
  const definition = { rows: "payload.teams", value: "slug", text: "title" };
  assert.deepEqual(
    await selectionOptions(
      definition,
      { payload: { teams: [{ slug: "product", title: "Product team" }] } },
      evaluate,
    ),
    [{ value: "product", label: "Product team" }],
  );
});
test("selectors reject duplicates, reserved all identities and invalid scalars", async () => {
  for (const [rows, all] of [
    [[1, 1]],
    [[{}]],
    [[true]],
    [["all"], { value: "all" }],
  ])
    await assert.rejects(
      selectionOptions(
        { rows: "$", value: "$", text: "$", all },
        rows,
        evaluate,
      ),
    );
});
test("terminal routes bind only declared resource identities", () => {
  const action = { row: { task_id: "ID" }, terminal: { identity: "task_id" } };
  assert.deepEqual(terminalScope(action, "abc"), { task_id: "abc" });
  assert.deepEqual(terminalScope(action, '{"task_id":"abc"}'), {
    task_id: "abc",
  });
  for (const value of ["null", "[]", '{"shell":"/bin/sh"}', '{"task_id":12}'])
    assert.throws(() => terminalScope(action, value));
  assert.deepEqual(terminalScope({ terminal: {} }, "{}"), {});
});
