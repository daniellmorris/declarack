import test from "node:test";
import assert from "node:assert/strict";
import { initialState, configuration, publicConfig, parse } from "./state.mjs";
import { handle } from "./api.mjs";
const run = (state, target, operation, body = {}) =>
  handle(
    state,
    `v1/targets/${target}/operations/${operation}/run`,
    "POST",
    body,
  ).then((v) => v.result);

test("real renderer definitions expose two isolated Swarms and standalone Docker", async () => {
  const state = initialState(),
    publicValue = await handle(state, "v1/targets");
  assert.equal(publicValue.targets.length, 6);
  const services = await run(state, "swarm_a", "swarm.services.list"),
    id = services[0].ID;
  await run(state, "swarm_a", "swarm.services.scale", { id, replicas: 7 });
  assert.equal(
    (await run(state, "swarm_a", "swarm.services.list"))[0].ServiceStatus
      .RunningTasks,
    7,
  );
  assert.equal(
    (await run(state, "swarm_b", "swarm.services.list"))[0].ServiceStatus
      .RunningTasks,
    2,
  );
  assert.equal(
    (await run(state, "swarm_a", "overview.read")).workloads[0].desired,
    7,
  );
  await assert.rejects(
    run(state, "swarm_a", "swarm.services.scale", { id, replicas: -1 }),
    /Invalid integer/,
  );
});
test("container lifecycle and volume-size collection use existing response contracts", async () => {
  const state = initialState(),
    containers = await run(state, "docker", "containers.list");
  await run(state, "docker", "containers.stop", {
    id: containers[0].Id,
    timeout: 10,
  });
  assert.equal(
    (await run(state, "docker", "containers.list"))[0].State,
    "exited",
  );
  assert.equal(
    (await run(state, "docker", "volumes.sizes")).items[0].size_status,
    "available",
  );
  assert.equal(
    (await run(state, "swarm_a", "volumes.list", { node_id: "all" })).nodes[0]
      .result.items.length,
    2,
  );
});
test("configuration review binds saves to the exact draft and activation is separate", async () => {
  const state = initialState(),
    before = await handle(state, "v1/settings"),
    config = configuration(state.files);
  config.targets.swarm_a.label = "My demo cluster";
  const { stringify } = await import("yaml");
  const body = {
    revision: before.revision,
    path: "dashboard.yaml",
    existing: true,
    yaml: stringify(config),
  };
  const review = await handle(state, "v1/settings/review", "POST", body);
  await assert.rejects(
    handle(state, "v1/settings/changes/save", "POST", {
      ...body,
      yaml: body.yaml + "\n# changed",
      digest: review.digest,
    }),
    /reviewed draft changed/,
  );
  await handle(state, "v1/settings/changes/save", "POST", {
    ...body,
    digest: review.digest,
  });
  assert.equal(
    publicConfig(state.active).targets[0].label,
    "Production Swarm A",
  );
  const saved = await handle(state, "v1/settings");
  assert.equal(saved.pending_activation, true);
  await handle(state, "v1/settings/reload", "POST", {
    revision: saved.revision,
  });
  assert.equal(publicConfig(state.active).targets[0].label, "My demo cluster");
  await assert.rejects(
    handle(state, "v1/settings/review", "POST", body),
    /Configuration changed/,
  );
  assert.equal(
    (await handle(state, "v1/settings/history")).revisions.length,
    1,
  );
});
test("activation preview shows all pending configuration without exposing values by default", async () => {
  const state = initialState();
  const file = state.files[0];
  const saved = await handle(state, "v1/settings", "GET");
  const yaml = file.yaml + "\n# Document-only update\n";
  const body = {
    path: file.path,
    existing: true,
    revision: saved.revision,
    yaml,
  };
  const reviewed = await handle(state, "v1/settings/review", "POST", body);
  const next = await handle(state, "v1/settings/changes/save", "POST", {
    ...body,
    digest: reviewed.digest,
  });
  const endpoint = "v1/settings/activation-preview/" + next.revision;
  const preview = await handle(state, endpoint);
  assert.equal(preview.active_revision, saved.revision);
  assert.deepEqual(preview.documents.changed, [file.path]);
  assert.equal(preview.effective_diff, undefined);
  assert.equal(preview.source_diff, undefined);
  const diff = await handle(state, endpoint + "/diff");
  assert.match(diff.source_diff.text, /\+# Document-only update/);
  await assert.rejects(
    handle(state, "v1/settings/activation-preview/" + saved.revision),
    /changed/,
  );
});
test("unhandled operations and real connection tests fail closed", async () => {
  const state = initialState();
  await assert.rejects(handle(state, "v1/missing"), /unavailable/);
  await assert.rejects(
    handle(state, "v1/settings/test", "POST", {}),
    /never connects/,
  );
  const connection = await handle(state, "v1/settings/connections/docker");
  assert.deepEqual(
    connection.sources,
    state.files.map((file) => file.path),
  );
  assert.equal(connection.connection, state.active.targets.docker.connection);
  await assert.rejects(
    handle(state, "v1/settings/connections/docker/test", "POST", {}),
    /never connects/,
  );
  await assert.rejects(
    run(state, "docker", "containers.terminal.open", {
      id: "a".repeat(64),
      shell: "/bin/sh",
      user: "",
    }),
    /terminals are unavailable/,
  );
});
test("reset removes saved documents and restores synthetic inventories", async () => {
  const state = initialState();
  state.resources.docker.containers = [];
  state.files.push({ path: "extra.yaml", yaml: "credentials: {}" });
  await handle(state, "v1/demo/reset", "POST", {});
  assert.equal(state.files.length, 1);
  assert.equal(state.resources.docker.containers.length, 3);
});
test("configuration rejects duplicate YAML keys and prototype pollution", () => {
  assert.throws(() => parse("targets: {}\ntargets: {}"));
  assert.throws(
    () => configuration([{ yaml: "__proto__: {polluted: true}" }]),
    /Unsupported/,
  );
  assert.equal({}.polluted, undefined);
});

test("multi-target pages satisfy the existing JSONata renderer contract", async () => {
  const state = initialState(),
    page = publicConfig(state.active).pages[0];
  const { mapPageMetric, pageContext } = await import("../lib/custom-page.mjs");
  const { default: jsonata } = await import("jsonata");
  const sources = Object.fromEntries(
    await Promise.all(
      Object.entries(page.sources).map(async ([id, source]) => [
        id,
        {
          state: "ready",
          result: await run(
            state,
            source.target,
            source.operation,
            source.inputs,
          ),
        },
      ]),
    ),
  );
  const mapped = await mapPageMetric(
    page.blocks.find((block) => block.type === "group").blocks[0],
    pageContext(sources),
    (expression, data) => jsonata(expression).evaluate(data),
  );
  assert.equal(mapped.state, "ready");
  assert.equal(mapped.value, 8);
  assert.equal(page.blocks.find((block) => block.type === "table").limit, 8);
  assert.equal(page.blocks.filter((block) => block.type === "chart").length, 1);
  const { chartData } = await import("../lib/chart-data.mjs");
  const context = pageContext(sources);
  const evaluate = (expression, data) => jsonata(expression).evaluate(data);
  const chart = await chartData(
    page.blocks.find((b) => b.type === "chart"),
    context,
    evaluate,
  );
  assert.equal(chart.points.length, 2);
  assert.ok(chart.available);
  const table = page.blocks.find((b) => b.type === "table");
  assert.equal(table.exports, false);
  const services = await evaluate(table.rows, context);
  let taskCount = 0;
  for (const parent of services) {
    const raw = await evaluate(table.children.rows, { ...context, parent });
    const tasks = raw == null ? [] : Array.isArray(raw) ? raw : [raw];
    assert.ok(tasks.every((task) => task.ServiceID === parent.ID));
    taskCount += tasks.length;
  }
  assert.equal(taskCount, sources.tasks_a.result.length);
});

test("document merge uses filename order and later lists replace earlier ones", () => {
  const merged = configuration([
    { path: "20.yaml", yaml: "targets: {docker: {views: [images]}}" },
    {
      path: "10.yaml",
      yaml: "targets: {docker: {label: Example, views: [containers]}}",
    },
  ]);
  assert.deepEqual(merged.targets.docker, {
    label: "Example",
    views: ["images"],
  });
});

test("every shipped demo inventory maps rows through the real table renderer", async () => {
  const state = initialState();
  const { mapTableRows } = await import("../lib/table-rows.mjs");
  const { default: jsonata } = await import("jsonata");
  for (const target of publicConfig(state.active).targets) {
    for (const feature of target.views) {
      const input = Object.hasOwn(feature.inputs, "node_id")
        ? { node_id: "all" }
        : {};
      const result = await run(state, target.id, feature.operation, input);
      if (feature.columns) {
        const rows = await mapTableRows(feature, result, (expression, data) =>
          jsonata(expression).evaluate(data),
        );
        assert.ok(
          rows.length,
          `${target.id}/${feature.id} should show example data`,
        );
      }
    }
  }
});

test("created config contents round-trip without pretending to expose secret contents", async () => {
  const state = initialState();
  const config = await run(state, "swarm_a", "configs.create", {
    name: "example-config",
    data: "Hello — demo",
    base64: "",
  });
  const inspected = await run(state, "swarm_a", "configs.inspect", {
    id: config.ID,
  });
  assert.equal(inspected.data, "Hello — demo");
  const secret = await run(state, "swarm_a", "secrets.inspect", {
    id: state.resources.swarm_a.secrets[0].ID,
  });
  assert.equal(secret.data, undefined);
});

test("subpath worker intercepts only its own API and leaves docs and other sites alone", async () => {
  const { apiRoute } = await import("./paths.mjs");
  const scope = "https://daniellmorris.com/declarack/demo/";
  assert.equal(
    apiRoute(scope + "api/v1/targets?refresh=1", scope),
    "v1/targets",
  );
  for (const url of [
    "https://daniellmorris.com/api/v1/targets",
    "https://daniellmorris.com/declarack/docs/api/v1/targets",
    scope + "api-neighbor/v1/targets",
    scope + "assets/main.js",
    "https://other.example/declarack/demo/api/v1/targets",
  ])
    assert.equal(apiRoute(url, scope), null);
  assert.equal(
    apiRoute("http://localhost:9083/api/v1/targets", "http://localhost:9083/"),
    "v1/targets",
  );
});

test("task views identify service attempts and nodes instead of displaying only IDs", async () => {
  const state = initialState();
  const tasks = await run(state, "swarm_a", "swarm.tasks.list");
  assert.ok(tasks.length);
  assert.ok(tasks[0].TaskName.includes(tasks[0].ServiceName));
  assert.ok(tasks[0].NodeName);
  assert.ok(tasks[0].Image);
  const detail = await run(state, "swarm_a", "swarm.tasks.inspect", {
    id: tasks[0].ID,
  });
  assert.equal(detail.TaskName, tasks[0].TaskName);
});

test("demo normalizes nested groups and rejects duplicate IDs across the page", () => {
  const state = initialState(),
    page = Object.values(state.active.pages)[0];
  const children = page.blocks.splice(0, 2);
  for (const child of children) delete child.layout;
  page.blocks.unshift({
    id: "stack",
    type: "group",
    layout: { span: 3 },
    blocks: children,
  });
  const group = publicConfig(state.active).pages[0].blocks[0];
  assert.equal(group.layout.columns, 1);
  assert.equal(group.blocks[0].layout.span, 1);
  page.blocks.push(structuredClone(children[0]));
  assert.throws(() => publicConfig(state.active), /unique block IDs/);
});

test("demo cached children normalize page size and reject operation-based expansion", () => {
  const state = initialState(),
    table = Object.values(state.active.pages)[0].blocks.find(
      (block) => block.type === "table",
    );
  table.row_id = "id";
  table.children = {
    title: "Items",
    rows: "[]",
    columns: [{ label: "Name", value: "name" }],
  };
  const normalized = publicConfig(state.active).pages[0].blocks.find(
    (block) => block.type === "table",
  );
  assert.equal(normalized.children.limit, 10);
  table.children.operation = "containers.list";
  assert.throws(
    () => publicConfig(state.active),
    /operations\/nested children/,
  );
});

test("demo rejects invalid response limits and export visibility settings", () => {
  for (const value of [0, 65, true, "16", null]) {
    const state = initialState();
    state.active.targets.prometheus.max_response_mib = value;
    assert.throws(() => publicConfig(state.active), /max_response_mib/);
  }
  const state = initialState();
  state.active.views["grafana.dashboards"].exports = "false";
  assert.throws(() => publicConfig(state.active), /exports must be boolean/);
});

test("management composition exposes typed forms and refreshes scoped destinations", async () => {
  const state = initialState();
  const publicValue = publicConfig(state.active);
  const page = publicValue.pages.find((page) => page.id === "management");
  const form = page.blocks.find((block) => block.type === "form");
  assert.equal(form.target, "docker");
  assert.equal(form.workflow.actions[0].inputs.id.type, "string");
  assert.deepEqual(form.refresh, ["inventory", "containers"]);
  const untouched = structuredClone(state.resources.swarm_a);
  const before = await run(state, "docker", "containers.list");
  const stopped = before.find((container) => container.State === "exited");
  const count = before.filter(
    (container) => container.State === "running",
  ).length;
  await run(state, "docker", "containers.start", { id: stopped.Id });
  const after = await run(state, "docker", "containers.list");
  assert.equal(
    after.filter((container) => container.State === "running").length,
    count + 1,
  );
  assert.deepEqual(state.resources.swarm_a, untouched);
});

test("notification templates preview defaults and overrides without delivery", async () => {
  const { readFile } = await import("node:fs/promises");
  const { previewNotification } = await import("./notification-templates.mjs");
  const cases = JSON.parse(
    await readFile(
      new URL(
        "../../../backend/tests/fixtures/notification_templates.json",
        import.meta.url,
      ),
      "utf8",
    ),
  );
  for (const entry of cases.valid) {
    const result = previewNotification(entry.config, entry.body);
    assert.equal(result.title, entry.title);
    assert.equal(result.body, entry.text);
    assert.equal(result.sample, true);
  }
  for (const body of cases.invalid)
    assert.throws(() => previewNotification({}, body), JSON.stringify(body));
  const state = initialState(),
    before = structuredClone(state);
  const catalog = await handle(state, "v1/settings/notifications");
  assert.equal(catalog.demo, true);
  assert.ok(catalog.template_contract.variables.check_url);
  const result = await handle(state, "v1/notifications/preview", "POST", {
    check: "demo-preview",
    state: "healthy",
    template: { title: "Demo {event}", body: "{check_url}" },
  });
  assert.equal(result.title, "Demo recovered");
  assert.match(result.body, /#\/~checks\/demo-preview/);
  assert.deepEqual(state, before);
  await assert.rejects(
    handle(state, "v1/notifications/destination/test", "POST", {}),
    /disabled/,
  );
});

test("stack inventory expands into services and scoped task/container rows", async () => {
  const state = initialState();
  const target = publicConfig(state.active).targets.find(
    (t) => t.id === "swarm_a",
  );
  const children = target.views.find((view) => view.id === "stacks").children;
  const { evaluate } = await import("../lib/view-values.mjs");
  const stacks = await run(state, target.id, "stacks.list");
  const stack = stacks.items.find((item) => item.name === "backend");
  const result = await run(state, target.id, children.operation, {
    name: await evaluate(children.inputs.name, stack),
  });
  const services = await evaluate(children.rows, result);
  assert.equal(services.length, 2);
  assert.ok(
    services.every(
      (service) =>
        service.Spec.Labels["com.docker.stack.namespace"] === stack.name,
    ),
  );
  const nested = children.children;
  const service = services[0];
  const tasks = await run(state, target.id, nested.operation, {
    id: await evaluate(nested.inputs.id, service),
  });
  assert.equal(tasks.items.length, service.ServiceStatus.DesiredTasks);
  assert.ok(tasks.items.every((task) => task.task_id && task.node));
  const taskIds = new Set(
    state.resources[target.id].tasks
      .filter((task) => task.ServiceID === service.ID)
      .map((task) => task.ID),
  );
  assert.ok(tasks.items.every((task) => taskIds.has(task.task_id)));
});

test("standalone Compose discovery expands exact project members and follows container state", async () => {
  const state = initialState();
  const target = publicConfig(state.active).targets.find(
    (t) => t.id === "docker",
  );
  assert.ok(target.pages.some((page) => page.id === "compose"));
  const children = target.views.find((view) => view.id === "compose").children;
  const projects = await run(state, target.id, "compose.list");
  assert.deepEqual(
    projects.items.map((project) => project.name),
    ["backups", "inventory"],
  );
  assert.ok(projects.items.every((project) => !project.saved));
  const result = await run(state, target.id, children.operation, {
    name: "inventory",
  });
  assert.equal(result.containers.length, 2);
  assert.ok(
    result.containers.some((container) => container.State === "exited"),
  );
  assert.ok(
    [...result.containers, ...result.volumes].every(
      (row) => row.Labels["com.docker.compose.project"] === "inventory",
    ),
  );
  const retained = await run(state, target.id, children.operation, {
    name: "backups",
  });
  assert.equal(retained.containers.length, 0);
  assert.equal(retained.volumes.length, 1);
  await run(state, target.id, "containers.stop", {
    id: result.containers.find((row) => row.State === "running").Id,
    timeout: 10,
  });
  assert.equal(
    (await run(state, target.id, "compose.list")).items.find(
      (project) => project.name === "inventory",
    ).status,
    "exited(2)",
  );
  await assert.rejects(
    run(state, target.id, "compose.resources", { name: "invent" }),
    /Unknown simulated/,
  );
  await assert.rejects(
    run(state, target.id, "compose.stop", {
      name: "inventory",
      digest: "simulated-review",
    }),
    /require a real backend/,
  );
});

test("browser demo explains MCP without issuing usable tokens", async () => {
  const state = initialState();
  const info = await handle(state, "v1/settings/mcp", "GET");
  assert.equal(info.available, false);
  assert.deepEqual(info.tokens, []);
  assert.match(info.message, /cannot accept external MCP/);
  await assert.rejects(() =>
    handle(state, "v1/settings/mcp/tokens", "POST", { name: "Not real" }),
  );
});

test("guided check forms review save and activate browser-only status", async () => {
  const state = initialState();
  const catalog = await handle(state, "v1/settings/checks");
  assert.equal(catalog.form.title, "Choose what to monitor");
  const form = await handle(state, "v1/settings/checks/form", "POST", {
    target: "docker",
    operation: "~connection",
    revision: catalog.revision,
  });
  assert.equal(form.entry.has_operation, false);
  const body = {
    id: "demo-created",
    create: true,
    path: "50-checks.yaml",
    revision: catalog.revision,
    profile: { target: "docker", every: 60, enabled: false },
  };
  const checked = await handle(
    state,
    "v1/settings/checks/review",
    "POST",
    body,
  );
  assert.equal(
    (await handle(state, "v1/checks")).checks.some(
      (item) => item.id === body.id,
    ),
    false,
  );
  const saved = await handle(state, "v1/settings/changes/save", "POST", {
    ...checked.draft,
    digest: checked.review.digest,
  });
  assert.equal(
    (await handle(state, "v1/checks")).checks.some(
      (item) => item.id === body.id,
    ),
    false,
  );
  await handle(state, "v1/settings/reload", "POST", {
    revision: saved.revision,
  });
  const status = await handle(state, "v1/checks/" + body.id);
  assert.equal(status.check.state, "paused");
  assert.match(status.check.message, /simulation/);
  const edit = await handle(state, "v1/settings/checks?id=" + body.id);
  assert.equal(edit.creating, false);
  await assert.rejects(
    handle(state, "v1/settings/checks/test", "POST", body),
    /live probe tests/,
  );
});

test("guided notification forms share provider definitions without exposing review secrets", async () => {
  const { evaluate } = await import("../lib/view-values.mjs");
  const state = initialState();
  const catalog = await handle(state, "v1/settings/notification-setup");
  const page = await handle(
    state,
    "v1/settings/notification-setup/form",
    "POST",
    { template: "apprise-slack", revision: catalog.revision },
  );
  const action = page.form.actions.find((item) => item.operation === "review");
  const profile = await evaluate(action.map.profile, {
    form: {
      label: "Lab",
      enabled: true,
      token_a: "T12345678",
      token_b: "B12345678",
      token_c: "abcdefghijklmnopqrstuvwxyz",
    },
  });
  const checked = await handle(
    state,
    "v1/settings/notification-setup/review",
    "POST",
    {
      id: "lab-slack",
      create: true,
      path: page.entry.path,
      revision: catalog.revision,
      profile,
    },
  );
  assert.match(checked.changes.after.url.value, /hidden/);
  assert.doesNotMatch(
    JSON.stringify(checked.changes),
    /abcdefghijklmnopqrstuvwxyz/,
  );
  assert.match(checked.draft.yaml, /slack:\/\//);
});
