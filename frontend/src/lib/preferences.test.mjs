import test from "node:test";
import assert from "node:assert/strict";
import { readPreference } from "./preferences.mjs";
test("copies legacy preferences without overriding explicit Declarack choices", () => {
  const values = new Map([["swarmdeck-density", "comfortable"]]);
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
  assert.equal(readPreference("declarack-density", storage), "comfortable");
  assert.equal(values.get("declarack-density"), "comfortable");
  values.set("declarack-density", "compact");
  assert.equal(readPreference("declarack-density", storage), "compact");
  assert.equal(readPreference("declarack-page-size", storage), null);
});
