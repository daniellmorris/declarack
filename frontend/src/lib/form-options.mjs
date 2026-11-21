const array = (value) =>
  value == null ? [] : Array.isArray(value) ? value : [value];
export function dependentFields(fields, changed) {
  const affected = new Set(changed);
  let more = true;
  while (more) {
    more = false;
    for (const field of fields)
      if (
        !affected.has(field.key) &&
        field.options_from?.depends_on?.some((key) => affected.has(key))
      ) {
        affected.add(field.key);
        more = true;
      }
  }
  return [...affected].filter((key) => !changed.includes(key));
}
export async function optionQuery(field, context, evaluate) {
  const source = field.options_from;
  if (
    source.depends_on?.some(
      (key) =>
        context.form[key] === undefined ||
        context.form[key] === null ||
        context.form[key] === "",
    )
  )
    return {
      blocked: true,
      key:
        "blocked:" +
        JSON.stringify(source.depends_on.map((key) => context.form[key])),
    };
  const inputs = Object.fromEntries(
    await Promise.all(
      Object.entries(source.inputs || {}).map(async ([key, value]) => [
        key,
        await evaluate(value, context),
      ]),
    ),
  );
  return {
    inputs,
    key: JSON.stringify([
      inputs,
      (source.depends_on || []).map((key) => context.form[key]),
    ]),
  };
}
export async function loadOptions(field, inputs, { run, evaluate, signal }) {
  signal?.throwIfAborted();
  const raw = await run(field.options_from.operation, inputs, { signal });
  signal?.throwIfAborted();
  const rows = array(await evaluate(field.options_from.rows || "$", raw));
  const limit = field.options_from.limit || 200;
  const seen = new Set(),
    options = [];
  for (const row of rows.slice(0, limit)) {
    signal?.throwIfAborted();
    const value = await evaluate(field.options_from.value || "$", row),
      label = await evaluate(field.options_from.label || "$", row);
    if (typeof value !== "string" && !Number.isSafeInteger(value))
      throw new Error("Option values must be strings or safe integers.");
    const key = String(value);
    if (!key) continue;
    if (seen.has(key)) throw new Error("Option values must be unique.");
    seen.add(key);
    options.push({ value: key, label: String(label ?? key) });
  }
  return { options, truncated: rows.length > limit };
}
