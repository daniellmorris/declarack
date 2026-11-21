import jsonata from "jsonata";
export const at = (object, path) =>
  path?.split(".").reduce((value, part) => value?.[part], object);
export const array = (value) =>
  value == null ? [] : Array.isArray(value) ? value : [value];
export async function evaluate(query, data) {
  return jsonata(query).evaluate(data);
}
export function display(value) {
  if (value == null || value === "") return "—";
  if (typeof value === "object")
    return Array.isArray(value) &&
      value.every((item) => typeof item !== "object")
      ? value.join(", ") || "—"
      : JSON.stringify(value);
  return String(value);
}
