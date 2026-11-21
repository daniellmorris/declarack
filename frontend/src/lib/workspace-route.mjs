export const link = (target, feature, item) =>
  "#/" +
  [target, feature, item]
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
