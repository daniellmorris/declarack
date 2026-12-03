import {
  ExpandableResourceRow,
  RelatedTable,
} from "../resources/related-resources";
import { rowKey } from "../../lib/table-tools.mjs";
import FormattedValue from "../../components/ui/formatted-value";
import DisplayCell from "../../components/ui/display-cell";
import { toneName } from "../../lib/presentation-tones.mjs";
import { loadRecord } from "../../lib/load-status.mjs";
import { useReportLoads } from "../../app/page-load-status";
import SortableHeader from "../../components/ui/sortable-header";
import { mapTableRows } from "../../lib/table-rows.mjs";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowUpRight, Play } from "lucide-react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHead,
  TableRow,
} from "../../components/ui/primitives";
import { createLimiter } from "../../lib/environment-summary.mjs";
import {
  collectPageSources,
  dependencyState,
  mapPageMetric,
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

function PageMetric({ definition, context, evaluate, display, link }) {
  const [mapped, setMapped] = useState({ state: "loading" });
  useEffect(() => {
    let active = true;
    mapPageMetric(definition, context, evaluate).then((value) => {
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
      <small>{definition.title}</small>
      <strong>
        {ready ? (
          <FormattedValue value={mapped.value} format={definition.format} />
        ) : (
          "—"
        )}
      </strong>
      {!ready && (mapped.error || state === "error" || state === "idle") && (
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
    <Card
      className="dashboard-metric presentation-metric p-4"
      data-tone={ready ? toneName(mapped.tone) : undefined}
    >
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

function CachedChildTable({ definition, entry, context, evaluate, display }) {
  const data = useMemo(() => ({ ...context, parent: entry }), [context, entry]);
  return (
    <section
      className="w-0 min-w-full space-y-3 rounded-lg border border-border bg-canvas/40 p-3"
      aria-label={definition.title}
    >
      <h3 className="text-sm font-semibold">{definition.title}</h3>
      <RelatedTable
        definition={definition}
        data={data}
        evaluate={evaluate}
        display={display}
      />
    </section>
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
  const identities = useMemo(() => {
    const counts = new Map();
    for (const row of rows) {
      const key = rowKey(row, definition.row_id);
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return counts;
  }, [rows, definition.row_id]);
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
    <Card className="custom-page-panel">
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
        state === "loading" ? null : (
          <p className="text-sm text-muted-foreground">{stateText[state]}</p>
        )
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
              enabled={definition.exports}
              {...{ columns }}
              rows={sorted}
              name={definition.title}
            />
          </div>
          <Table>
            <TableHeader>
              <TableRow>
                {definition.children && (
                  <TableHead scope="col">Expand</TableHead>
                )}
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
                .map((row, rowIndex) => {
                  const identity = rowKey(row, definition.row_id);
                  const expandable = Boolean(
                    identity && identities.get(identity) === 1,
                  );
                  return (
                    <ExpandableResourceRow
                      key={
                        definition.children && expandable
                          ? "row:" + identity
                          : "index:" + rowIndex
                      }
                      definition={definition.children}
                      rowEntry={row.entry}
                      rowTone={row.rowTone}
                      colSpan={
                        definition.columns.length +
                        (definition.children ? 1 : 0)
                      }
                      canExpand={expandable}
                      evaluate={evaluate}
                      display={display}
                      renderExpanded={() => (
                        <CachedChildTable
                          definition={definition.children}
                          entry={row.entry}
                          context={context}
                          {...{ evaluate, display }}
                        />
                      )}
                    >
                      {row.cells.map((value, columnIndex) => {
                        const column = definition.columns[columnIndex];
                        const content = (
                          <DisplayCell
                            column={column}
                            value={value}
                            overrideTone={row.tones[columnIndex]}
                          />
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
                                  column.truncate
                                    ? "block max-w-64 truncate"
                                    : ""
                                }
                                title={display(value)}
                              >
                                {content}
                              </span>
                            )}
                          </TableCell>
                        );
                      })}
                    </ExpandableResourceRow>
                  );
                })}
              {!sorted.length && (
                <TableRow>
                  <TableCell
                    colSpan={
                      definition.columns.length + (definition.children ? 1 : 0)
                    }
                  >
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
        setSources((previous) => ({
          ...previous,
          [name]:
            value.state === "loading" && previous[name]?.state === "ready"
              ? { ...previous[name], refreshing: true }
              : value,
        })),
    }).finally(() => controllers.current.delete(controller));
  }
  useEffect(() => {
    const sameDefinition = previousDefinition.current === definition;
    previousDefinition.current = definition;
    setSources((previous) =>
      Object.fromEntries(
        Object.entries(definition.sources).map(([name, source]) => [
          name,
          sameDefinition &&
          (previous[name]?.state === "ready" ||
            (source.manual && previous[name]?.state === "error"))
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
  useReportLoads(
    Object.entries(definition.sources).map(([name, source]) =>
      loadRecord(
        {
          target: source.target,
          label:
            targets.find((target) => target.id === source.target)?.label ||
            source.target,
          source: source.label || name,
        },
        sources[name] || { state: source.manual ? "idle" : "loading" },
      ),
    ),
  );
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
      {Object.entries(definition.sources).some(
        ([, source]) => source.manual,
      ) && (
        <div
          className="mb-4 flex flex-wrap gap-2"
          aria-label="On-demand sources"
        >
          {Object.entries(definition.sources)
            .filter(([, source]) => source.manual)
            .map(([name, source]) => (
              <Button
                key={name}
                variant="outline"
                disabled={
                  sources[name]?.state === "loading" ||
                  sources[name]?.refreshing
                }
                onClick={() => collect(name)}
                aria-label={"Collect source " + name}
              >
                <Play aria-hidden="true" />
                Collect {source.label || name}
              </Button>
            ))}
        </div>
      )}
      <BlockGrid
        blocks={definition.blocks}
        layout={definition.layout}
        {...{ context, evaluate, display, link }}
      />
    </>
  );
}

function BlockGrid({ blocks, layout, context, evaluate, display, link }) {
  return (
    <div
      className="dashboard-grid"
      style={{
        "--dashboard-columns": layout.columns,
        gap: { compact: "0.5rem", normal: "1rem", spacious: "1.5rem" }[
          layout.gap
        ],
      }}
    >
      {blocks.map((block) => (
        <div
          key={block.id}
          className="dashboard-block"
          data-block-id={block.id}
          style={{
            "--block-span": block.layout.span,
            minHeight: block.layout.min_height,
          }}
        >
          {block.type === "group" ? (
            <div className="dashboard-group">
              {block.title && <h2 className="mb-3">{block.title}</h2>}
              <BlockGrid
                blocks={block.blocks}
                layout={block.layout}
                {...{ context, evaluate, display, link }}
              />
            </div>
          ) : block.type === "metric" ? (
            <PageMetric
              definition={block}
              {...{ context, evaluate, display, link }}
            />
          ) : block.type === "table" ? (
            <PagePanel
              definition={block}
              {...{ context, evaluate, display, link }}
            />
          ) : (
            <DashboardChart
              definition={block}
              {...{ context, evaluate, display }}
            />
          )}
        </div>
      ))}
    </div>
  );
}
