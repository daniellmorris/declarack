// Pure configuration binding shared by the browser demo and composition tests.
export function composePages(config, installed, fail) {
  if ("features" in config)
    fail("Use views and pages; features is not supported.");
  const views = { ...installed.views, ...config.views };
  const defaults = Object.fromEntries(
    Object.entries(views).map(([id, view]) => [
      id,
      {
        title: view.title,
        blocks: [{ id: "main", type: "view", view: id, target: "$target" }],
      },
    ]),
  );
  const definitions = { ...defaults, ...installed.pages, ...config.pages };
  const enabled = Object.fromEntries(
    Object.keys(config.targets || {}).map((id) => [id, new Set()]),
  );
  const bind = (definition, owner) => {
    const page = structuredClone(definition);
    const visit = (blocks) => {
      for (const block of blocks || []) {
        if (block.target === "$target") block.target = owner;
        if (block.type === "group") visit(block.blocks);
        if (block.type === "form") block.target ??= owner;
        if (block.type === "form" && !enabled[block.target])
          fail("Form block requires a configured target.");
        if (block.type === "view") {
          block.target ??= owner;
          if (!enabled[block.target] || !views[block.view])
            fail("View block requires a configured target and view.");
          enabled[block.target].add(block.view);
          block.title ??= views[block.view].title;
        }
      }
    };
    visit(page.blocks);
    for (const source of Object.values(page.sources || {}))
      if (source.target === "$target") source.target = owner;
    return page;
  };
  const bound = Object.fromEntries(
    Object.entries(config.targets || {}).map(([id, target]) => {
      if ("features" in target || "views" in target)
        fail("Enable pages on targets, not features/views.");
      const pages = target.pages === undefined ? [] : target.pages;
      if (!Array.isArray(pages) || new Set(pages).size !== pages.length)
        fail("Target pages must be unique IDs.");
      return [
        id,
        pages.map((key) => {
          if (!definitions[key]) fail("Unknown target page: " + key);
          return [key, bind(definitions[key], id)];
        }),
      ];
    }),
  );
  const globals = Object.entries(config.pages || {})
    .filter(([, page]) => {
      const hasTarget = (blocks = []) =>
        blocks.some(
          (block) =>
            block.target === "$target" ||
            (block.type === "group" && hasTarget(block.blocks)),
        );
      return (
        !hasTarget(page.blocks) &&
        !Object.values(page.sources || {}).some(
          (source) => source.target === "$target",
        )
      );
    })
    .map(([id, page]) => [id, bind(page)]);
  return { views, enabled, bound, globals };
}

export function viewBlocks(blocks) {
  return blocks.flatMap((block) =>
    block.type === "group"
      ? viewBlocks(block.blocks)
      : block.type === "view"
        ? [block]
        : [],
  );
}

export function viewRoute(blocks, tail) {
  if (!tail.length) return null;
  if (tail[0] !== "views" || !tail[1] || tail.length > 4)
    return { error: true };
  const block = viewBlocks(blocks).find((block) => block.id === tail[1]);
  return block ? { block, item: tail[2], selection: tail[3] } : { error: true };
}

export function viewDestination(target, id, item) {
  const page =
    target?.pages?.find((page) => page.id === id) ||
    target?.pages?.find((page) =>
      viewBlocks(page.blocks).some(
        (block) => block.target === target.id && block.view === id,
      ),
    );
  if (!page) return { page: id, tail: [] };
  const blocks = viewBlocks(page.blocks).filter(
    (block) => block.target === target.id,
  );
  const block = blocks.find((block) => block.view === id) || blocks[0];
  return {
    page: page.id,
    tail: item !== undefined && block ? ["views", block.id, item] : [],
  };
}
