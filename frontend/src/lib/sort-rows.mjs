const collator = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: "base",
});
const missing = (value) =>
  value == null ||
  value === "" ||
  (typeof value === "number" && Number.isNaN(value));
const text = (value) =>
  typeof value === "object" ? JSON.stringify(value) : String(value);

export function sortRows(rows, column, direction = "asc") {
  if (column == null) return rows;
  const sign = direction === "desc" ? -1 : 1;
  return [...rows].sort((a, b) => {
    const left = (a.sortValues || a.cells)[column];
    const right = (b.sortValues || b.cells)[column];
    // Unknown values remain at the bottom in either direction.
    if (missing(left) || missing(right))
      return Number(missing(left)) - Number(missing(right));
    const compared =
      typeof left === "number" && typeof right === "number"
        ? left - right
        : typeof left === "boolean" && typeof right === "boolean"
          ? Number(left) - Number(right)
          : collator.compare(text(left), text(right));
    return compared * sign;
  });
}
