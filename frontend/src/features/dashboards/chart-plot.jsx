import React from "react";
import {
  lineSegments,
  rangeValue,
  stackedValues,
} from "../../lib/chart-data.mjs";

export const chartColors = [
  "#80d9b1",
  "#7db4f0",
  "#e5c775",
  "#db9fe5",
  "#ef9b86",
  "#91d5dc",
  "#afb0ef",
  "#bcd484",
];

export default function ChartPlot({ definition, data, format }) {
  const type = definition.chart;
  if (type === "gauge" || type === "progress") {
    const min = definition.min ?? 0,
      max = definition.max ?? 100;
    const current = rangeValue(data.points.at(-1)?.values[0], min, max);
    if (!current) return <p>Latest value unavailable.</p>;
    return (
      <div className="space-y-3 py-4">
        <svg
          viewBox={type === "gauge" ? "0 0 240 150" : "0 0 400 38"}
          className={type === "gauge" ? "mx-auto w-full max-w-64" : "w-full"}
          role="img"
          aria-label={`${definition.title}: ${format(current.value)}`}
        >
          <title>{`${definition.title}: ${format(current.value)} (range ${min}–${max})`}</title>
          {type === "gauge" ? (
            <>
              <path
                d="M 20 120 A 100 100 0 0 1 220 120"
                fill="none"
                stroke="currentColor"
                opacity=".15"
                strokeWidth="16"
              />
              <path
                d="M 20 120 A 100 100 0 0 1 220 120"
                fill="none"
                stroke={chartColors[0]}
                strokeWidth="16"
                pathLength="100"
                strokeDasharray={`${current.ratio * 100} 100`}
              />
              <text
                x="120"
                y="108"
                textAnchor="middle"
                fill="currentColor"
                fontSize="23"
              >
                {format(current.value)}
              </text>
            </>
          ) : (
            <>
              <rect
                x="0"
                y="5"
                width="400"
                height="24"
                rx="6"
                fill="currentColor"
                opacity=".15"
              />
              <rect
                x="0"
                y="5"
                width={400 * current.ratio}
                height="24"
                rx="6"
                fill={chartColors[0]}
              />
            </>
          )}
        </svg>
        {type === "progress" && <strong>{format(current.value)}</strong>}
        <p className="text-xs text-muted-foreground">
          Range {format(min)}–{format(max)}
          {current.outside
            ? " · Value outside configured range; visual clamped."
            : ""}
        </p>
      </div>
    );
  }
  if (type === "donut") {
    const total = data.points.reduce((sum, p) => sum + (p.values[0] ?? 0), 0);
    if (total === 0)
      return <p className="py-4">Total is zero; no distribution to display.</p>;
    let offset = 0;
    return (
      <>
        <svg
          viewBox="0 0 240 240"
          className="mx-auto w-full max-w-64"
          role="img"
          aria-label={definition.title}
        >
          <title>{definition.title}</title>
          {data.points.map((point, index) => {
            const amount = point.values[0];
            if (amount === null || amount === 0) return null;
            const length = (amount / total) * 100,
              start = offset;
            offset += length;
            return (
              <circle
                key={index}
                cx="120"
                cy="120"
                r="85"
                fill="none"
                stroke={chartColors[index % chartColors.length]}
                strokeWidth="28"
                pathLength="100"
                strokeDasharray={`${length} ${100 - length}`}
                strokeDashoffset={-start}
                transform="rotate(-90 120 120)"
              >
                <title>
                  {point.label}: {format(amount)}
                </title>
              </circle>
            );
          })}
          <text
            x="120"
            y="125"
            textAnchor="middle"
            fontSize="20"
            fill="currentColor"
          >
            {format(total)}
          </text>
        </svg>
        <div className="flex flex-wrap gap-3 text-xs">
          {data.points.map((point, index) => (
            <span key={index}>
              <span style={{ color: chartColors[index % chartColors.length] }}>
                ●{" "}
              </span>
              {point.label}:{" "}
              {point.values[0] === null
                ? "Unavailable"
                : format(point.values[0])}
            </span>
          ))}
        </div>
      </>
    );
  }
  const compact = type === "sparkline",
    width = 640,
    height = compact ? 100 : 250;
  const left = compact ? 8 : 65,
    right = 15,
    top = 15,
    bottom = compact ? 8 : 50;
  const plotWidth = width - left - right,
    plotHeight = height - top - bottom;
  const x = (index) =>
    left + ((index + 0.5) * plotWidth) / Math.max(data.points.length, 1);
  const y = (value) =>
    top + ((data.max - value) * plotHeight) / (data.max - data.min);
  const tip = (point, series, index) =>
    `${point.label} · ${series.label}: ${format(point.values[index])}`;
  const lines = ["line", "area", "sparkline"].includes(type);
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="mt-3 w-full"
      style={
        definition.layout?.min_height
          ? { height: Math.max(100, definition.layout.min_height - 150) }
          : undefined
      }
      role="img"
      aria-label={definition.title}
    >
      <title>{definition.title}</title>
      {!compact &&
        [data.min, (data.min + data.max) / 2, data.max].map((value) => (
          <g key={value}>
            <line
              x1={left}
              x2={width - right}
              y1={y(value)}
              y2={y(value)}
              stroke="currentColor"
              opacity=".15"
            />
            <text
              x={left - 8}
              y={y(value) + 4}
              textAnchor="end"
              fontSize="11"
              fill="currentColor"
            >
              {Intl.NumberFormat(undefined, {
                notation: "compact",
                maximumFractionDigits: 1,
              }).format(value)}
            </text>
          </g>
        ))}
      {definition.series.map((series, index) => (
        <g key={index}>
          {lines ? (
            <>
              {lineSegments(data.points, index, x, y).map((segment, i) => (
                <g key={i}>
                  {type === "area" && (
                    <polygon
                      points={[
                        `${segment[0][0]},${y(0)}`,
                        ...segment.map((p) => p.join(",")),
                        `${segment.at(-1)[0]},${y(0)}`,
                      ].join(" ")}
                      fill={chartColors[index]}
                      opacity=".18"
                    />
                  )}
                  <polyline
                    points={segment.map((p) => p.join(",")).join(" ")}
                    fill="none"
                    stroke={chartColors[index]}
                    strokeWidth="2"
                  />
                </g>
              ))}
              {data.points.map(
                (point, i) =>
                  point.values[index] !== null && (
                    <circle
                      key={i}
                      cx={x(i)}
                      cy={y(point.values[index])}
                      r={compact ? 2 : 3}
                      fill={chartColors[index]}
                    >
                      <title>{tip(point, series, index)}</title>
                    </circle>
                  ),
              )}
            </>
          ) : (
            data.points.map((point, i) => {
              const value = point.values[index];
              if (value === null) return null;
              const step = plotWidth / Math.max(data.points.length, 1),
                stacked = type === "stacked_bar";
              const bar =
                (step * 0.75) / (stacked ? 1 : definition.series.length);
              const [from, to] = stacked
                ? stackedValues(point.values)[index]
                : [0, value];
              return (
                <rect
                  key={i}
                  x={x(i) - step * 0.375 + (stacked ? 0 : bar * index)}
                  y={Math.min(y(from), y(to))}
                  width={Math.max(0.5, bar - 1)}
                  height={Math.abs(y(from) - y(to))}
                  fill={chartColors[index]}
                >
                  <title>{tip(point, series, index)}</title>
                </rect>
              );
            })
          )}
        </g>
      ))}
      {!compact &&
        data.points.map(
          (point, i) =>
            i % Math.max(1, Math.ceil(data.points.length / 8)) === 0 && (
              <text
                key={i}
                x={x(i)}
                y={height - bottom + 20}
                textAnchor="middle"
                fontSize="10"
                fill="currentColor"
              >
                {point.label.length > 12
                  ? point.label.slice(0, 11) + "…"
                  : point.label}
                <title>{point.label}</title>
              </text>
            ),
        )}
    </svg>
  );
}
