import { composePages } from "../lib/page-composition.mjs";
import { validFormat } from "../lib/value-format.mjs";
import seed from "./seed.json" with { type: "json" };
import { parseDocument, stringify } from "yaml";

export const clone = (value) => structuredClone(value);
export function fail(message, status = 400) {
  throw Object.assign(new Error(message), { status });
}
export function parse(text) {
  if (typeof text !== "string" || text.length > 500000)
    fail("Provide a YAML document under 500 KB.");
  const document = parseDocument(text, { uniqueKeys: true });
  if (document.errors.length) fail(document.errors[0].message);
  const value = document.toJS({ maxAliasCount: 100 });
  if (!value || typeof value !== "object" || Array.isArray(value))
    fail("Configuration must be a mapping.");
  return value;
}
export function merge(left, right) {
  for (const [key, value] of Object.entries(right)) {
    if (["__proto__", "prototype", "constructor"].includes(key))
      fail("Unsupported configuration key.");
    left[key] =
      value && typeof value === "object" && !Array.isArray(value)
        ? merge(
            left[key] &&
              typeof left[key] === "object" &&
              !Array.isArray(left[key])
              ? left[key]
              : {},
            value,
          )
        : clone(value);
  }
  return left;
}
export function configuration(files) {
  return [...files]
    .sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0))
    .reduce((result, file) => merge(result, parse(file.yaml)), {});
}
export function publicConfig(config) {
  for (const target of Object.values(config.targets || {})) {
    if (!["docker_socket", "ssh", "http"].includes(target.connection))
      fail("Unsupported demo connection type.");
    const responseLimit =
      target.max_response_mib === undefined ? 2 : target.max_response_mib;
    if (
      target.connection === "http" &&
      (!Number.isInteger(responseLimit) ||
        responseLimit < 1 ||
        responseLimit > 64)
    )
      fail("HTTP max_response_mib must be an integer from 1 to 64.");
    if (target.credential && !config.credentials?.[target.credential])
      fail("Unknown credential profile.");
  }
  const operations = { ...seed.operations, ...config.operations };
  const composition = composePages(config, seed, fail);
  const definitions = composition.views;
  const targets = Object.entries(config.targets || {}).map(([id, target]) => {
    const provider =
      target.connection === "docker_socket"
        ? target.swarm
          ? "docker_swarm"
          : "docker_standalone"
        : target.connection === "ssh"
          ? "ssh"
          : "http";
    const views = [...composition.enabled[id]].map((key) => {
      const info = definitions[key];
      if (!info) fail(`Unknown feature: ${key}`);
      if ("exports" in info && typeof info.exports !== "boolean")
        fail("exports must be boolean.");
      const inputs = (name) => {
        const binding = operations[name]?.bindings?.[provider];
        if (!binding) fail(`Operation ${name} is unavailable for ${provider}.`);
        return binding.inputs || {};
      };
      const feature = {
        ...clone(info),
        id: key,
        inputs: inputs(info.operation),
        workflow: clone(info.workflow_by_provider?.[provider] || info.workflow),
        group: info.group_by_provider?.[provider] || info.group,
        manual: Boolean(info.manual || operations[info.operation]?.on_demand),
        actions: (info.actions || [])
          .filter((a) => operations[a.operation]?.bindings?.[provider])
          .map((a) => ({ ...clone(a), inputs: inputs(a.operation) })),
      };
      if (!operations[info.selector?.operation]?.bindings?.[provider])
        delete feature.selector;
      return feature;
    });
    return { id, label: target.label || id, provider, views };
  });
  if (!targets.length) fail("Keep at least one demo target configured.");
  function normalizePage([id, page]) {
    const sources = Object.fromEntries(
      Object.entries(page.sources || {}).map(([key, source]) => {
        if (!config.targets[source.target])
          fail(`Unknown page target: ${source.target}`);
        return [
          key,
          {
            ...clone(source),
            inputs: source.inputs || {},
            manual: Boolean(
              source.manual || operations[source.operation]?.on_demand,
            ),
          },
        ];
      }),
    );
    const refreshViews = new Set();
    const visit = (blocks) => {
      for (const block of blocks || []) {
        if (block.type === "view") refreshViews.add(block.id);
        if (block.blocks) visit(block.blocks);
      }
    };
    visit(page.blocks);
    if ([...refreshViews].some((id) => sources[id]))
      fail("View block IDs and source names must be distinct.");
    const defaults = Object.keys(sources);
    const dependencies = (item) => {
      const names = item.sources || defaults;
      if (names.some((key) => !sources[key]))
        fail("Page references an unknown source.");
      return names;
    };
    if (["cards", "panels", "charts", "wide"].some((key) => key in page))
      fail("Use the unified blocks layout for custom pages.");
    const layout = { columns: 12, gap: "normal", ...page.layout };
    if (
      !Number.isInteger(layout.columns) ||
      layout.columns < 1 ||
      layout.columns > 12 ||
      !["compact", "normal", "spacious"].includes(layout.gap)
    )
      fail("Invalid dashboard grid.");
    if (
      !Array.isArray(page.blocks) ||
      !page.blocks.length ||
      page.blocks.length > 64
    )
      fail("Provide 1–64 blocks.");
    const ids = new Set();
    function normalizeBlocks(items, grid, allowedSources, depth = 1) {
      if (!Array.isArray(items) || !items.length || depth > 4)
        fail("Provide group children within four block levels.");
      return items.map((block) => {
        if ("exports" in block && typeof block.exports !== "boolean")
          fail("exports must be boolean.");
        if (
          typeof block.id !== "string" ||
          !block.id ||
          ids.has(block.id) ||
          !["metric", "chart", "table", "group", "view", "form"].includes(
            block.type,
          ) ||
          ((block.type !== "group" || block.title !== undefined) &&
            (typeof block.title !== "string" || !block.title.trim()))
        )
          fail("Provide unique block IDs, titles and supported types.");
        ids.add(block.id);
        if (ids.size > 64) fail("At most 64 blocks including groups.");
        if (block.format !== undefined && !validFormat(block.format))
          fail("Invalid value format.");
        for (const column of block.columns || [])
          if (column.format !== undefined && !validFormat(column.format))
            fail("Invalid column format.");
        if (block.children !== undefined) {
          const child = block.children;
          if (
            block.type !== "table" ||
            typeof block.row_id !== "string" ||
            !block.row_id ||
            !child ||
            typeof child !== "object" ||
            Array.isArray(child) ||
            Object.keys(child).some(
              (key) =>
                ![
                  "title",
                  "rows",
                  "columns",
                  "row_tone",
                  "row_id",
                  "limit",
                  "identity",
                  "expand_label",
                ].includes(key),
            ) ||
            typeof child.title !== "string" ||
            !child.title.trim() ||
            typeof child.rows !== "string" ||
            !Array.isArray(child.columns) ||
            !child.columns.length
          )
            fail(
              "Cached child tables need row_id, title, rows and columns; operations/nested children are unavailable.",
            );
          if (
            !Number.isInteger(child.limit ?? 10) ||
            (child.limit ?? 10) < 1 ||
            (child.limit ?? 10) > 100
          )
            fail("Invalid child table limit.");
          for (const column of child.columns)
            if (
              !column ||
              typeof column.value !== "string" ||
              typeof column.label !== "string" ||
              Object.keys(column).some(
                (key) =>
                  ![
                    "label",
                    "value",
                    "sort_value",
                    "tone",
                    "badges",
                    "truncate",
                    "format",
                  ].includes(key),
              ) ||
              (column.format !== undefined && !validFormat(column.format))
            )
              fail("Invalid cached child column.");
          block = {
            ...block,
            children: { ...child, limit: child.limit ?? 10 },
          };
        }
        const placement = { span: grid.columns, ...block.layout };
        if (
          !Number.isInteger(placement.span) ||
          placement.span < 1 ||
          placement.span > grid.columns ||
          Object.keys(placement).some(
            (key) =>
              !(
                block.type === "group"
                  ? ["span", "min_height", "columns", "gap"]
                  : ["span", "min_height"]
              ).includes(key),
          ) ||
          (placement.min_height !== undefined &&
            (!Number.isInteger(placement.min_height) ||
              placement.min_height < 40 ||
              placement.min_height > 2000))
        )
          fail("Invalid dashboard block placement.");
        const names = block.sources || allowedSources;
        dependencies({ ...block, sources: names });
        if (names.some((name) => !allowedSources.includes(name)))
          fail("Child source is outside group scope.");
        if (block.type === "form") {
          const target = targets.find((target) => target.id === block.target);
          if (
            !target ||
            !block.workflow?.actions?.length ||
            !Array.isArray(block.workflow.fields || [])
          )
            fail("Invalid form block.");
          const actions = block.workflow.actions.map((action) => {
            const binding =
              operations[action.operation]?.bindings?.[target.provider];
            if (!binding) fail("Unavailable form operation.");
            return { ...clone(action), inputs: binding.inputs || {} };
          });
          if (
            !Array.isArray(block.refresh || []) ||
            (block.refresh || []).some(
              (name) => !sources[name] && !refreshViews.has(name),
            )
          )
            fail("Unknown refresh source.");
          return {
            ...clone(block),
            workflow: { ...clone(block.workflow), actions },
            layout: placement,
            sources: names,
          };
        }
        if (!["view", "group"].includes(block.type) && !names.length)
          fail("Data blocks require source dependencies.");
        if (block.type === "view") {
          const target = targets.find((target) => target.id === block.target);
          if (!target?.views.some((view) => view.id === block.view))
            fail("Unavailable view block.");
          if (
            !Array.isArray(block.refresh || []) ||
            (block.refresh || []).some(
              (name) => !sources[name] && !refreshViews.has(name),
            )
          )
            fail("Unknown refresh source.");
          return { ...clone(block), layout: placement, sources: names };
        }
        if (block.type === "group") {
          const inner = { columns: 1, gap: "normal", ...placement };
          if (
            !Number.isInteger(inner.columns) ||
            inner.columns < 1 ||
            inner.columns > 12 ||
            !["compact", "normal", "spacious"].includes(inner.gap)
          )
            fail("Invalid group grid.");
          return {
            ...clone(block),
            sources: names,
            layout: inner,
            blocks: normalizeBlocks(block.blocks, inner, names, depth + 1),
          };
        }
        if (
          block.type === "chart" &&
          ![
            "line",
            "area",
            "bar",
            "stacked_bar",
            "donut",
            "gauge",
            "progress",
            "sparkline",
          ].includes(block.chart)
        )
          fail("Unknown chart variant.");
        return {
          ...clone(block),
          sources: names,
          layout: placement,
          ...(block.type === "metric"
            ? {}
            : { limit: block.limit ?? (block.type === "table" ? 8 : 100) }),
        };
      });
    }
    const blocks = normalizeBlocks(page.blocks, layout, defaults);
    return {
      id,
      title: page.title,
      icon: page.icon,
      group: page.group,
      group_by_provider: page.group_by_provider,
      description: page.description || "",
      sources,
      layout,
      blocks,
      refresh_interval: page.refresh_interval || 0,
    };
  }
  const pages = composition.globals.map(normalizePage);
  for (const target of targets)
    target.pages = composition.bound[target.id].map(([id, definition]) => {
      const page = normalizePage([id, definition]);
      const first =
        page.blocks.length === 1 && page.blocks[0].type === "view"
          ? target.views.find((view) => view.id === page.blocks[0].view)
          : null;
      return {
        ...page,
        ...(first
          ? {
              icon: page.icon || first.icon,
              group: page.group_by_provider?.[target.provider] || page.group,
              manual: first.manual,
            }
          : {}),
      };
    });
  const environments = Object.entries({ root: {}, ...config.environments }).map(
    ([id, value]) => {
      const pagesHere =
        value.pages || (id === "root" ? pages.map((p) => p.id) : []);
      const targetIds = value.targets || [];
      if (targetIds.some((key) => !config.targets[key]))
        fail("Environment references an unknown target.");
      if (pagesHere.some((key) => !config.pages?.[key]))
        fail("Environment references an unknown page.");
      return {
        id,
        label: value.label || (id === "root" ? "Home" : id),
        targets: targetIds,
        pages: pagesHere,
        batches: [],
        navigation: value.navigation || [
          ...(id === "root"
            ? ["environments", "targets", "checks", "operations"].map(
                (item) => ({ item }),
              )
            : []),
          ...pagesHere.map((page) => ({ page })),
          ...(id === "root" ? [{ item: "settings" }] : []),
        ],
      };
    },
  );
  return {
    targets,
    pages,
    environments,
    batches: [],
    settings: true,
  };
}
export function initialState() {
  return {
    version: 1,
    files: [{ path: "dashboard.yaml", yaml: stringify(seed.config) }],
    active: clone(seed.config),
    revision: 1,
    activeRevision: 1,
    history: [],
    runs: [],
    resources: Object.fromEntries(
      Object.keys(seed.config.targets).map((id) => [id, resourceSeed(id)]),
    ),
  };
}
export function resourceSeed(id) {
  const resources = clone(seed.resources);
  resources.containers = [
    ...resources.containers,
    {
      Id: "a".repeat(64),
      Names: ["/inventory-api"],
      Image: "example/api:2.8.1",
      State: "running",
      Status: "Up 2 hours (healthy)",
      SizeRw: 12582912,
      Ports: [],
    },
    {
      Id: "b".repeat(64),
      Names: ["/nightly-backup"],
      Image: "alpine:3.21",
      State: "exited",
      Status: "Exited (0) 4 hours ago",
      SizeRw: 1048576,
      Ports: [],
    },
  ];
  resources.images = [
    {
      Id: "sha256:" + "c".repeat(64),
      RepoTags: ["alpine:3.21"],
      Size: 8388608,
      Created: 1735689600,
      Containers: 1,
    },
    {
      Id: "sha256:" + "d".repeat(64),
      RepoTags: ["example/api:2.8.1"],
      Size: 157286400,
      Created: 1735689600,
      Containers: 1,
    },
  ];
  resources.volumes = [
    {
      Name: "app-data",
      Driver: "local",
      Mountpoint: "/var/lib/docker/volumes/app-data/_data",
      Labels: {},
      Scope: "local",
      size_bytes: 268435456,
    },
    {
      Name: "backups",
      Driver: "local",
      Mountpoint: "/var/lib/docker/volumes/backups/_data",
      Labels: {},
      Scope: "local",
      size_bytes: 1610612736,
    },
  ];
  resources.configs = [
    {
      ID: "e".repeat(25),
      Spec: { Name: "nginx.conf", Data: btoa("server { listen 80; }") },
      CreatedAt: "2026-01-01T00:00:00Z",
    },
  ];
  resources.secrets = [
    {
      ID: "f".repeat(25),
      Spec: { Name: "database-password" },
      CreatedAt: "2026-01-01T00:00:00Z",
    },
  ];
  resources.nodes = resources.nodes.slice(0, 2);
  resources.tasks = resources.services.flatMap((service, index) =>
    Array.from({ length: service.ServiceStatus.DesiredTasks }, (_, slot) => ({
      ID: String(100 + index * 100 + slot).padStart(25, "0"),
      ServiceID: service.ID,
      NodeID: resources.nodes[slot % 2].ID,
      Slot: slot + 1,
      Status: {
        State:
          slot < service.ServiceStatus.RunningTasks ? "running" : "preparing",
        ContainerStatus:
          slot < service.ServiceStatus.RunningTasks
            ? {
                ContainerID: String(1000 + index * 100 + slot).padStart(
                  64,
                  "0",
                ),
              }
            : {},
      },
      DesiredState: "running",
    })),
  );
  resources.nodes.forEach((n, i) => {
    n.Description.Hostname = `${id}-${i ? "worker" : "manager"}`;
    n.Description.Engine = { EngineVersion: "27.5.1" };
    n.Description.Resources = { NanoCPUs: 4000000000, MemoryBytes: 8589934592 };
  });
  if (id === "docker") {
    for (const [container, project, service] of [
      [resources.containers[1], "inventory", "api"],
      [resources.containers[2], "inventory", "backup"],
    ])
      container.Labels = {
        "com.docker.compose.project": project,
        "com.docker.compose.service": service,
      };
    resources.volumes[0].Labels = { "com.docker.compose.project": "inventory" };
    resources.volumes[1].Labels = { "com.docker.compose.project": "backups" };
  }
  return resources;
}
export const definitions = seed;
export { stringify };
