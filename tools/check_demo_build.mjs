// Check the emitted deployment artifacts, not just build-time environment flags.
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { resolve } from "node:path";
const root = resolve(import.meta.dirname, "..");
for (const [directory, demo] of [["dist", false], ["dist-demo", true]]) {
  const base = resolve(root, "frontend", directory);
  assert.equal((await readdir(base)).includes("demo-worker.js"), demo);
  const assets = await readdir(resolve(base, "assets"));
  const scripts = await Promise.all(assets.filter(p => p.endsWith(".js")).map(p => readFile(resolve(base, "assets", p), "utf8")));
  assert.equal(scripts.some(s => s.includes("Browser demo · Simulated infrastructure")), demo);
  assert.equal(scripts.some(s => s.includes(".serviceWorker.register(")), demo);
}
console.log("Demo worker is emitted and registered only by the demo build.");
