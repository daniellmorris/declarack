import test from "node:test";
import assert from "node:assert/strict";
import { pageLink, resolvePage } from "./page-placement.mjs";
const pages = [
  { id: "global", top_level: true },
  { id: "prod", top_level: false },
  { id: "both", top_level: true },
  { id: "legacy" },
];
const environments = [
  { id: "production", pages: ["prod", "both"] },
  { id: "staging", pages: ["both"] },
];
test("global pages exclude environment-only definitions and preserve legacy defaults", () => {
  assert.equal(resolvePage(pages, environments, "prod"), null);
  assert.equal(resolvePage(pages, environments, "global").id, "global");
  assert.equal(resolvePage(pages, environments, "legacy").id, "legacy");
});
test("environment routes require explicit membership and keep shared page definitions", () => {
  assert.equal(
    resolvePage(pages, environments, "prod", "production").id,
    "prod",
  );
  assert.equal(resolvePage(pages, environments, "prod", "staging"), null);
  assert.equal(resolvePage(pages, environments, "global", "production"), null);
  assert.equal(resolvePage(pages, environments, "prod", "missing"), null);
  assert.equal(resolvePage(pages, environments, "both", "staging"), pages[2]);
});
test("links preserve environment context with encoded IDs", () => {
  assert.equal(
    pageLink("prod", "production"),
    "#/environments/production/pages/prod",
  );
  assert.equal(pageLink("both"), "#/~pages/both");
});
