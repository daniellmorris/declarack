import SortableHeader from "../../components/ui/sortable-header";
import { mapTableRows } from "../../lib/table-rows.mjs";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUpRight, RefreshCw } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import { createLimiter } from "../../lib/environment-summary.mjs";
import {
  collectPageSources,
  dependencyState,
  mapPageCard,
  pageContext,
} from "../../lib/custom-page.mjs";
import DashboardChart from "./dashboard-chart";
import { filterRows } from "../../lib/table-tools.mjs";
import { startAutoRefresh } from "../../lib/auto-refresh.mjs";
import {
  ExportButtons,
  TableFilters,
  TablePagination,
  RefreshControl,
} from "../../components/ui/table-tools";
import { Input } from "../../components/ui/primitives";
import { sortRows } from "../../lib/sort-rows.mjs";
const stateText = {
  idle: "Collect source to view",
  loading: "Loading…",
  error: "Source unavailable",
};

function PageCard({ definition, context, evaluate, display, link }) {
  const [mapped, setMapped] = useState({ state: "loading" });
  useEffect(() => {
    let active = true;
    mapPageCard(definition, context, evaluate).then((value) => {
      if (active) setMapped(value);
    });
    return () => {
      active = false;
    };
  }, [definition, context, evaluate]);
  // Gate immediately on dependency state, even before the async mapping commits.
  const state = dependencyState(definition.sources, context.sources);
  const ready = state === "ready" && mapped.state === "ready";
  const content = (
    <>
      <small>{definition.label}</small>
      <strong
        className={
          ready && mapped.tone === "destructive" ? "text-destructive" : ""
        }
      >
        {ready ? display(mapped.value) : "—"}
      </strong>
      {!ready && (
        <span className="text-xs text-muted-foreground">
          {mapped.error || stateText[state] || "Mapping…"}
        </span>
      )}
      {ready && mapped.caption && (
        <span className="text-xs text-muted-foreground">
          {display(mapped.caption)}
        </span>
      )}
    </>
  );
  return (
    <Card className="p-4">
      {definition.feature ? (
        <a className="block" href={link(definition.target, definition.feature)}>
          {content}
        </a>
      ) : (
        content
      )}
    </Card>
  );
}

