export async function chartData(definition, context, evaluate) {
  const raw = await evaluate(definition.rows, context);
  const rows = (raw == null ? [] : Array.isArray(raw) ? raw : [raw]).slice(
    -definition.limit,
  );
  const points = await Promise.all(
    rows.map(async (entry) => ({
      label: String((await evaluate(definition.x, entry)) ?? ""),
      values: await Promise.all(
        definition.series.map(async (series) => {
          const value = await evaluate(series.value, entry);
          return typeof value === "number" && Number.isFinite(value)
            ? value
            : null;
        }),
      ),
    })),
  );
  const known = points.flatMap((point) =>
    point.values.filter((value) => value !== null),
  );
  const min = Math.min(0, ...known),
    max = Math.max(0, ...known);
  return {
    points,
    min,
    max: max === min ? min + 1 : max,
    available: known.length > 0,
  };
}
export function lineSegments(points, index, x, y) {
  const segments = [];
  let current = [];
  for (let i = 0; i < points.length; i++) {
    const value = points[i].values[index];
    if (value === null) {
      if (current.length) segments.push(current);
      current = [];
    } else current.push([x(i), y(value)]);
  }
  if (current.length) segments.push(current);
  return segments;
}
