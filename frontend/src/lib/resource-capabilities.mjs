const array = (value) =>
  value == null ? [] : Array.isArray(value) ? value : [value];
export async function selectionOptions(definition, raw, evaluate) {
  const rows = array(await evaluate(definition.rows || "$", raw));
  if (rows.length > 1000)
    throw new Error("Resource selector exceeds 1000 choices.");
  const seen = new Set();
  return Promise.all(
    rows.map(async (row) => {
      const value = await evaluate(definition.value, row);
      if (typeof value !== "string" && !Number.isSafeInteger(value))
        throw new Error("Selector values must be strings or safe integers.");
      const key = String(value);
      if (!key || seen.has(key) || key === definition.all?.value)
        throw new Error("Selector values must be nonempty and unique.");
      seen.add(key);
      return {
        value: key,
        label: String((await evaluate(definition.text, row)) ?? key),
      };
    }),
  );
}
export function terminalScope(action, route) {
  let scope;
  try {
    scope = JSON.parse(route);
  } catch {
    scope = { [action.terminal.identity || "id"]: route };
  }
  const allowed = new Set(Object.keys(action.row || {}));
  if (action.terminal.identity) allowed.add(action.terminal.identity);
  if (
    !scope ||
    typeof scope !== "object" ||
    Array.isArray(scope) ||
    Object.keys(action.row || {}).some(
      (key) => typeof scope[key] !== "string" || !scope[key],
    ) ||
    Object.entries(scope).some(
      ([key, value]) => !allowed.has(key) || typeof value !== "string",
    )
  )
    throw new Error("Invalid terminal resource identity.");
  return scope;
}
