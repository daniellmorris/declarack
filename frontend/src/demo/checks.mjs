import seed from "./seed.json" with { type: "json" };
import { clone, configuration, parse, stringify, fail } from "./state.mjs";

const provider = (target) =>
  target.connection === "docker_socket"
    ? target.swarm
      ? "docker_swarm"
      : "docker_standalone"
    : target.connection;
export function checkOptions(config, body) {
  if (body.kind === "targets")
    return Object.entries(config.targets || {}).map(([id, target]) => ({
      id,
      title: target.label || id,
    }));
  const target = config.targets?.[body.target];
  if (!target) fail("Choose a configured target.");
  const reads = new Set(
    Object.values({ ...seed.views, ...config.views }).flatMap((view) => [
      view.operation,
      view.selector?.operation,
      view.details?.operation,
    ]),
  );
  return [
    { id: "~connection", title: "Connection test" },
    ...Object.entries({ ...seed.operations, ...config.operations })
      .filter(([id, operation]) => {
        const binding = operation.bindings?.[provider(target)];
        return (
          binding &&
          (reads.has(id) || operation.check_safe === true) &&
          ["GET", "HEAD"].includes(binding.method || "GET")
        );
      })
      .map(([id, operation]) => ({ id, title: operation.title || id })),
  ];
}
export function checkForm(state, body, metadata) {
  const config = configuration(state.files),
    profile = config.checks?.[body.id];
  if (body.id && !profile) fail("Check no longer exists.", 404);
  const forms = { ...seed.configuration_forms, ...config.configuration_forms };
  if (!body.id && !body.target)
    return {
      ...metadata,
      form: clone(forms["checks-select"]),
      entry: { revision: metadata.revision },
      creating: true,
    };
  const target = profile?.target || body.target,
    operation =
      profile?.operation ||
      (body.operation === "~connection" ? null : body.operation);
  if (
    !checkOptions(config, { target }).some(
      (item) => item.id === (operation || "~connection"),
    )
  )
    fail("Choose an eligible check operation.");
  const owners = state.files.filter(
    (file) => parse(file.yaml).checks?.[body.id],
  );
  if (owners.length > 1)
    fail("Consolidate this check in one document in Settings before editing.");
  const definition = clone(forms["checks-edit"]),
    binding = { ...seed.operations, ...config.operations }[operation]
      ?.bindings?.[provider(config.targets[target])];
  if (operation && !seed.check_fields[operation])
    fail("Custom operation input forms require the real backend in this demo.");
  definition.fields.push(
    ...clone(
      seed.check_fields[operation]?.[provider(config.targets[target])] || [],
    ),
  );
  const destinations = Object.entries(config.notifications || {}).map(
    ([id, item]) => ({ id, title: item.title || id }),
  );
  const every = profile?.every;
  const interval =
    typeof every === "string"
      ? parseInt(every) * ({ s: 1, m: 60, h: 3600 }[every.at(-1)] || 1)
      : every;
  const entry = {
    ...profile,
    every: interval || 60,
    id: body.id || "",
    profile: profile || {},
    revision: metadata.revision,
    target,
    operation,
    has_operation: Boolean(operation),
    input_keys: Object.keys(binding?.inputs || {}),
    destinations,
    notify: profile?.notify || [],
    path: owners[0]?.path || "50-checks.yaml",
  };
  for (const [key, spec] of Object.entries(binding?.inputs || {}))
    entry["input_" + key] =
      profile?.inputs?.[key] ??
      spec.default ??
      { list: [], object: {}, boolean: false }[spec.type] ??
      "";
  return { ...metadata, form: definition, entry, creating: !body.id };
}
export async function checkReview(state, body, revision, review) {
  if (body.revision !== revision)
    fail("Configuration changed. Reopen check setup.", 409);
  const config = configuration(state.files),
    existing = Boolean(config.checks?.[body.id]);
  if (
    !/^[a-z][a-z0-9_.-]{0,79}$/.test(body.id) ||
    existing === Boolean(body.create)
  )
    fail("Check ID already exists or is invalid.");
  if (
    !checkOptions(config, { target: body.profile.target }).some(
      (item) => item.id === (body.profile.operation || "~connection"),
    )
  )
    fail("Choose an eligible check operation.");
  const owners = state.files.filter(
    (file) => parse(file.yaml).checks?.[body.id],
  );
  if (owners.length > 1)
    fail("Consolidate this check in one document in Settings before editing.");
  const path = owners[0]?.path || body.path,
    source = state.files.find((file) => file.path === path),
    document = source ? parse(source.yaml) : {};
  document.checks = { ...document.checks, [body.id]: body.profile };
  const draft = {
    revision,
    path,
    existing: Boolean(source),
    yaml: stringify(document),
  };
  return {
    draft,
    review: await review(state, draft),
    changes: {
      before: config.checks?.[body.id],
      after: body.profile,
      warnings: [
        "Browser simulation only. Saving and activation do not start a scheduler or send alerts.",
      ],
    },
  };
}
export function checkStatus(state) {
  return Object.entries(state.active.checks || {}).map(([id, profile]) => ({
    ...profile,
    id,
    title: profile.title || id,
    every: profile.every || 60,
    state: "paused",
    paused: true,
    enabled: false,
    failures: 0,
    successes: 0,
    message: "Browser simulation: scheduled probes and alerts are disabled.",
  }));
}
