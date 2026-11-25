import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import jsonata from "jsonata";
import YAML from "yaml";

const actions = YAML.parse(
  readFileSync(
    new URL(
      "../../../backend/adapters/docker/features.yaml",
      import.meta.url,
    ),
    "utf8",
  ),
).features.containers.actions;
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
