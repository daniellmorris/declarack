import {
  clone,
  configuration,
  fail,
  initialState,
  parse,
  publicConfig,
  stringify,
} from "./state.mjs";
import {
  previewNotification,
  templateContract,
} from "./notification-templates.mjs";
import {
  checkForm,
  checkOptions,
  checkReview,
  checkStatus,
} from "./checks.mjs";
import {
  notificationSetup,
  notificationSetupReview,
} from "./notification-setup.mjs";
import { operation } from "./operations.mjs";

const revision = (state) => `demo-${state.revision}`;
const activeRevision = (state) => `demo-${state.activeRevision}`;
const sameRevision = (state, body) => {
  if (body.revision !== revision(state))
    fail("Configuration changed. Read configuration again.", 409);
};
function settings(state) {
  return {
    config: configuration(state.files),
    yaml: stringify(configuration(state.files)),
    files: clone(state.files),
    revision: revision(state),
    active_revision: activeRevision(state),
    managed: true,
    local: true,
    editable: true,
    writable: true,
    reloadable: true,
    directory: true,
    pending_activation: state.revision !== state.activeRevision,
    source_path: "Browser demo (local only)",
    path: "Browser demo",
    provider: "demo",
    write_back: false,
    publishable: false,
  };
}
function draftFiles(state, body) {
  if (body.path) {
    if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]*\.ya?ml$/.test(body.path))
      fail("Use a YAML filename without directories.");
    const exists = state.files.some((f) => f.path === body.path);
    if (Boolean(body.existing) !== exists)
      fail("Configuration document changed.", 409);
    return exists
      ? state.files.map((f) =>
          f.path === body.path ? { path: f.path, yaml: body.yaml } : clone(f),
        )
      : [...clone(state.files), { path: body.path, yaml: body.yaml }];
  }
  return [{ path: "dashboard.yaml", yaml: body.yaml }];
}
async function digest(value) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(JSON.stringify(value)),
  );
  return [...new Uint8Array(bytes)]
    .map((x) => x.toString(16).padStart(2, "0"))
    .join("");
}
function changedEntries(before, after) {
  return {
    added: Object.keys(after)
      .filter((name) => !Object.hasOwn(before, name))
      .sort(),
    removed: Object.keys(before)
      .filter((name) => !Object.hasOwn(after, name))
      .sort(),
    changed: Object.keys(after)
      .filter(
        (name) =>
          Object.hasOwn(before, name) &&
          JSON.stringify(before[name]) !== JSON.stringify(after[name]),
      )
      .sort(),
  };
}
function compareText(before, after, oldLabel, newLabel) {
  return [
    "--- " + oldLabel,
    "+++ " + newLabel,
    ...before.split("\n").map((line) => "-" + line),
    ...after.split("\n").map((line) => "+" + line),
  ].join("\n");
}
function activationPreview(state, requested, includeDiff) {
  sameRevision(state, { revision: requested });
  const before = state.active,
    after = configuration(state.files);
  const sections = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .sort()
    .filter(
      (section) =>
        JSON.stringify(before[section]) !== JSON.stringify(after[section]),
    )
    .map((section) => ({
      section,
      ...changedEntries(before[section] || {}, after[section] || {}),
    }));
  const activeFiles = state.history.find(
    (entry) => entry.id === activeRevision(state),
  )?.files;
  const asDocuments = (files) =>
    Object.fromEntries(files.map((file) => [file.path, file.yaml]));
  const result = {
    active_revision: activeRevision(state),
    saved_revision: requested,
    saved_at: state.history.find((entry) => entry.id === requested)?.created,
    sections,
    documents: activeFiles
      ? changedEntries(asDocuments(activeFiles), asDocuments(state.files))
      : changedEntries({}, {}),
  };
  if (includeDiff) {
    const paths = [
      ...result.documents.added,
      ...result.documents.changed,
      ...result.documents.removed,
    ].sort();
    const sourceOnly = !sections.length && paths.length > 0;
    const source = (files) =>
      paths
        .filter((path) => Object.hasOwn(files, path))
        .map((path) => `# File ${path}\n${files[path]}`)
        .join("\n");
    const text = compareText(
      sourceOnly ? source(asDocuments(activeFiles)) : stringify(before),
      sourceOnly ? source(asDocuments(state.files)) : stringify(after),
      "Active configuration",
      "Saved configuration",
    );
    result[sourceOnly ? "source_diff" : "effective_diff"] = {
      text: text.slice(0, 50000),
      truncated: text.length > 50000,
    };
  }
  return result;
}
async function review(state, body) {
  sameRevision(state, body);
  const files = draftFiles(state, body),
    config = configuration(files);
  publicConfig(config);
  const old = configuration(state.files);
  const sections = [
    "targets",
    "views",
    "operations",
    "pages",
    "environments",
    "credentials",
  ].map((section) => ({
    section,
    ...changedEntries(old[section] || {}, config[section] || {}),
  }));
  const text = compareText(
    state.files.find((file) => file.path === body.path)?.yaml || "",
    body.yaml,
    "saved",
    "draft",
  );
  return {
    revision: revision(state),
    digest: await digest({ revision: revision(state), files }),
    path: body.path || "dashboard.yaml",
    existing: body.existing !== false,
    changed: JSON.stringify(files) !== JSON.stringify(state.files),
    warnings: [
      "Browser simulation: validation is limited to the demo schema. No Python adapters, commands or connections are executed. Do not enter real credentials.",
    ],
    sections,
    source_diff: { text },
    effective_diff: { text },
    merged_yaml: stringify(config),
    local: true,
    managed: true,
    save_label: "Save configuration",
  };
}
function references(config, id) {
  const refs = [];
  for (const [key, t] of Object.entries(config.targets || {})) {
    if (t.credential === id) refs.push("Target " + key);
    if (t.ssh_tunnel?.credential === id) refs.push("Tunnel " + key);
    if (t.git_credentials?.includes(id)) refs.push("Git " + key);
    if (Object.values(t.registry_credentials || {}).includes(id))
      refs.push("Registry " + key);
  }
  if (config.auth?.credential === id) refs.push("Login authentication");
  return refs;
}
export async function handle(state, path, method = "GET", body = {}) {
  if (path === "v1/auth/session" && method === "GET")
    return {
      authenticated: true,
      demo: true,
      user: { id: "demo", username: "demo", role: "admin", disabled: false },
    };
  if (path.startsWith("v1/users"))
    fail(
      "User management requires the real backend. This playground does not create login accounts.",
      409,
    );
  if (path === "v1/demo/reset" && method === "POST") {
    Object.assign(state, initialState());
    return { ok: true };
  }
  if (path === "v1/targets" && method === "GET")
    return publicConfig(state.active);
  if (path === "v1/settings/mcp" && method === "GET")
    return {
      available: false,
      tokens: [],
      message:
        "The browser demo cannot accept external MCP connections. Install Declarack to connect your assistant.",
    };
  if (path === "v1/settings" && method === "GET") return settings(state);
  const pending = path.match(
    /^v1\/settings\/activation-preview\/([^/]+)(\/diff)?$/,
  );
  if (pending && method === "GET")
    return activationPreview(
      state,
      decodeURIComponent(pending[1]),
      Boolean(pending[2]),
    );
  if (path === "v1/settings/review" && method === "POST")
    return review(state, body);
  if (path === "v1/settings/changes/save" && method === "POST") {
    const checked = await review(state, body);
    if (body.digest !== checked.digest)
      fail("The reviewed draft changed. Review it again.", 409);
    state.history.unshift({
      id: revision(state),
      created: Date.now() / 1000,
      reason: "Browser demo save",
      paths: state.files.map((f) => f.path),
      files: clone(state.files),
    });
    state.history = state.history.slice(0, 20);
    state.files = draftFiles(state, body);
    state.revision++;
    return {
      ...settings(state),
      path: body.path || "dashboard.yaml",
      ok: true,
      message: "Saved in this browser only.",
    };
  }
  if (path === "v1/settings/reload" && method === "POST") {
    sameRevision(state, body);
    const config = configuration(state.files);
    publicConfig(config);
    state.active = config;
    state.activeRevision = state.revision;
    return { ok: true, ...settings(state) };
  }
  if (path === "v1/settings/files/validate" && method === "POST") {
    await review(state, body);
    return { ok: true };
  }
  if (path === "v1/settings/validate" && method === "POST") {
    publicConfig(parse(body.yaml));
    return { ok: true };
  }
  const connection = path.match(
    /^v1\/settings\/connections\/([^/]+)(\/test)?$/,
  );
  if (connection && method === "GET" && !connection[2]) {
    const id = decodeURIComponent(connection[1]);
    const target = Object.hasOwn(state.active.targets || {}, id)
      ? state.active.targets[id]
      : null;
    if (!target) fail("Unknown active target.", 404);
    return {
      label: target.label || id,
      connection: target.connection,
      directory: true,
      sources: state.files
        .filter((file) => Object.hasOwn(parse(file.yaml)?.targets || {}, id))
        .map((file) => file.path)
        .sort(),
      pending_activation: state.revision !== state.activeRevision,
    };
  }
  if (method === "POST" && (path === "v1/settings/test" || connection?.[2]))
    fail(
      "Connection tests require a real Declarack backend. This demo never connects to targets.",
      409,
    );
  if (path === "v1/settings/export" && method === "GET")
    return {
      files: clone(state.files),
      yaml: stringify(configuration(state.files)),
      revision: revision(state),
    };
  if (path === "v1/settings/history" && method === "GET")
    return {
      supported: true,
      revisions: state.history.map(({ files: _files, ...rest }) => rest),
      limit: 20,
    };
  const history = path.match(/^v1\/settings\/history\/([^/]+)\/draft$/);
  if (history && method === "POST") {
    const entry = state.history.find((h) => h.id === history[1]);
    const file = entry?.files.find((f) => f.path === body.path);
    if (!file) fail("Snapshot unavailable.", 404);
    return {
      ...file,
      existing: state.files.some((f) => f.path === file.path),
      revision: revision(state),
    };
  }
  if (path === "v1/settings/notifications" && method === "GET")
    return {
      ...settings(state),
      editable: false,
      writable: false,
      files: state.files.map((f) => f.path),
      notifications: [],
      checks: Object.entries(configuration(state.files).checks || {}).map(
        ([id, check]) => ({
          id,
          title: check.title || id,
          notify: check.notify || [],
          notification_template: check.notification_template || {},
        }),
      ),
      template_defaults: configuration(state.files).notification_defaults || {},
      template_contract: clone(templateContract),
      template_owners: state.files
        .filter((file) =>
          Object.hasOwn(parse(file.yaml), "notification_defaults"),
        )
        .map((file) => file.path),
      demo: true,
    };
  if (path === "v1/notifications/preview" && method === "POST")
    return previewNotification(configuration(state.files), body);
  if (path === "v1/notifications" && method === "GET")
    return { destinations: [], deliveries: [] };
  if (
    path.startsWith("v1/notifications/") ||
    path.startsWith("v1/settings/notifications/")
  )
    fail("External notifications are disabled in the browser demo.", 403);
  if (path === "v1/settings/credentials" && method === "GET") {
    const config = configuration(state.files);
    return {
      ...settings(state),
      files: state.files.map((f) => f.path),
      credentials: Object.entries(config.credentials || {}).map(
        ([id, profile]) => ({
          id,
          profile,
          owners: state.files
            .filter((f) => Object.hasOwn(parse(f.yaml).credentials || {}, id))
            .map((f) => f.path),
          references: references(config, id),
        }),
      ),
    };
  }
  if (path === "v1/settings/credentials/review" && method === "POST") {
    sameRevision(state, body);
    const config = configuration(state.files),
      exists = Object.hasOwn(config.credentials || {}, body.id);
    if (!/^[a-zA-Z0-9_-]+$/.test(body.id)) fail("Use a stable credential ID.");
    if (Boolean(body.create) === exists)
      fail("Credential changed. Read credentials again.", 409);
    if (body.remove && references(config, body.id).length)
      fail("Remove credential references first.", 409);
    const owners = state.files.filter((f) =>
      Object.hasOwn(parse(f.yaml).credentials || {}, body.id),
    );
    if (owners.length > 1)
      fail("Consolidate this credential into one document.", 409);
    const path = owners[0]?.path || body.path || "15-credentials.yaml",
      source = state.files.find((f) => f.path === path);
    const document = source ? parse(source.yaml) : {};
    document.credentials ||= {};
    if (body.remove) delete document.credentials[body.id];
    else {
      if (!["ssh", "basic", "token"].includes(body.profile?.type))
        fail("Choose a credential type.");
      document.credentials[body.id] = clone(body.profile);
    }
    const draft = {
      revision: revision(state),
      path,
      existing: Boolean(source),
      yaml: stringify(document),
    };
    return {
      draft,
      review: await review(state, draft),
      remove: Boolean(body.remove),
    };
  }
  if (path === "v1/runs" && method === "GET")
    return { runs: clone(state.runs), limit: 100 };
  if (path === "v1/settings/notification-setup" && method === "GET")
    return notificationSetup(state, {}, settings(state));
  if (path === "v1/settings/notification-setup/form" && method === "POST") {
    sameRevision(state, body);
    return notificationSetup(state, body, settings(state));
  }
  if (path === "v1/settings/notification-setup/review" && method === "POST")
    return notificationSetupReview(state, body, revision(state), review);
  if (path.startsWith("v1/settings/checks") && method === "GET")
    return checkForm(
      state,
      { id: new URLSearchParams(path.split("?")[1]).get("id") },
      settings(state),
    );
  if (path === "v1/settings/checks/options" && method === "POST")
    return checkOptions(configuration(state.files), body);
  if (path === "v1/settings/checks/form" && method === "POST") {
    sameRevision(state, body);
    return checkForm(state, body, settings(state));
  }
  if (path === "v1/settings/checks/review" && method === "POST")
    return checkReview(state, body, revision(state), review);
  if (path === "v1/settings/checks/test" && method === "POST")
    fail(
      "Browser simulation: live probe tests require a connected Declarack server.",
    );
  if (path === "v1/checks" && method === "GET")
    return { checks: checkStatus(state), enabled: false };
  if (path.startsWith("v1/checks/") && method === "GET") {
    const check = checkStatus(state).find(
      (item) => item.id === decodeURIComponent(path.slice("v1/checks/".length)),
    );
    if (!check) fail("Unknown check.", 404);
    return { check, history: [] };
  }
  const match = path.match(/^v1\/targets\/([^/]+)\/operations\/([^/]+)\/run$/);
  if (match && method === "POST") {
    const result = operation(
      state,
      decodeURIComponent(match[1]),
      decodeURIComponent(match[2]),
      body,
    );
    return { result };
  }
  if (path === "v1/settings/integrations" && method === "GET")
    fail(
      "Adding connections requires the real backend. You can customize simulated targets in configuration.",
      501,
    );
  fail(
    "This API workflow is unavailable in the browser demo. No server was contacted.",
    501,
  );
}
