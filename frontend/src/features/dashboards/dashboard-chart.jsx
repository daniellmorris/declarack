import React, { useEffect, useState } from "react";
import {
  Alert,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import { dependencyState } from "../../lib/custom-page.mjs";
import { chartData } from "../../lib/chart-data.mjs";
import ChartPlot, { chartColors } from "./chart-plot";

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
  const format = (value) =>
    `${display(value)}${definition.unit ? " " + definition.unit : ""}`;
  return (
    <Card className={"p-4 " + (definition.wide ? "xl:col-span-2" : "")}>
      <h2>{definition.title}</h2>
      {state !== "ready" ? (
        <p className="mt-3 text-sm text-muted-foreground" role="status">
          {state === "error"
            ? "Source unavailable"
            : state === "loading"
              ? "Loading…"
              : "Collect source to view"}
        </p>
      ) : error ? (
        <Alert variant="destructive">{error}</Alert>
      ) : !data ? (
        <p role="status">Mapping chart…</p>
      ) : !data.available ? (
        <p className="mt-3 text-sm text-muted-foreground">
          No numeric data available.
        </p>
      ) : (
        <>
          <ChartPlot definition={definition} data={data} format={format} />
          {data.incomplete && (
            <p className="text-xs text-muted-foreground">
              Some values are unavailable. Gaps and totals reflect available
              data only.
            </p>
          )}
          {!["donut", "gauge", "progress", "sparkline"].includes(
            definition.type,
          ) && (
            <div className="mt-2 flex flex-wrap gap-3 text-xs">
              {definition.series.map((series, index) => (
                <span key={index} className="inline-flex items-center gap-1">
                  <span
                    className="inline-block size-2 rounded-full"
                    style={{ background: chartColors[index] }}
                  />
                  {series.label}
                </span>
              ))}
            </div>
          )}
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer">View chart data</summary>
            <div className="max-h-80 overflow-auto">
              <Table aria-label={definition.title + " data"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Label</TableHead>
                    {definition.series.map((s, i) => (
                      <TableHead key={i}>{s.label}</TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.points.map((point, i) => (
                    <TableRow key={i}>
                      <TableCell>{point.label}</TableCell>
                      {point.values.map((value, j) => (
                        <TableCell key={j}>
                          {value === null ? "Unavailable" : format(value)}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </details>
        </>
      )}
    </Card>
  );
}
