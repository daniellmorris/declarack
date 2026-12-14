import test from "node:test";
import assert from "node:assert/strict";
import jsonata from "jsonata";
import { readFile } from "node:fs/promises";
import { parse } from "yaml";
import {
  normalizeForm,
  initializeForm,
  mappedReset,
  changedPaths,
  workflowDefaults,
} from "./workflow-values.mjs";
const evaluate = (query, data) => jsonata(query).evaluate(data);
test("structured fields retain typed values and reject malformed or wrong-shaped JSON", () => {
  const fields = [
    { key: "labels", type: "json" },
    { key: "env", type: "json", json_type: "array" },
  ];
  const result = normalizeForm(fields, {
    labels: '{"team":"ops"}',
    env: '["MODE=test"]',
  });
  assert.deepEqual(result.values, {
    labels: { team: "ops" },
    env: ["MODE=test"],
  });
  assert.deepEqual(result.errors, {});
  for (const invalid of ["{", "[]", "null", '{"limit":1e999}'])
    assert.ok(normalizeForm([fields[0]], { labels: invalid }).errors.labels);
});
test("initial mappings and provider defaults preserve nested inspect values and optional defaults", async () => {
  const definition = {
    fields: [{ key: "labels", type: "json" }],
    defaults: { env: [] },
    defaults_by_provider: { swarm: { driver: "overlay" } },
    initial: { image: "Spec.Image", labels: "Spec.Labels", env: "Spec.Env" },
  };
  const form = await initializeForm(
    definition,
    { ID: "id", Spec: { Image: "app:v1", Labels: { team: "ops" } } },
    "swarm",
    evaluate,
  );
  assert.equal(form.image, "app:v1");
  assert.deepEqual(form.labels, { team: "ops" });
  assert.deepEqual(form.env, []);
  assert.equal(form.driver, "overlay");
  assert.deepEqual(
    workflowDefaults({ fields: [{ key: "map", type: "json" }] }, "custom"),
    { map: {} },
  );
  const nullable = await initializeForm(
    definition,
    { Spec: { Labels: null } },
    "swarm",
    evaluate,
  );
  assert.deepEqual(nullable.labels, {});
  const params = await evaluate('{"image":form.image,"labels":form.labels}', {
    form,
  });
  assert.deepEqual(JSON.parse(JSON.stringify(params)), {
    image: "app:v1",
    labels: { team: "ops" },
  });
});
test("review reports nested additions removals and array replacements without changing input", () => {
  const before = { a: { one: 1, remove: true }, list: [1] },
    after = { a: { one: 2 }, list: [1, 2], added: false };
  assert.deepEqual(
    changedPaths(before, after).map((item) => item.path),
    ["$.a.one", "$.a.remove", "$.list", "$.added"],
  );
  assert.deepEqual(before, { a: { one: 1, remove: true }, list: [1] });
  assert.deepEqual(changedPaths(before, structuredClone(before)), []);
});
test("row editors preserve unknown collection properties and reject invalid keys and choices", () => {
  const fields = [
    { key: "labels", type: "key-value" },
    { key: "env", type: "string-list" },
    {
      key: "ports",
      type: "collection",
      item_fields: [
        {
          key: "port",
          type: "number",
          required: true,
          integer: true,
          min: 1,
          max: 65535,
        },
        {
          key: "protocol",
          type: "select",
          choices: { tcp: "TCP", udp: "UDP" },
        },
      ],
    },
  ];
  const form = {
    labels: [{ key: "team", value: "ops" }],
    env: ["MODE=prod"],
    ports: [{ port: 80, protocol: "tcp", future: "preserved" }],
  };
  assert.deepEqual(normalizeForm(fields, form), {
    values: { ...form, labels: { team: "ops" } },
    errors: {},
  });
  assert.ok(
    normalizeForm(fields, {
      ...form,
      labels: [
        { key: "x", value: "1" },
        { key: "x", value: "2" },
      ],
    }).errors.labels,
  );
  assert.ok(
    normalizeForm(fields, { ...form, ports: [{ port: 1.5, protocol: "tcp" }] })
      .errors.ports,
  );
  assert.ok(
    normalizeForm(fields, { ...form, ports: [{ port: 80, protocol: "bogus" }] })
      .errors.ports,
  );
});
test("source seeding omits nested identity without mutating its source", async () => {
  const source = {
    Id: "source",
    config: { name: "sample", identity: "omit", nested: { keep: true } },
  };
  const form = await initializeForm(
    {
      fields: [],
      seed: { expression: "config", omit: ["identity"] },
      initial: { source: "Id" },
    },
    source,
    "docker",
    evaluate,
  );
  assert.deepEqual(form, {
    name: "sample",
    nested: { keep: true },
    source: "source",
  });
  form.nested.keep = false;
  assert.equal(source.config.identity, "omit");
  assert.equal(source.config.nested.keep, true);
});

test("container operation changes preserve custom names and switch suggested defaults", async () => {
  const views = parse(
    await readFile(
      new URL("../../../backend/adapters/docker/views.yaml", import.meta.url),
      "utf8",
    ),
  ).views;
  const fields = views.containers.workflow_by_provider.docker_standalone.fields;
  const operation = fields.find(({ key }) => key === "mode");
  assert.ok(
    fields.indexOf(operation) < fields.findIndex(({ key }) => key === "name"),
  );

  const editor = {
    name: "original",
    copy_name: "original-copy",
    running: true,
  };
  const reset = (mode, name) =>
    mappedReset(
      operation,
      { entry: { editor }, form: { mode, name } },
      evaluate,
    );
  assert.equal((await reset("duplicate", editor.name)).name, editor.copy_name);
  assert.equal((await reset("replace", editor.copy_name)).name, editor.name);
  assert.equal((await reset("duplicate", "custom")).name, "custom");
  assert.equal((await reset("replace", "custom")).name, "custom");
});
