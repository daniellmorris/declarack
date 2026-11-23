export const link = (target, feature, item, environment) =>
  "#/" +
  [
    ...(environment ? ["environments", environment, "targets"] : []),
    target,
    feature,
    item,
  ]
    .filter((value) => value !== undefined)
    .map(encodeURIComponent)
    .join("/");

export function route(hash = location.hash) {
  try {
    if (hash.startsWith("#/"))
      return hash.slice(2).split("/").map(decodeURIComponent);
    const [section, action, id] = hash
      .slice(1)
      .split("/")
      .map(decodeURIComponent);
    return [
      "",
      action === "metrics" ? "host_metrics" : section,
      action === "new" ? "~new" : action === "metrics" ? undefined : id,
      action === "metrics" ? id : undefined,
    ];
  } catch {
    return [];
  }
}

// Keep target resource routes in their explicit environment, including detail URLs.
export function workspaceRoute(hash = location.hash) {
  const parts = route(hash);
  if (parts[0] === "environments" && parts[2] === "targets")
    return { environmentId: parts[1], parts: parts.slice(3) };
  return {
    environmentId: parts[0] === "environments" ? parts[1] : undefined,
    parts,
  };
}
