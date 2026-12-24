import {
  clone,
  definitions,
  fail,
  publicConfig,
  resourceSeed,
} from "./state.mjs";

const identity = (row) => row.ID || row.Id || row.Name;
export function operation(state, targetId, name, input) {
  name = name.replace(".node.raw", ".raw");
  const target = publicConfig(state.active).targets.find(
    (t) => t.id === targetId,
  );
  if (!target) fail("Unknown demo target.", 404);
  const binding = { ...definitions.operations, ...state.active.operations }[
    name
  ]?.bindings?.[target.provider];
  if (!binding) fail("Operation unavailable on this demo target.", 404);
  if (name.includes("terminal."))
    fail(
      "Interactive terminals are unavailable in the browser demo. No real hosts are connected.",
      409,
    );
  for (const [key, field] of Object.entries(binding.inputs || {})) {
    const value = input[key];
    if (value === undefined) {
      if (field.required !== false && !Object.hasOwn(field, "default"))
        fail(`Missing input: ${key}`);
      continue;
    }
    if (
      field.type === "integer" &&
      (!Number.isInteger(value) ||
        value < (field.min ?? -Infinity) ||
        value > (field.max ?? Infinity))
    )
      fail(`Invalid integer: ${key}`);
    if (field.type === "choice" && !field.choices.includes(value))
      fail(`Invalid choice: ${key}`);
  }
  const r = (state.resources[targetId] ||= resourceSeed(targetId));
  if (name.startsWith("compose.")) {
    if (name === "compose.credentials") return { items: [] };
    const label = "com.docker.compose.project";
    const members = (items, project) =>
      items.filter((item) => item.Labels?.[label] === project);
    const names = [
      ...new Set(
        [...r.containers, ...r.networks, ...r.volumes]
          .map((item) => item.Labels?.[label])
          .filter(Boolean),
      ),
    ].sort();
    const project = (projectName) => {
      const containers = members(r.containers, projectName);
      const counts = new Map();
      for (const container of containers)
        counts.set(container.State, (counts.get(container.State) || 0) + 1);
      return {
        name: projectName,
        status:
          [...counts]
            .map(([state, count]) => `${state}(${count})`)
            .join(", ") || "label-discovered",
        discovered: true,
        saved: false,
        type: "unavailable",
        configFiles: "",
        managementStatus: "Discovered only",
        sourceAvailability: "Not registered: simulated project inventory only",
      };
    };
    if (name === "compose.list") return { items: names.map(project) };
    if (["compose.resources", "compose.inspect"].includes(name)) {
      if (!names.includes(input.name))
        fail("Unknown simulated Compose project.", 404);
      if (name === "compose.inspect")
        return {
          ...project(input.name),
          yaml: "",
          sourceDependency:
            "No deployment source is registered in this simulated project.",
        };
      return clone({
        containers: members(r.containers, input.name),
        networks: members(r.networks, input.name),
        volumes: members(r.volumes, input.name),
      });
    }
    fail(
      "Compose source and lifecycle operations require a real backend. No infrastructure was contacted.",
      501,
    );
  }
  if (["swarm.tasks.list", "swarm.tasks.inspect"].includes(name)) {
    const rows = (
      name.endsWith("inspect")
        ? r.tasks.filter((task) => task.ID === input.id)
        : r.tasks
    ).map((task) => {
      const service = r.services.find(
        (service) => service.ID === task.ServiceID,
      );
      const node = r.nodes.find((node) => node.ID === task.NodeID);
      const ServiceName =
        service?.Spec.Name ||
        "Removed service · " + (task.ServiceID || "").slice(0, 12);
      const NodeName =
        node?.Description.Hostname ||
        (task.NodeID
          ? "Removed node · " + task.NodeID.slice(0, 12)
          : "Unassigned");
      return {
        ...clone(task),
        ServiceName,
        NodeName,
        TaskName:
          ServiceName +
          " · " +
          (task.Slot || NodeName) +
          " · " +
          task.ID.slice(0, 8),
        Image:
          task.Spec?.ContainerSpec?.Image ||
          service?.Spec.TaskTemplate?.ContainerSpec?.Image,
        ContextWarnings: [],
      };
    });
    if (name.endsWith("inspect") && !rows.length) fail("Task not found.", 404);
    return name.endsWith("inspect") ? rows[0] : rows;
  }
  if (name === "prometheus.targets.read")
    return {
      status: "success",
      data: {
        activeTargets: [
          {
            labels: { job: "swarm-a", instance: "swarm-a-manager:9323" },
            health: "up",
            scrapeUrl: "http://swarm-a-manager:9323/metrics",
            lastScrape: new Date().toISOString(),
            lastError: "",
          },
          {
            labels: { job: "swarm-b", instance: "swarm-b-manager:9323" },
            health: "up",
            scrapeUrl: "http://swarm-b-manager:9323/metrics",
            lastScrape: new Date().toISOString(),
            lastError: "",
          },
        ],
      },
    };
  if (name === "grafana.dashboards.read")
    return [
      {
        uid: "fleet",
        title: "Docker fleet overview",
        type: "dash-db",
        tags: ["docker", "demo"],
        url: "/d/fleet",
      },
      {
        uid: "hosts",
        title: "Host metrics",
        type: "dash-db",
        tags: ["ssh", "demo"],
        url: "/d/hosts",
      },
    ];
  if (name.startsWith("stacks.")) {
    const names = [
      ...new Set(
        r.services
          .map((s) => s.Spec.Labels?.["com.docker.stack.namespace"])
          .filter(Boolean),
      ),
    ];
    const entry = (name) => ({
      name,
      running: true,
      saved: true,
      type: "editor",
      yaml: "# Simulated Compose source\nservices:\n  web:\n    image: nginx:alpine\n",
      registryCredentials: [],
    });
    if (name === "stacks.list") return { items: names.map(entry) };
    if (name === "stacks.inspect" && names.includes(input.name))
      return entry(input.name);
    if (name === "stacks.credentials") return { items: [] };
    if (name === "stacks.resources")
      return {
        services: r.services.filter(
          (s) => s.Spec.Labels?.["com.docker.stack.namespace"] === input.name,
        ),
        tasks: [],
        networks: [],
        volumes: [],
        configs: [],
        secrets: [],
        errors: [],
      };
  }
  if (name === "overview.read")
    return {
      services: r.services.length,
      nodes: r.nodes.length,
      ready: r.nodes.filter((n) => n.Status.State === "ready").length,
      stacks: new Set(
        r.services.map((s) => s.Spec.Labels?.["com.docker.stack.namespace"]),
      ).size,
      behind: r.services.filter(
        (s) => s.ServiceStatus.RunningTasks < s.ServiceStatus.DesiredTasks,
      ).length,
      running: r.tasks.filter((t) => t.Status.State === "running").length,
      workloads: r.services.map((s) => ({
        id: s.ID,
        name: s.Spec.Name,
        running: s.ServiceStatus.RunningTasks,
        desired: s.ServiceStatus.DesiredTasks,
      })),
      members: r.nodes.map((n) => ({
        id: n.ID,
        name: n.Description.Hostname,
        role: n.Spec.Role,
        state: n.Status.State,
      })),
      recent_tasks: r.tasks.map((task) => ({
        id: task.ID,
        service:
          r.services.find((s) => s.ID === task.ServiceID)?.Spec.Name ||
          "Removed service",
        node:
          r.nodes.find((n) => n.ID === task.NodeID)?.Description.Hostname ||
          "worker",
        state: task.Status.State,
        desired: task.DesiredState,
      })),
    };
  if (name === "host.metrics") {
    const sample = {
      sampledAt: new Date().toISOString(),
      cpu: 18.4,
      load: [0.4, 0.6, 0.5],
      memory: {
        MemTotal: 8589934592,
        MemAvailable: 6442450944,
        SwapTotal: 0,
        SwapFree: 0,
      },
      disk: { path: "/", total: 128849018880, available: 96636764160 },
      network: [{ name: "eth0", rx: 812400, tx: 453600 }],
      uptime: 862540,
      kernel: "6.12-demo",
    };
    return target.provider === "ssh"
      ? sample
      : {
          nodes: r.nodes
            .filter(
              (n) =>
                !input.node_id ||
                input.node_id === "all" ||
                input.node_id === n.ID,
            )
            .map((n) => ({
              node_id: n.ID,
              node_name: n.Description.Hostname,
              result: clone(sample),
            })),
        };
  }
  if (name === "ssh.info" || name === "ssh.command")
    return {
      text: "[SIMULATED] Demo host — no command was executed.\nLinux demo 6.12 x86_64\n",
    };
  if (name === "ssh.systemd.failed") return [];
  if (name === "docker.cleanup.list") return [];
  if (name.endsWith(".logs"))
    return {
      logs: "[SIMULATED] Application started\n[SIMULATED] Health check passed\n",
    };
  const kind = name.startsWith("swarm.")
    ? name.split(".")[1]
    : name.split(".")[0];
  const action = name.split(".").at(-1);
  const rows = r[kind];
  const [detailNode, detailId] =
    target.provider === "docker_swarm" &&
    ["containers.inspect", "networks.inspect"].includes(name)
      ? (input.id || "").split(":")
      : [];
  const id = detailId || input.id || input.name;
  const row = rows?.find((x) => identity(x) === id);
  if (name === "docker.disk_usage")
    return {
      Images: r.images,
      Containers: r.containers,
      Volumes: r.volumes,
      BuildCache: [],
      LayersSize: r.images.reduce((sum, x) => sum + x.Size, 0),
    };
  if (kind === "volumes" && ["list", "sizes"].includes(action)) {
    const items = r.volumes.map((x) => ({
      name: x.Name,
      driver: x.Driver,
      scope: x.Scope,
      node_id: target.provider === "docker_swarm" ? r.nodes[0].ID : "local",
      node_name: r.nodes[0].Description.Hostname,
      containers: [],
      size_bytes: action === "sizes" ? x.size_bytes : null,
      size_status: action === "sizes" ? "available" : "not_collected",
      sampled_at: action === "sizes" ? new Date().toISOString() : null,
    }));
    return target.provider === "docker_swarm"
      ? {
          nodes: [
            {
              node_id: r.nodes[0].ID,
              node_name: r.nodes[0].Description.Hostname,
              result: { items, warnings: [] },
            },
          ],
        }
      : { items, warnings: [] };
  }
  if (["configs", "secrets"].includes(kind) && action === "list")
    return {
      items: rows.map((x) => ({
        id: x.ID,
        name: x.Spec.Name,
        usedBy: [],
        created: x.CreatedAt,
      })),
    };
  if (["configs", "secrets"].includes(kind) && action === "inspect" && row)
    return {
      id: row.ID,
      name: row.Spec.Name,
      usedBy: [],
      created: row.CreatedAt,
      data: row.Spec.Data
        ? new TextDecoder().decode(
            Uint8Array.from(atob(row.Spec.Data), (c) => c.charCodeAt(0)),
          )
        : undefined,
      base64: row.Spec.Data,
    };
  if (
    action === "list" &&
    rows &&
    (["containers", "networks"].includes(kind) ||
      name === "images.node.list") &&
    target.provider === "docker_swarm"
  ) {
    return {
      nodes: r.nodes
        .filter(
          (n) =>
            input.node_id === "all" ||
            input.node_id === n.ID ||
            (input.node_id === "manager" && n.ID === r.nodes[0].ID),
        )
        .map((node) => {
          const record = {
            node_id: node.ID,
            node_name: node.Description.Hostname,
            manager_engine: node.ID === r.nodes[0].ID,
          };
          return {
            ...record,
            result: {
              items: clone(rows)
                .filter((_, rowIndex) =>
                  rows[rowIndex].node_id
                    ? rows[rowIndex].node_id === node.ID
                    : kind === "networks" ||
                      rowIndex % r.nodes.length === r.nodes.indexOf(node),
                )
                .map((item) => ({ ...item, ...record })),
            },
          };
        }),
    };
  }
  if (action === "list" && rows) return clone(rows);
  if (name === "swarm.services.containers")
    return {
      items: r.tasks
        .filter((t) => t.ServiceID === input.id)
        .map((t) => ({
          id: t.Status.ContainerStatus?.ContainerID,
          task_id: t.ID,
          node_id: t.NodeID,
          node: r.nodes.find((n) => n.ID === t.NodeID)?.Description.Hostname,
          state: t.Status.State,
          desired: t.DesiredState,
          slot: t.Slot,
          container_id: t.Status.ContainerStatus?.ContainerID,
          image: t.Spec?.ContainerSpec?.Image,
          updated: t.Status.Timestamp,
          error: t.Status.Err,
        })),
      errors: [],
    };
  if (action === "scale" && row) {
    row.Spec.Mode.Replicated.Replicas = input.replicas;
    row.ServiceStatus = {
      RunningTasks: input.replicas,
      DesiredTasks: input.replicas,
    };
    const previous = r.tasks.filter((t) => t.ServiceID === row.ID);
    r.tasks = r.tasks.filter((t) => t.ServiceID !== row.ID);
    r.tasks.push(
      ...Array.from({ length: input.replicas }, (_, i) => ({
        ...previous[i],
        ID: previous[i]?.ID || crypto.randomUUID().replaceAll("-", ""),
        ServiceID: row.ID,
        NodeID: r.nodes[i % r.nodes.length].ID,
        Slot: i + 1,
        Status: {
          State: "running",
          ContainerStatus: {
            ContainerID:
              previous[i]?.Status.ContainerStatus?.ContainerID ||
              crypto.randomUUID().replaceAll("-", ""),
          },
        },
        DesiredState: "running",
      })),
    );
    return clone(row);
  }
  if (action === "availability" && row) {
    row.Spec.Availability = input.availability;
    return clone(row);
  }
  if (action === "restart" && row) {
    row.Version = { Index: (row.Version?.Index || 0) + 1 };
    return { output: "[SIMULATED] Restart completed." };
  }
  if (
    ["start", "stop", "pause", "unpause", "kill"].includes(action) &&
    kind === "containers" &&
    row
  ) {
    row.State = {
      start: "running",
      stop: "exited",
      pause: "paused",
      unpause: "running",
      kill: "exited",
    }[action];
    row.Status =
      row.State === "running" ? "Up a few seconds (healthy)" : row.State;
    return null;
  }
  if (action === "remove" && row) {
    rows.splice(rows.indexOf(row), 1);
    if (kind === "services")
      r.tasks = r.tasks.filter((t) => t.ServiceID !== row.ID);
    return { output: "[SIMULATED] Resource removed." };
  }
  if (["inspect", "raw", "edit_info"].includes(action) && row) {
    const result = clone(row);
    if (detailId) {
      const node = r.nodes.find((item) => item.ID === detailNode);
      if (!node || (row.node_id && row.node_id !== detailNode))
        fail("Resource not found on this node.", 404);
      Object.assign(result, {
        node_id: node.ID,
        node_name: node.Description.Hostname,
        manager_engine: node.ID === r.nodes[0].ID,
      });
    }
    if (kind === "containers") {
      result.Name = row.Names?.[0];
      result.State = {
        Status: row.State,
        Running: row.State === "running",
        Health: { Status: "healthy", FailingStreak: 0, Log: [] },
      };
      result.Config = {
        Image: row.Image,
        Healthcheck: {
          Test: ["CMD", "wget", "--spider", "http://localhost/health"],
          Interval: 30000000000,
        },
      };
    }
    return result;
  }
  if (name === "containers.create" || name === "containers.node.create") {
    const created = {
      Id: crypto.randomUUID().replaceAll("-", ""),
      Names: ["/" + input.name],
      Image: input.image,
      State: "created",
    };
    if (target.provider === "docker_swarm")
      created.node_id = input.node_id || r.nodes[0].ID;
    rows.push(created);
    return clone(created);
  }
  if (
    action === "create" &&
    ["networks", "volumes", "configs", "secrets"].includes(kind)
  ) {
    const name = input.name;
    if (!name) fail("Name is required.");
    if (rows.some((x) => (x.Name || x.Spec?.Name) === name))
      fail("Name already exists.", 409);
    const created =
      kind === "volumes"
        ? {
            Name: name,
            Driver: input.driver || "local",
            Scope: "local",
            size_bytes: 0,
          }
        : kind === "networks"
          ? {
              Id: crypto.randomUUID().replaceAll("-", ""),
              Name: name,
              Driver: input.driver || "bridge",
              Scope: input.driver === "overlay" ? "swarm" : "local",
              ...(input.node_id ? { node_id: input.node_id } : {}),
              Containers: {},
            }
          : {
              ID: crypto.randomUUID().replaceAll("-", ""),
              Spec: {
                Name: name,
                ...(kind === "configs"
                  ? {
                      Data:
                        input.base64 ||
                        btoa(
                          Array.from(
                            new TextEncoder().encode(input.data || ""),
                            (byte) => String.fromCharCode(byte),
                          ).join(""),
                        ),
                    }
                  : {}),
              },
              CreatedAt: new Date().toISOString(),
            };
    rows.push(created);
    return clone(created);
  }
  if (name === "images.pull") {
    r.images.push({
      Id: "sha256:" + crypto.randomUUID().replaceAll("-", ""),
      RepoTags: [input.reference],
      Size: 33554432,
      Created: Math.floor(Date.now() / 1000),
      Containers: 0,
    });
    return {
      output:
        "[SIMULATED] Image added to the browser inventory. No image was downloaded.",
    };
  }
  if (
    name.endsWith(".children") ||
    (name.includes(".tasks") && action === "list")
  )
    return clone(r.tasks);
  fail(
    `Operation ${name} is not simulated yet. No infrastructure was contacted.`,
    501,
  );
}
