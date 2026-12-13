import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../..",
);
const scenes = JSON.parse(
  await fs.readFile(new URL("./scenes.json", import.meta.url), "utf8"),
);
if (process.argv.includes("--check")) {
  const outputs = new Set(scenes.map((s) => s.file));
  if (outputs.size !== scenes.length)
    throw Error("Duplicate screenshot output");
  const walk = async (dir) =>
    (
      await Promise.all(
        (await fs.readdir(dir, { withFileTypes: true })).map((e) =>
          e.isDirectory()
            ? walk(path.join(dir, e.name))
            : [path.join(dir, e.name)],
        ),
      )
    ).flat();
  for (const file of [
    ...(await walk(path.join(root, "docs"))),
    ...(await walk(path.join(root, "landing"))),
  ].filter((p) => /\.(md|html)$/.test(p))) {
    const text = await fs.readFile(file, "utf8");
    for (const match of text.matchAll(
      /(?:screenshots\/|assets\/)([\w-]+\.(?:png|jpg|webp))/g,
    )) {
      const destination = text
        .slice(match.index, match.index + 12)
        .startsWith("screenshots/")
        ? "docs/site/assets/screenshots/" + match[1]
        : "landing/assets/" + match[1];
      if (!outputs.has(destination))
        throw Error(`Missing capture plan: ${destination} in ${file}`);
    }
  }
  for (const scene of scenes) {
    if (
      !scene.id ||
      !scene.wait ||
      (!scene.file.startsWith("docs/site/assets/screenshots/") &&
        !scene.file.startsWith("landing/assets/"))
    )
      throw Error("Invalid scene");
    if (!(await fs.stat(path.join(root, scene.file))).size)
      throw Error("Empty screenshot " + scene.id);
  }
  console.log(
    `Screenshot coverage verified: ${scenes.length} planned public assets.`,
  );
  process.exit(0);
}
const { chromium } = await import("./node_modules/playwright/index.mjs");
const runtime = JSON.parse(await fs.readFile(process.argv[2], "utf8"));
const onlyIndex = process.argv.indexOf("--only"),
  only = onlyIndex < 0 ? null : new Set(process.argv[onlyIndex + 1].split(","));
for (const id of only || [])
  if (!scenes.some((scene) => scene.id === id))
    throw Error("Unknown screenshot ID: " + id);
const captured = new Set();
const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width: 1440, height: 1050 },
  deviceScaleFactor: 1,
  colorScheme: "dark",
  reducedMotion: "reduce",
});
const page = await context.newPage();
page.setDefaultTimeout(8000);
page.on("dialog", (d) => d.accept());
let csrf;
const role = (name, kind = "button") =>
  page.getByRole(kind, { name, exact: true });
const click = async (name, kind) => role(name, kind).click();
const wait = async (text) =>
  page
    .getByText(text, { exact: false })
    .filter({ visible: true })
    .first()
    .waitFor({ state: "visible" });
