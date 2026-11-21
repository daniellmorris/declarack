const text = (value) =>
  value == null
    ? ""
    : typeof value === "object"
      ? JSON.stringify(value)
      : String(value);
export function filterRows(rows, search, filters = {}) {
  const query = search.trim().toLocaleLowerCase();
  return rows.filter(
    (row) =>
      (!query ||
        row.cells.some((value) =>
          text(value).toLocaleLowerCase().includes(query),
        )) &&
      Object.entries(filters).every(
        ([key, value]) => !value || String(row.filters?.[key] ?? "") === value,
      ),
  );
}
export function csvText(columns, rows) {
  // CSV is intended for spreadsheets: neutralize executable formula prefixes.
  const cell = (value) =>
    '"' +
    (typeof value === "string"
      ? value.replace(/^[\s\u0000-\u001f]*[=+@-]/, (match) => "'" + match)
      : text(value)
    ).replaceAll('"', '""') +
    '"';
  return (
    "\uFEFF" +
    [
      columns.map((column) => cell(column.label)).join(","),
      ...rows.map((row) =>
        columns.map((column) => cell(row.cells[column.index])).join(","),
      ),
    ].join("\r\n")
  );
}
export function exportText(format, columns, rows) {
  return format === "csv"
    ? csvText(columns, rows)
    : JSON.stringify(
        rows.map((row) => row.entry),
        null,
        2,
      );
}
export function rowKey(row, path) {
  const value = path
    ?.split(".")
    .reduce((value, part) => value?.[part], row.entry);
  return typeof value === "string" || Number.isSafeInteger(value)
    ? String(value)
    : "";
}
