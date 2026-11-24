import test from "node:test";
import assert from "node:assert/strict";
import { summarizeLoads } from "./load-status.mjs";

test("load errors count targets once while retaining each failed source", () => {
  const result = summarizeLoads([
    {
      target: "a",
      source: "services",
      state: "ready",
      checked: "2026-11-24T12:00:00Z",
    },
    {
      target: "b",
      source: "nodes",
      state: "error",
      error: "Connection refused",
    },
    { target: "b", source: "services", state: "error", error: "Timed out" },
  ]);
  assert.equal(result.failedTargets, 1);
  assert.equal(result.failures.length, 2);
  assert.equal(result.pending, false);
  assert.equal(result.lastChecked, Date.parse("2026-11-24T12:00:00Z"));
});

test("pending refresh and uncollected manual sources remain distinct", () => {
  assert.equal(summarizeLoads([{ target: "a", state: "idle" }]).idle, true);
  assert.equal(summarizeLoads([{ target: "a", state: "idle" }]).pending, false);
  assert.equal(
    summarizeLoads([{ target: "a", state: "ready", refreshing: true }]).pending,
    true,
  );
  assert.equal(
    summarizeLoads([
      { target: "a", state: "loading" },
      { target: "b", state: "error" },
    ]).pending,
    true,
  );
  assert.equal(summarizeLoads([]).empty, true);
  assert.equal(
    summarizeLoads([{ state: "ready", checked: "invalid" }]).lastChecked,
    null,
  );
});
