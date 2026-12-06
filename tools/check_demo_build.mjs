// Check the emitted deployment artifacts, not just build-time environment flags.
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { resolve } from "node:path";
const root = resolve(import.meta.dirname, "..");
const demoBase = process.env.DEMO_BASE_PATH || "/";
for (const [directory, demo] of [["dist", false], ["dist-demo", true]]) {
  const base = resolve(root, "frontend", directory);
  assert.equal((await readdir(base)).some(file => /^demo-worker-[\w-]+\.js$/.test(file)), demo);
  const assets = await readdir(resolve(base, "assets"));
  const scripts = await Promise.all(assets.filter(p => p.endsWith(".js")).map(p => readFile(resolve(base, "assets", p), "utf8")));
  const htmlSource = await readFile(resolve(base, "index.html"), "utf8");
  for (const source of [htmlSource, ...scripts]) {
    assert.ok(!/googletagmanager|google-analytics\.com|data-measurement-id|declarack-public-analytics/.test(source), "Analytics must only be added to the assembled public website");
  }
  assert.equal(scripts.some(s => s.includes("Browser demo · Simulated infrastructure")), demo);
  assert.equal(scripts.some(s => s.includes(".serviceWorker.register(")), demo);
  if (demo) {
    const html=await readFile(resolve(base,"index.html"),"utf8");
    assert.ok(html.includes(`src="${demoBase}assets/`), "Demo entry assets must use their deployment prefix");
    assert.ok(scripts.some(s=>s.includes(`${demoBase}demo-worker-`)), "Worker URL must use the demo deployment prefix");
  }
}
console.log("Demo worker is emitted and registered only by the demo build.");
