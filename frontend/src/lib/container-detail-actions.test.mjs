import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import jsonata from "jsonata";
import YAML from "yaml";

const actions = YAML.parse(
  readFileSync(
    new URL("../../../backend/adapters/docker/views.yaml", import.meta.url),
    "utf8",
  ),
).views.containers.actions;
test("container detail lifecycle actions follow inspect state and preserve removal navigation", async () => {
  const details = actions.filter((action) => action.detail);
  for (const state of ["created", "running", "paused", "exited"]) {
    const enabled = async (operation) =>
      Boolean(
        await jsonata(
          details.find((action) => action.operation === operation).enabled_when,
        ).evaluate({ Id: "fixture", State: { Status: state } }),
      );
    assert.equal(
      await enabled("containers.start"),
      ["created", "exited"].includes(state),
    );
    assert.equal(await enabled("containers.stop"), state === "running");
    assert.equal(await enabled("containers.restart"), state === "running");
    assert.equal(await enabled("containers.pause"), state === "running");
    assert.equal(await enabled("containers.unpause"), state === "paused");
    assert.equal(
      await enabled("containers.remove"),
      !["running", "paused"].includes(state),
    );
  }
  assert.equal(
    details.find((action) => action.operation === "containers.remove").back,
    true,
  );
  for (const operation of [
    "containers.start",
    "containers.stop",
    "containers.restart",
    "containers.remove",
  ]) {
    assert.ok(
      details.find((action) => action.operation === operation).confirmation,
    );
  }
});

test("node-qualified inventories map both fanout and selected-node envelopes", async () => {
  const views = YAML.parse(
    readFileSync(
      new URL("../../../backend/adapters/docker/views.yaml", import.meta.url),
      "utf8",
    ),
  ).views;
  for (const key of ["containers", "networks"]) {
    const map = (input) => jsonata(views[key].rows).evaluate(input);
    const item = { Id: "id", node_id: "worker", manager_engine: false };
    const result = await map({ items: [item] });
    const row = Array.isArray(result) ? result[0] : result;
    assert.equal(row._selection_key, "worker:id");
    assert.equal(row._detail_id, "worker:id");
    const aggregate = await map({
      nodes: [
        {
          result: {
            items: [{ ...item, node_id: "manager", manager_engine: true }],
          },
        },
      ],
    });
    assert.equal(
      (Array.isArray(aggregate) ? aggregate[0] : aggregate)._detail_id,
      "id",
    );
  }
});

test("worker detail actions use owning node and container state", async () => {
  const worker = {
    Id: "container",
    node_id: "worker",
    manager_engine: false,
    State: { Status: "running" },
  };
  const manager = { ...worker, manager_engine: true };
  const details = actions.filter((action) => action.detail);
  for (const name of [
    "start",
    "stop",
    "restart",
    "pause",
    "unpause",
    "logs",
    "stats",
    "remove",
    "rename",
  ]) {
    const local = details.find(
      (action) => action.operation === `containers.node.${name}`,
    );
    const direct = details.find(
      (action) => action.operation === `containers.${name}`,
    );
    assert.equal(local.row.node_id, "node_id");
    assert.equal(local.row.id, "Id");
    assert.equal(await jsonata(local.visible_when).evaluate(worker), true);
    assert.equal(await jsonata(local.visible_when).evaluate(manager), false);
    assert.equal(await jsonata(direct.visible_when).evaluate(worker), false);
    assert.equal(await jsonata(direct.visible_when).evaluate(manager), true);
    if (local.enabled_when) {
      assert.equal(
        Boolean(await jsonata(local.enabled_when).evaluate(worker)),
        Boolean(await jsonata(direct.enabled_when).evaluate(manager)),
      );
    }
  }
});
