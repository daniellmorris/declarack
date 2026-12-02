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
  if (definition.chart === "donut" && known.some((value) => value < 0))
    throw new Error("Donut charts require non-negative values.");
  const totals =
    definition.chart === "stacked_bar"
      ? points.flatMap((point) => [
          point.values.reduce((sum, value) => sum + (value > 0 ? value : 0), 0),
          point.values.reduce((sum, value) => sum + (value < 0 ? value : 0), 0),
        ])
      : known;
  const min = Math.min(0, ...totals),
    max = Math.max(0, ...totals);
  return {
    points,
    min,
    max: max === min ? min + 1 : max,
    available: known.length > 0,
    incomplete: points.some((point) =>
      point.values.some((value) => value === null),
    ),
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

export function stackedValues(values) {
  let positive = 0,
    negative = 0;
  return values.map((value) => {
    if (value === null) return null;
    const from = value >= 0 ? positive : negative;
    if (value >= 0) positive += value;
    else negative += value;
    return [from, from + value];
  });
}

export function rangeValue(value, min = 0, max = 100) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return {
    value,
    ratio: Math.min(1, Math.max(0, (value - min) / (max - min))),
    outside: value < min || value > max,
  };
}
