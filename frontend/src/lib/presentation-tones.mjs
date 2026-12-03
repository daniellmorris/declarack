const tones = new Set([
  "default",
  "success",
  "active",
  "warning",
  "destructive",
  "info",
  "muted",
]);
export function toneName(value) {
  return value === "active"
    ? "success"
    : tones.has(value) && value !== "default"
      ? value
      : undefined;
}
export async function resolveTone(value, data, evaluate) {
  if (!value) return undefined;
  return tones.has(value) ? value : evaluate(value, data);
}