const api = async (route, body) => {
  const response = await context.request.fetch(
    runtime.base + "/api/v1/" + route,
    {
      method: body === undefined ? "GET" : "POST",
      data: body,
      headers: {
        "X-Declarack-Action": "1",
        ...(csrf ? { "X-Declarack-CSRF": csrf } : {}),
      },
    },
  );
  if (!response.ok())
    throw Error(
      `Fixture API ${route}: ${response.status()} ${await response.text()}`,
    );
  return response.json();
};
const control = async (flags) => {
  const response = await context.request.post(runtime.control, {
    data: flags,
    headers: { Authorization: "Bearer " + runtime.token },
  });
  if (!response.ok()) throw Error("Fixture control failed");
};
const goto = async (hash) => {
  await page.goto(runtime.base + "/" + hash);
};
async function capture(id, navigate = false) {
  const scene = scenes.find((s) => s.id === id);
  if (!scene) throw Error("Unknown scene " + id);
  if (navigate && scene.route)
    await page.goto(
      (scene.surface === "demo" ? runtime.demo : runtime.base) +
        "/" +
        scene.route,
    );
  await wait(scene.wait);
  if (!scene.scroll) await page.evaluate(() => window.scrollTo(0, 0));
  if (scene.scroll)
    await (
      typeof scene.scroll === "string"
        ? page.getByText(scene.scroll, { exact: true }).first()
        : page.getByLabel(scene.scroll.label, { exact: true })
    ).scrollIntoViewIfNeeded();
  await page.evaluate(() => document.fonts.ready);
  if (only && !only.has(id)) return;
  const viewport = page.viewportSize();
  if (scene.viewport) await page.setViewportSize(scene.viewport);
  try {
    await page.screenshot({
      path: path.join(root, scene.file),
      fullPage: scene.fullPage ?? false,
      animations: "disabled",
      ...(scene.file.endsWith(".jpg") ? { quality: 85 } : {}),
    });
  } finally {
    if (scene.viewport) await page.setViewportSize(viewport);
  }
  captured.add(id);
  console.log("Captured " + id);
}
try {
  await capture("login", true);
  ({ csrf_token: csrf } = await api("auth/login", {
    username: "admin",
    password: runtime.password,
  }));
  await page.reload();
  await capture("api-table", true);
  await capture("api-detail", true);
  await goto("#/environments/tutorial/targets/training/tutorial.apps");
  await wait("Catalog API");
  await page
    .getByRole("row")
    .filter({ hasText: "Catalog API" })
    .getByRole("button", { name: "Restart example app", exact: true })
    .click();
  await capture("api-confirm");
  await click("Confirm");
  await wait("completed");
  await capture("api-action-result");
  await goto("#/environments/tutorial/targets/training/tutorial.apps");
  await wait("Catalog API");
  await page.getByRole("checkbox", { name: "Select api", exact: true }).check();
  await page
    .getByRole("checkbox", { name: "Select worker", exact: true })
    .check();
  await click("Restart example app selected");
  await capture("api-bulk-review");
  await click("Cancel");
  await goto("#/environments/tutorial/targets/training/tutorial.apps/views/main/~new");
  await page.getByRole("combobox", { name: /Team/ }).selectOption("platform");
  await page.getByRole("combobox", { name: /Application/ }).selectOption("api");
  await capture("api-dependent-platform");
  await page.getByRole("combobox", { name: /Team/ }).selectOption("product");
  await wait("1 options loaded");
  await capture("api-dependent-reset");
  await capture("resource-selector", true);
  await page.getByRole("combobox", { name: /Team/ }).selectOption("product");
  await wait("Customer portal");
  await capture("resource-selector");
  await goto("#/environments/tutorial/targets/training/tutorial.apps");
  await wait("Catalog API");
  await page
    .getByRole("row")
    .filter({ hasText: "Catalog API" })
    .getByRole("button", { name: "Metrics", exact: true })
    .click();
  await click("Apply");
  await capture("inline-action-output");
  await capture("dashboard-healthy", true);
  await control({ staging_failed: true });
  await click("Refresh");
  await wait("1 target with load errors");
  await click("View targets with load errors");
  await capture("dashboard-partial-failure");
  await control({ staging_failed: false });
  await api("checks/tutorial-readiness/run", {});
  await capture("checks-list", true);
  await capture("checks-healthy", true);
  await control({ training_failed: true });
  await api("checks/tutorial-readiness/run", {});
  await page.reload();
  await capture("checks-first-failure");
  await api("checks/tutorial-readiness/run", {});
  await page.reload();
  await capture("checks-failing");
  await control({ training_failed: false });
  await api("checks/tutorial-readiness/run", {});
  await page.reload();
  await capture("checks-recovered");
  await click("Pause");
  await capture("checks-paused");
  await click("Resume");
  // Settings sequences continue below.
  await capture("settings-overview-desktop", true);
  await capture("settings-overview-mobile", true);
  await capture("connection-editor", true);
  await capture("database-configuration", true);
  await page
    .getByLabel("Configuration source", { exact: true })
    .selectOption("20-checks.yaml");
  const editor = page.locator("main textarea").last();
  await editor.fill(
    "# Readiness check for the training API\n" + (await editor.inputValue()),
  );
  await capture("config-edit");
  await click("Review & save file");
  await capture("config-review");
  await click("Save configuration");
  await capture("config-saved");
  await click("Activate saved changes");
  await capture("config-reloaded");
  await capture("database-history", true);
  await page.locator("main select").first().selectOption("20-checks.yaml");
  await page
    .getByLabel("Saved revision", { exact: true })
    .selectOption({ index: 1 });
  await wait("Changes from current saved configuration");
  await capture("database-history");
  await goto("#/settings");
  await wait("Database-managed configuration");
  await click("New file");
  await page
    .getByLabel("Relative file path", { exact: true })
    .fill("30-notes.yaml");
  await page.getByLabel("New file YAML", { exact: true }).fill("{}\n");
  await capture("config-new-file");
  await click("Cancel");
  await click("Example snippets");
  await page
    .getByLabel("Snippet category", { exact: true })
    .selectOption("Checks");
  await capture("config-snippets");
  await capture("credentials", true);
  await page
    .getByLabel("Select credential", { exact: true })
    .selectOption("example_ssh");
  await capture("credentials");
  await capture("administrators", true);
  await capture("roles", true);
  await capture("environment-editor", true);
  await page
    .getByLabel("Edit environment", { exact: true })
    .selectOption("~new");
  await page
    .getByLabel("Environment ID", { exact: true })
    .fill("training-fleet");
  await page
    .getByLabel("Environment display name", { exact: true })
    .fill("Training fleet");
  await page.getByLabel("targets: Training API", { exact: true }).check();
  await page.getByLabel("targets: Staging API", { exact: true }).check();
  await capture("environment-editor");
  await click("Validate & review changes");
  await capture("environment-editor-review");
  await click("Discard draft");
  await capture("integration-catalog", true);
  await click("Configure Custom HTTP API");
  await page.getByLabel("Target ID", { exact: true }).fill("training-copy");
  await page.getByLabel("Display name", { exact: true }).fill("Training copy");
  await page.getByLabel("API origin", { exact: true }).fill(runtime.training);
  await page.getByLabel("Resource endpoint", { exact: true }).fill("/apps");
  await page
    .getByLabel("Environment (optional)", { exact: true })
    .fill("tutorial");
  await capture("integration-fields");
  await click("Review configuration");
  await click("Test connection");
  await capture("integration-review");
  await click("Save integration");
  await capture("integration-saved");
  await goto("#/settings");
  await wait("Database-managed configuration");
  await click("Activate saved changes");
  await click("Test all connections");
  await capture("config-connections");
  // The static playground supplies isolated synthetic Docker/SSH inventories.
  await page.goto(runtime.demo);
  await capture("page-composition", true);
  await wait("Reset demo");
  await wait("Environments");
  await capture("root-environment", true);
  await capture("home-workspace", true);
  await page
    .getByRole("button", { name: "Show tasks for gateway", exact: true })
    .click();
  await capture("browser-demo");
  await capture("environment-fleet", true);
  await page
    .getByRole("button", { name: /Collect/ })
    .first()
    .click();
  await wait("Memory");
  await capture("environment-fleet");
  await capture("git-stack-source", true);
  await page.getByLabel("Stack name", { exact: false }).fill("example-web");
  await page.getByLabel("Compose source", { exact: false }).selectOption("git");
  await page
    .getByLabel("Git repository URL", { exact: false })
    .fill("https://github.com/example/compose-app.git");
  await page
    .getByLabel("Git branch, tag or commit", { exact: false })
    .fill("v1.2.0");
  await page
    .getByLabel("Compose path in repository", { exact: false })
    .fill("deploy/compose.yaml");
  await capture("git-stack-source");
  await goto("#/~checks/tutorial-readiness/~edit");
  await wait("Consecutive failures before alerting");
  await capture("check-setup");
  await goto("#/settings/~notifications/~new");
  await page.getByRole("combobox", {name:"Service",exact:true}).selectOption("apprise-slack");
  await click("Configure destination");
  await wait("Slack incoming webhook");
  await page.getByLabel("Destination ID", {exact:true}).fill("operations-slack");
  await page.getByLabel("Display name", {exact:true}).fill("Operations Slack");
  await page.getByLabel("Webhook token A (workspace)", {exact:true}).fill("T12345678");
  await page.getByLabel("Webhook token B", {exact:true}).fill("B12345678");
  await page.getByLabel("Webhook token C", {exact:true}).fill("abcdefghijklmnopqrstuvwxyz");
  await page.getByRole("heading", {name:"Slack incoming webhook",exact:true}).click();
  await capture("notification-setup");
  for (const id of only || scenes.map((scene) => scene.id))
    if (!captured.has(id)) throw Error("Scene was not captured: " + id);
  console.log(`Capture run completed (${captured.size} public assets).`);
} catch (error) {
  console.error(error.stack);
  console.error((await page.locator("body").innerText()).slice(0, 14000));
  await page.screenshot({
    path: "/tmp/declarack-capture-failure.jpg",
    fullPage: true,
  });
  process.exitCode = 1;
} finally {
  await browser.close();
}