function PagePanel({ definition, context, evaluate, display, link }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [sort, setSort] = useState({ column: null, direction: "asc" });
  const [search, setSearch] = useState(""),
    [filters, setFilters] = useState({}),
    [page, setPage] = useState(1),
    [size, setSize] = useState(definition.limit);
  const state = dependencyState(definition.sources, context.sources);
  useEffect(() => {
    let active = true;
    setRows([]);
    setError("");
    if (state !== "ready")
      return () => {
        active = false;
      };
    mapTableRows(definition, context, evaluate)
      .then((value) => {
        if (active) setRows(value);
      })
      .catch((failure) => {
        if (active) setError(failure.message);
      });
    return () => {
      active = false;
    };
  }, [definition, context, evaluate, state]);
  const sorted = sortRows(
    filterRows(rows, search, filters),
    sort.column,
    sort.direction,
  );
  const current = Math.min(page, Math.max(1, Math.ceil(sorted.length / size)));
  const columns = definition.columns.map((column, index) => ({
    ...column,
    index,
  }));
  return (
    <Card
      className={
        "custom-page-panel " + (definition.wide ? "xl:col-span-2" : "")
      }
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2>{definition.title}</h2>
        {definition.feature && (
          <a
            className="view-link"
            href={link(definition.target, definition.feature)}
          >
            Open view <ArrowUpRight className="size-3" aria-hidden="true" />
          </a>
        )}
      </div>
      {state !== "ready" ? (
        <p className="text-sm text-muted-foreground">{stateText[state]}</p>
      ) : error ? (
        <Alert variant="destructive">{error}</Alert>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Input
              type="search"
              aria-label={"Search " + definition.title}
              placeholder="Search resources…"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
            <TableFilters
              definitions={definition.filters}
              values={filters}
              onChange={(value) => {
                setFilters(value);
                setPage(1);
              }}
            />
            <ExportButtons
              {...{ columns }}
              rows={sorted}
              name={definition.title}
            />
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                {definition.columns.map((column, index) => (
                  <SortableHeader
                    key={index}
                    label={column.label}
                    index={index}
                    sort={sort}
                    onSort={(next) => {
                      setSort(next);
                      setPage(1);
                    }}
                  />
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted
                .slice((current - 1) * size, current * size)
                .map((row, rowIndex) => (
                  <TableRow key={rowIndex}>
                    {row.cells.map((value, columnIndex) => {
                      const column = definition.columns[columnIndex];
                      const tone =
                        row.tones[columnIndex] || column.badges?.[value];
                      const content = tone ? (
                        <Badge variant={tone}>{display(value)}</Badge>
                      ) : (
                        display(value)
                      );
                      return (
                        <TableCell key={columnIndex}>
                          {columnIndex === 0 &&
                          definition.feature &&
                          row.entry?.[definition.row_id] ? (
                            <a
                              className="view-link"
                              href={link(
                                definition.target,
                                definition.feature,
                                row.entry[definition.row_id],
                              )}
                            >
                              {content}
                            </a>
                          ) : (
                            <span
                              className={
                                column.truncate ? "block max-w-64 truncate" : ""
                              }
                              title={display(value)}
                            >
                              {content}
                            </span>
                          )}
                        </TableCell>
                      );
                    })}
                  </TableRow>
                ))}
              {!sorted.length && (
                <TableRow>
                  <TableCell colSpan={definition.columns.length}>
                    No resources.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
          <TablePagination
            label="Panel rows per page"
            total={sorted.length}
            page={current}
            size={size}
            onPage={setPage}
            onSize={(value) => {
              setSize(value);
              setPage(1);
            }}
          />
        </>
      )}
    </Card>
  );
}

export default function CustomPage({
  definition,
  targets,
  api,
  evaluate,
  display,
  link,
  revision,
}) {
  const [sources, setSources] = useState({});
  const [refreshInterval, setRefreshInterval] = useState(
    definition.refresh_interval || 0,
  );
  const limit = useMemo(() => createLimiter(4), []);
  const controllers = useRef(new Set());
  const previousDefinition = useRef(null);
  function collect(selected) {
    const controller = new AbortController();
    controllers.current.add(controller);
    return collectPageSources(definition.sources, {
      api,
      limit,
      selected,
      signal: controller.signal,
      update: (name, value) =>
        setSources((previous) => ({ ...previous, [name]: value })),
    }).finally(() => controllers.current.delete(controller));
  }
  useEffect(() => {
    const sameDefinition = previousDefinition.current === definition;
    previousDefinition.current = definition;
    setSources((previous) =>
      Object.fromEntries(
        Object.entries(definition.sources).map(([name, source]) => [
          name,
          source.manual &&
          sameDefinition &&
          ["ready", "error"].includes(previous[name]?.state)
            ? previous[name]
            : { state: source.manual ? "idle" : "loading" },
        ]),
      ),
    );
    collect();
    return () => {
      for (const controller of controllers.current) controller.abort();
      controllers.current.clear();
    };
  }, [definition, api, limit, revision]);
  useEffect(
    () =>
      startAutoRefresh({
        seconds: refreshInterval,
        read: () => (controllers.current.size ? undefined : collect()),
      }),
    [definition, refreshInterval, api, limit],
  );
  const context = useMemo(() => pageContext(sources), [sources]);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{definition.title}</h1>
          {definition.description && (
            <p className="mt-2 text-sm text-muted-foreground">
              {definition.description}
            </p>
          )}
        </div>
        <RefreshControl value={refreshInterval} onChange={setRefreshInterval} />
        <Badge>
          {
            new Set(
              Object.values(definition.sources).map((source) => source.target),
            ).size
          }{" "}
          targets
        </Badge>
      </div>
      <div className="mb-4 grid gap-2 sm:grid-cols-2">
        {Object.entries(definition.sources).map(([name, source]) => {
          const result = sources[name] || {
            state: source.manual ? "idle" : "loading",
          };
          const target = targets.find((target) => target.id === source.target);
          return (
            <div
              className="rounded-lg border border-border bg-surface px-3 py-2"
              key={name}
            >
              <div className="flex items-center gap-2">
                <span className="min-w-0 flex-1 text-sm">
                  <strong>{source.label || name}</strong>
                  <span className="ml-2 text-xs text-muted-foreground">
                    {target?.label || source.target}
                  </span>
                </span>
                <Badge
                  variant={
                    result.state === "ready"
                      ? "active"
                      : result.state === "error"
                        ? "destructive"
                        : "muted"
                  }
                >
                  {result.state === "ready"
                    ? "Loaded"
                    : result.state === "error"
                      ? "Unavailable"
                      : result.state === "idle"
                        ? "On demand"
                        : "Loading"}
                </Badge>
                <Button
                  variant="ghost"
                  disabled={result.state === "loading"}
                  aria-label={
                    (source.manual && result.state === "idle"
                      ? "Collect source "
                      : "Refresh source ") + name
                  }
                  title={
                    source.manual && result.state === "idle"
                      ? "Collect this on-demand source"
                      : "Refresh this source"
                  }
                  onClick={() => collect(name)}
                >
                  <RefreshCw />
                  {source.manual && result.state === "idle" && (
                    <span>Collect</span>
                  )}
                </Button>
              </div>
              {result.error && (
                <p role="alert" className="mt-2 text-xs text-destructive">
                  {result.error}
                </p>
              )}
              {result.checked && (
                <small className="text-xs text-muted-foreground">
                  Checked {new Date(result.checked).toLocaleTimeString()}
                </small>
              )}
            </div>
          );
        })}
      </div>
      {definition.cards.length > 0 && (
        <div className="snapshot-grid mb-4">
          {definition.cards.map((card, index) => (
            <PageCard
              key={index}
              definition={card}
              {...{ context, evaluate, display, link }}
            />
          ))}
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {(definition.charts || []).map((chart, index) => (
          <DashboardChart
            key={"chart-" + index}
            definition={chart}
            {...{ context, evaluate, display }}
          />
        ))}
        {definition.panels.map((panel, index) => (
          <PagePanel
            key={index}
            definition={panel}
            {...{ context, evaluate, display, link }}
          />
        ))}
      </div>
    </>
  );
}
