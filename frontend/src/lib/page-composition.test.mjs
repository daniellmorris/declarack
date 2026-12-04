import assert from "node:assert/strict";
import test from "node:test";
import {
  composePages,
  viewBlocks,
  viewRoute,
  viewDestination,
} from "./page-composition.mjs";
const fail = (message) => {
  throw new Error(message);
};
const installed = { views: { items: { title: "Items" } }, pages: {} };

test("one reusable definition produces independently bound target pages", () => {
  const config = {
    targets: {
      production: { pages: ["items"] },
      staging: { pages: ["items"] },
    },
  };
  const result = composePages(config, installed, fail);
  assert.equal(result.bound.production[0][1].blocks[0].target, "production");
  assert.equal(result.bound.staging[0][1].blocks[0].target, "staging");
  assert.equal(installed.views.items.target, undefined);
  assert.equal(config.targets.production.views, undefined);
});

test("global composed pages enable only explicitly bound views", () => {
  const result = composePages(
    {
      targets: { production: { pages: [] }, staging: { pages: [] } },
      pages: {
        editorial: {
          title: "Editorial",
          blocks: [
            { id: "list", type: "view", view: "items", target: "production" },
          ],
        },
      },
    },
    installed,
    fail,
  );
  assert.deepEqual([...result.enabled.production], ["items"]);
  assert.deepEqual([...result.enabled.staging], []);
});

test("detail and workflow routes resolve an instance rather than a view name", () => {
  const blocks = [
    {
      id: "group",
      type: "group",
      blocks: [
        { id: "production", type: "view", view: "items", target: "prod" },
        { id: "staging", type: "view", view: "items", target: "stage" },
      ],
    },
  ];
  assert.equal(viewBlocks(blocks).length, 2);
  assert.equal(
    viewRoute(blocks, ["views", "staging", "~new"]).block.target,
    "stage",
  );
  assert.equal(
    viewRoute(blocks, ["views", "production", "record"]).item,
    "record",
  );
  assert.equal(viewRoute(blocks, ["views", "missing", "record"]).error, true);
  assert.equal(viewRoute(blocks, []), null);
});

test("removed feature and target-view contracts are rejected explicitly", () => {
  assert.throws(
    () => composePages({ features: {}, targets: {} }, installed, fail),
    /not supported/,
  );
  assert.throws(
    () =>
      composePages({ targets: { one: { views: ["items"] } } }, installed, fail),
    /Enable pages/,
  );
});

test("view links resolve a containing page even when its ID differs from the view", () => {
  const target = {
    id: "cms",
    pages: [
      {
        id: "editorial",
        blocks: [
          { id: "articles", type: "view", view: "content", target: "cms" },
        ],
      },
    ],
  };
  assert.deepEqual(viewDestination(target, "content", "one"), {
    page: "editorial",
    tail: ["views", "articles", "one"],
  });
  assert.deepEqual(viewDestination(target, "editorial"), {
    page: "editorial",
    tail: [],
  });
});

test("bound forms inherit their target and literal text does not mark a template", () => {
  const result = composePages(
    {
      targets: { one: { pages: ["edit"] } },
      pages: {
        edit: {
          title: "Edit",
          blocks: [{ id: "edit", type: "form", target: "$target" }],
        },
        literal: {
          title: "$target",
          blocks: [{ id: "items", type: "view", view: "items", target: "one" }],
        },
      },
    },
    installed,
    fail,
  );
  assert.equal(result.bound.one[0][1].blocks[0].target, "one");
  assert.equal(result.globals[0][0], "literal");
  const inherited = composePages(
    {
      targets: { one: { pages: ["edit"] } },
    },
    {
      ...installed,
      pages: {
        edit: { title: "Edit", blocks: [{ id: "edit", type: "form" }] },
      },
    },
    fail,
  );
  assert.equal(inherited.bound.one[0][1].blocks[0].target, "one");
});
