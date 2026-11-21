import React, { useEffect, useState } from "react";
import { Alert, Card } from "../../components/ui/primitives";
import { dependencyState } from "../../lib/custom-page.mjs";
import { chartData, lineSegments } from "../../lib/chart-data.mjs";
const colors = [
  "#80d9b1",
  "#7db4f0",
  "#e5c775",
  "#db9fe5",
  "#ef9b86",
  "#91d5dc",
  "#afb0ef",
  "#bcd484",
];
export default function DashboardChart({
  definition,
  context,
  evaluate,
  display,
}) {
  const [data, setData] = useState(null),
    [error, setError] = useState("");
  const state = dependencyState(definition.sources, context.sources);
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    if (state === "ready")
      chartData(definition, context, evaluate)
        .then((value) => {
          if (active) setData(value);
        })
        .catch((error) => {
          if (active) setError(error.message);
        });
    return () => {
      active = false;
    };
  }, [definition, context, state, evaluate]);
  const width = 640,
    height = 250,
    left = 65,
    right = 15,
    top = 20,
    bottom = 50,
    plotWidth = width - left - right,
    plotHeight = height - top - bottom;
  const x = (index) =>
    left + ((index + 0.5) * plotWidth) / Math.max(data?.points.length || 0, 1);
  const y = (value) =>
    top + ((data.max - value) * plotHeight) / (data.max - data.min);
  return (
    <Card className={"p-4 " + (definition.wide ? "xl:col-span-2" : "")}>
      <h2>{definition.title}</h2>
      {state !== "ready" ? (
        <p className="mt-3 text-sm text-muted-foreground">
          {state === "error"
            ? "Source unavailable"
            : state === "idle"
              ? "Collect source to view"
              : "Loading…"}
        </p>
      ) : error ? (
        <Alert variant="destructive">{error}</Alert>
      ) : !data ? (
        <p>Mapping…</p>
      ) : !data.available ? (
        <p className="mt-3 text-sm text-muted-foreground">
          No numeric data available.
        </p>
      ) : (
        <>
          <svg
            className="mt-3 w-full"
            viewBox={"0 0 " + width + " " + height}
            role="img"
            aria-label={definition.title}
          >
            <title>{definition.title}</title>
            {[data.min, (data.min + data.max) / 2, data.max].map((value) => (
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
            {definition.series.map((series, index) =>
              definition.type === "line" ? (
                <g key={index}>
                  {lineSegments(data.points, index, x, y).map((segment, i) => (
                    <polyline
                      key={i}
                      points={segment.map((point) => point.join(",")).join(" ")}
                      fill="none"
                      stroke={colors[index]}
                      strokeWidth="2"
                    />
                  ))}
                  {data.points.map(
                    (point, i) =>
                      point.values[index] !== null && (
                        <circle
                          key={i}
                          cx={x(i)}
                          cy={y(point.values[index])}
                          r="3"
                          fill={colors[index]}
                        >
                          <title>
                            {point.label +
                              " · " +
                              series.label +
                              ": " +
                              display(point.values[index])}
                          </title>
                        </circle>
                      ),
                  )}
                </g>
              ) : (
                <g key={index}>
                  {data.points.map((point, i) => {
                    const value = point.values[index];
                    if (value === null) return null;
                    const step = plotWidth / Math.max(data.points.length, 1),
                      bar = (step * 0.75) / definition.series.length;
                    return (
                      <rect
                        key={i}
                        x={x(i) - step * 0.375 + bar * index}
                        y={Math.min(y(0), y(value))}
                        width={Math.max(0.5, bar - 1)}
                        height={Math.max(1, Math.abs(y(0) - y(value)))}
                        fill={colors[index]}
                      >
                        <title>
                          {point.label +
                            " · " +
                            series.label +
                            ": " +
                            display(value)}
                        </title>
                      </rect>
                    );
                  })}
                </g>
              ),
            )}
            {data.points.map(
              (point, i) =>
                i % Math.max(1, Math.ceil(data.points.length / 8)) === 0 && (
                  <text
                    key={i}
                    x={x(i)}
                    y={height - bottom + 20}
                    textAnchor="middle"
                    fill="currentColor"
                    fontSize="10"
                  >
                    {point.label.length > 12
                      ? point.label.slice(0, 11) + "…"
                      : point.label}
                    <title>{point.label}</title>
                  </text>
                ),
            )}
          </svg>
          <div className="mt-2 flex flex-wrap gap-3 text-xs">
            {definition.series.map((series, index) => (
              <span key={index} className="inline-flex items-center gap-1">
                <span
                  className="inline-block size-2 rounded-full"
                  style={{ background: colors[index] }}
                />
                {series.label}
              </span>
            ))}
          </div>
        </>
      )}
    </Card>
  );
}
