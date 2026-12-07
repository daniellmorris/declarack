import DisplayCell from "../../components/ui/display-cell";
import { toneName } from "../../lib/presentation-tones.mjs";
import SortableHeader from "../../components/ui/sortable-header";
import { TablePagination } from "../../components/ui/table-tools";
import { mapTableRows } from "../../lib/table-rows.mjs";
import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { sortRows } from "../../lib/sort-rows.mjs";
import {
  Alert,
  Button,
  Input,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";
import { array } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";

export function RelatedTable({
  definition,
  data,
  run,
  evaluate,
  display,
  target,
}) {
  const link = useWorkspaceLink();
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState({});
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState({ column: null, direction: "asc" });
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(definition.limit || 25);
  useEffect(() => {
    let active = true;
    mapTableRows(definition, data, evaluate)
      .then((value) => {
        if (active) {
          setRows(value);
          setError("");
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [data, definition.rows]);
  const filtered = sortRows(
    rows.filter(
      (row) =>
        !search ||
        row.cells.some((value) =>
          display(value).toLowerCase().includes(search.toLowerCase()),
        ),
    ),
    sort.column,
    sort.direction,
  );
  const pages = Math.max(1, Math.ceil(filtered.length / size));
  const current = Math.min(page, pages);
  return (
    <div className="space-y-2">
      <div className="row-actions">
        <Input
          aria-label={"Search " + (definition.title || "related resources")}
          type="search"
          placeholder="Search resources…"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
        <span className="text-xs text-muted-foreground">
          {filtered.length} resources
        </span>
      </div>
      {error && <Alert variant="destructive">{error}</Alert>}
      <Table>
        <TableHeader>
          <TableRow>
            {definition.children && <TableHead>Expand</TableHead>}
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
          {!filtered.length && (
            <TableRow>
              <TableCell
                colSpan={
                  definition.columns.length + (definition.children ? 1 : 0)
                }
              >
                No matching resources.
              </TableCell>
            </TableRow>
          )}
          {filtered
            .slice((current - 1) * size, current * size)
            .map(({ entry, cells, linkEnabled, tones, rowTone }, index) => {
              const key =
                entry[definition.row_id] || (current - 1) * size + index;
              return (
                <React.Fragment key={key}>
                  <TableRow data-tone={toneName(rowTone)}>
                    {definition.children && (
                      <TableCell>
                        <Button
                          variant="ghost"
                          className="size-9 p-0 [&_svg]:shrink-0"
                          aria-label={
                            (definition.children.expand_label ||
                              "Show related resources") +
                            " for " +
                            display(cells[0])
                          }
                          aria-expanded={Boolean(expanded[key])}
                          onClick={() =>
                            setExpanded((value) => ({
                              ...value,
                              [key]: !value[key],
                            }))
                          }
                        >
                          {expanded[key] ? <ChevronDown /> : <ChevronRight />}
                        </Button>
                      </TableCell>
                    )}
                    {cells.map((value, i) => (
                      <TableCell key={i}>
                        {linkEnabled[i] &&
                        definition.columns[i].view &&
                        entry[definition.columns[i].row_id] &&
                        target.views.some(
                          (feature) =>
                            feature.id === definition.columns[i].view,
                        ) ? (
                          <a
                            className="view-link"
                            href={link(
                              target.id,
                              definition.columns[i].view,
                              (definition.columns[i].route_prefix || "") +
                                entry[definition.columns[i].row_id],
                            )}
                          >
                            <DisplayCell
                              column={definition.columns[i]}
                              value={value}
                              overrideTone={tones?.[i]}
                            />
                          </a>
                        ) : (
                          <span
                            className={
                              definition.columns[i].truncate
                                ? "block max-w-52 truncate"
                                : ""
                            }
                            title={display(value)}
                          >
                            <DisplayCell
                              column={definition.columns[i]}
                              value={value}
                              overrideTone={tones?.[i]}
                            />
                          </span>
                        )}
                      </TableCell>
                    ))}
                  </TableRow>
                  {definition.children && expanded[key] && (
                    <TableRow>
                      <TableCell colSpan={definition.columns.length + 1}>
                        <RelatedResources
                          definition={definition.children}
                          entry={entry}
                          {...{ run, evaluate, display, target }}
                        />
                      </TableCell>
                    </TableRow>
                  )}
                </React.Fragment>
              );
            })}
        </TableBody>
      </Table>
      {(filtered.length > 10 || filtered.length > size) && (
        <TablePagination
          label={"Rows per page " + (definition.title || "related resources")}
          total={filtered.length}
          page={current}
          size={size}
          onPage={setPage}
          onSize={(next) => {
            setSize(next);
            setPage(1);
          }}
        />
      )}
    </div>
  );
}

export default function RelatedResources({
  definition,
  entry,
  run,
  evaluate,
  display,
  target,
}) {
  const [data, setData] = useState(null);
  const [counts, setCounts] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function collect() {
    setBusy(true);
    setError("");
    try {
      const inputs = Object.fromEntries(
        await Promise.all(
          Object.entries(definition.inputs || {}).map(
            async ([key, expression]) => [
              key,
              await evaluate(expression, entry),
            ],
          ),
        ),
      );
      const response = await run(definition.operation, inputs);
      setData(response);
      setCounts(
        await Promise.all(
          (definition.sections || []).map(
            async (section) =>
              array(await evaluate(section.rows || "$", response)).length,
          ),
        ),
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    collect();
  }, [definition.operation, entry]);
  const sections = definition.sections || [
    { ...definition, rows: definition.rows || "items" },
  ];
  return (
    <section
      className="space-y-3 rounded-lg border border-border bg-canvas/40 p-3"
      aria-label={definition.title || "Related resources"}
    >
      <div className="row-actions">
        <h2 className="mr-auto text-sm font-semibold">
          {definition.title || "Related resources"}
        </h2>
        {busy && (
          <span role="status" className="text-xs text-muted-foreground">
            Loading…
          </span>
        )}
      </div>
      {definition.description && (
        <p className="text-xs text-muted-foreground">
          {definition.description}
        </p>
      )}
      {error && <Alert variant="destructive">{error}</Alert>}
      {data?.errors?.map((item) => (
        <Alert key={item.resource} variant="destructive">
          {item.resource}: {item.error}
        </Alert>
      ))}
      {data && !definition.sections && (
        <RelatedTable
          definition={sections[0]}
          data={data}
          {...{ run, evaluate, display, target }}
        />
      )}
      {data &&
        definition.sections &&
        sections.map((section, index) => (
          <details key={index} open={section.open !== false}>
            <summary className="cursor-pointer text-sm font-medium">
              {section.title || "Resources"}
              {counts[index] !== undefined && (
                <span className="ml-2 text-xs text-muted-foreground">
                  ({counts[index]})
                </span>
              )}
            </summary>
            <div className="mt-2">
              <RelatedTable
                definition={section}
                data={data}
                {...{ run, evaluate, display, target }}
              />
            </div>
          </details>
        ))}
    </section>
  );
}

export function ExpandableResourceRow({
  definition,
  rowEntry,
  rowTone,
  rowSelected,
  renderExpanded,
  canExpand = true,
  colSpan,
  output,
  children,
  ...context
}) {
  const [open, setOpen] = useState(false);
  const [identity, setIdentity] = useState("resource");
  useEffect(() => {
    let active = true;
    if (definition?.identity)
      context
        .evaluate(definition.identity, rowEntry)
        .then((value) => {
          if (active) setIdentity(context.display(value));
        })
        .catch(() => {});
    return () => {
      active = false;
    };
  }, [definition, rowEntry]);
  return (
    <>
      <TableRow
        data-tone={toneName(rowTone)}
        data-selected={rowSelected || undefined}
      >
        {definition && (
          <TableCell>
            <Button
              variant="ghost"
              className="size-9 p-0 [&_svg]:shrink-0"
              aria-label={
                (definition.expand_label || "Show related resources") +
                " for " +
                identity
              }
              disabled={!canExpand}
              title={
                !canExpand ? "Expansion needs a unique row ID." : undefined
              }
              aria-expanded={open && canExpand}
              onClick={() => setOpen(!open)}
            >
              {open ? <ChevronDown /> : <ChevronRight />}
            </Button>
          </TableCell>
        )}
        {children}
      </TableRow>
      {output && (
        <TableRow>
          <TableCell colSpan={colSpan}>{output}</TableCell>
        </TableRow>
      )}
      {definition && open && canExpand && (
        <TableRow>
          <TableCell colSpan={colSpan}>
            {renderExpanded ? (
              renderExpanded(rowEntry)
            ) : (
              <RelatedResources
                definition={definition}
                entry={rowEntry}
                {...context}
              />
            )}
          </TableCell>
        </TableRow>
      )}
    </>
  );
}
