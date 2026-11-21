import jsonata from "jsonata";
function checkFinite(value) {
  if (typeof value === "number" && !Number.isFinite(value))
    throw new Error("JSON numbers must be finite.");
  if (value && typeof value === "object")
    for (const child of Object.values(value)) checkFinite(child);
}
export const structuredTypes = [
  "json",
  "key-value",
  "string-list",
  "collection",
];
const arrayField = (field) =>
  ["string-list", "collection"].includes(field.type) ||
  field.json_type === "array";
export function workflowDefaults(definition, provider) {
  return {
    ...Object.fromEntries(
      definition.fields
        .filter((field) => structuredTypes.includes(field.type))
        .map((field) => [field.key, arrayField(field) ? [] : {}]),
    ),
    ...definition.defaults,
    ...definition.defaults_by_provider?.[provider],
  };
}
export function normalizeForm(fields, form) {
  const values = { ...form },
    errors = {};
  for (const field of fields.filter((field) =>
    structuredTypes.includes(field.type),
  )) {
    try {
      let value =
        typeof form[field.key] === "string"
          ? JSON.parse(form[field.key])
          : form[field.key];
      if (field.type === "key-value" && Array.isArray(value)) {
        const keys = new Set();
        const pairs = [];
        for (const row of value) {
          if (typeof row.key !== "string" || !row.key || keys.has(row.key))
            throw new Error("Keys must be nonempty and unique.");
          keys.add(row.key);
          pairs.push([row.key, row.value]);
        }
        value = Object.fromEntries(pairs);
      }
      const kind = arrayField(field) ? "array" : "object";
      if (
        kind === "array"
          ? !Array.isArray(value)
          : !value || Array.isArray(value) || typeof value !== "object"
      )
        throw new Error("Expected a JSON " + kind + ".");
      if (field.type === "key-value") {
        if (
          Object.keys(value).length > (field.max_items || 256) ||
          Object.values(value).some((item) => typeof item !== "string")
        )
          throw new Error("Provide a bounded map of string values.");
        if (
          field.key_pattern &&
          Object.keys(value).some(
            (key) => !new RegExp(field.key_pattern).test(key),
          )
        )
          throw new Error("A key does not match the required format.");
      }
      if (["collection", "string-list"].includes(field.type)) {
        if (value.length > (field.max_items || 256))
          throw new Error("Too many rows.");
        for (const row of value) {
          if (field.type === "string-list") {
            if (typeof row !== "string")
              throw new Error("Each row must be text.");
            continue;
          }
          if (!row || Array.isArray(row) || typeof row !== "object")
            throw new Error("Each row must be an object.");
          for (const item of field.item_fields || []) {
            const cell = row[item.key];
            if (
              item.required &&
              (cell === undefined || cell === null || cell === "")
            )
              throw new Error("Fill in required row fields.");
            if (cell === undefined || cell === null || cell === "") continue;
            if (
              item.type === "number" &&
              (typeof cell !== "number" ||
                !Number.isFinite(cell) ||
                (item.integer && !Number.isInteger(cell)) ||
                (item.min !== undefined && cell < item.min) ||
                (item.max !== undefined && cell > item.max))
            )
              throw new Error("Invalid numeric row value.");
            if (item.type === "checkbox" && typeof cell !== "boolean")
              throw new Error("Invalid boolean row value.");
            if (item.type === "select" && !Object.hasOwn(item.choices, cell))
              throw new Error("Choose a supported row value.");
            if (
              !["number", "checkbox"].includes(item.type) &&
              typeof cell !== "string"
            )
              throw new Error("Row values must be text.");
          }
        }
      }
      checkFinite(value);
      values[field.key] = value;
    } catch (error) {
      values[field.key] = undefined;
      errors[field.key] = error.message;
    }
  }
  for (const field of fields.filter(
    (field) => !structuredTypes.includes(field.type),
  )) {
    const value = form[field.key],
      empty = value === undefined || value === null || value === "";
    if (field.required && empty)
      errors[field.key] = field.label + " is required.";
    if (empty) continue;
    if (
      field.type === "number" &&
      (typeof value !== "number" ||
        !Number.isFinite(value) ||
        (field.integer && !Number.isInteger(value)) ||
        (field.min !== undefined && value < field.min) ||
        (field.max !== undefined && value > field.max))
    )
      errors[field.key] = "Enter a number within the allowed bounds.";
    if (field.pattern && !new RegExp(field.pattern).test(String(value)))
      errors[field.key] = "Value does not match the required format.";
    if (field.max_length && String(value).length > field.max_length)
      errors[field.key] = "Value is too long.";
    if (
      field.type === "select" &&
      !field.options_from &&
      !field.allow_custom &&
      field.choices &&
      !Object.hasOwn(field.choices, value)
    )
      errors[field.key] = "Choose a supported value.";
    if (field.format === "jsonata")
      try {
        jsonata(value);
      } catch (error) {
        errors[field.key] = "Invalid JSONata expression: " + error.message;
      }
  }
  return { values, errors };
}
function omitPath(value, path) {
  const parts = path.split(".");
  let current = value;
  for (const key of parts.slice(0, -1)) {
    if (!current || !Object.hasOwn(current, key)) return;
    current = current[key];
  }
  if (current && typeof current === "object") delete current[parts.at(-1)];
}
export async function initializeForm(definition, entry, provider, evaluate) {
  const mapped = await Promise.all(
    Object.entries(definition.initial || {}).map(async ([key, expression]) => [
      key,
      await evaluate(expression, entry),
    ]),
  );
  const defaults = workflowDefaults(definition, provider);
  const seed = structuredClone(
    definition.seed?.expression
      ? await evaluate(definition.seed.expression, entry)
      : entry,
  );
  if (!seed || Array.isArray(seed) || typeof seed !== "object")
    throw new Error("Form seed must return an object.");
  for (const path of definition.seed?.omit || []) omitPath(seed, path);
  const form = {
    ...defaults,
    ...seed,
    ...Object.fromEntries(mapped.filter(([, value]) => value !== undefined)),
  };
  for (const field of definition.fields.filter((field) =>
    structuredTypes.includes(field.type),
  ))
    if (form[field.key] === null) form[field.key] = defaults[field.key];
  return form;
}
export async function mappedReset(field, context, evaluate) {
  return Object.fromEntries(
    await Promise.all(
      Object.entries(field.reset_map || {}).map(async ([key, expression]) => [
        key,
        await evaluate(expression, context),
      ]),
    ),
  );
}
export function changedPaths(before, after, path = "$") {
  if (JSON.stringify(before) === JSON.stringify(after)) return [];
  if (
    before &&
    after &&
    typeof before === "object" &&
    typeof after === "object" &&
    !Array.isArray(before) &&
    !Array.isArray(after)
  )
    return [
      ...new Set([...Object.keys(before), ...Object.keys(after)]),
    ].flatMap((key) => changedPaths(before[key], after[key], path + "." + key));
  return [{ path, before, after }];
}
