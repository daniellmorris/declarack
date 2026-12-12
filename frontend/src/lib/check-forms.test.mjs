import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parse } from "yaml";
import { evaluate } from "./view-values.mjs";
import { normalizeForm } from "./workflow-values.mjs";
const forms = parse(
  readFileSync(
    new URL("../../../backend/configuration/forms.yaml", import.meta.url),
    "utf8",
  ),
);
const expression = forms["checks-edit"].actions[0].map.profile;
test("check form projection preserves templates and typed operation inputs", async () => {
  const result = await evaluate(expression, {
    entry: {
      target: "host",
      operation: "read",
      has_operation: true,
      input_keys: ["id", "count", "flag", "optional"],
      profile: { notification_template: { body: "custom" } },
    },
    form: {
      title: "Example",
      every: 60,
      failure_threshold: 2,
      recovery_threshold: 1,
      enabled: false,
      notify: ["slack"],
      healthy: "ready",
      input_id: "abc",
      input_count: 0,
      input_flag: false,
      input_optional: "",
    },
  });
  assert.deepEqual({ ...result.inputs }, { id: "abc", count: 0, flag: false });
  assert.deepEqual(result.notify, ["slack"]);
  assert.equal(result.notification_template.body, "custom");
  assert.equal(result.enabled, false);
});
test("connection forms omit operation-only settings and reject invalid schedules", async () => {
  const result = await evaluate(expression, {
    entry: { target: "host", has_operation: false, profile: {} },
    form: { title: "Connection", every: 60, notify: [] },
  });
  assert.equal(Object.hasOwn(result, "healthy"), false);
  assert.equal(Object.hasOwn(result, "inputs"), false);
  assert.ok(
    normalizeForm(forms["checks-edit"].fields, { every: 1 }).errors.every,
  );
});
