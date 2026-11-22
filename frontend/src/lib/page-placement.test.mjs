import test from "node:test";
import assert from "node:assert/strict";
import { pageLink, resolvePage } from "./page-placement.mjs";
const pages = [
  { id: "global" },
  { id: "prod" },
  { id: "both" },
  { id: "legacy" },
];
const environments = [
  { id: "root", pages: ["global", "both"] },
  { id: "production", pages: ["prod", "both"] },
  { id: "staging", pages: ["both"] },
];
test("root routes require root membership", () => {
  assert.equal(resolvePage(pages, environments, "prod"), null);
  assert.equal(resolvePage(pages, environments, "global").id, "global");
  assert.equal(resolvePage(pages, environments, "legacy"), null);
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
  assert.equal(pageLink("both"), "#/environments/root/pages/both");
});
