import React from "react";

import {
  ExportButtons,
  TableFilters,
  RefreshControl,
} from "../../components/ui/table-tools";

import ActionLabel from "../../components/ui/action-label";
import { Search } from "lucide-react";
import { Button, Input, Select } from "../../components/ui/primitives";
import { at } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";

export default function ResourceToolbar({
  density,
  setDensity,
  selector,
  details,
  selection,
  busy,
  setSelection,
  setSelected,
  setResult,
  setRows,
  setPending,
  setError,
  options,
  feature,
  hiddenColumns,
  toggleColumn,
  target,
  search,
  setSearch,
  filters,
  setFilters,
  visibleColumns,
  filteredRows,
  refreshInterval,
  setRefreshInterval,
  bulkBusy,
  collect,
  result,
  actions,
  activate,
}) {
  const link = useWorkspaceLink();
  return (
    <div className="row-actions">
      <Button
        variant="outline"
        title="Toggle compact or comfortable spacing"
        onClick={() => {
          const next = density === "compact" ? "comfortable" : "compact";
          setDensity(next);
          localStorage.setItem("declarack-density", next);
        }}
      >
        {density === "compact" ? "Compact" : "Comfortable"}
      </Button>
      {selector && !details && (
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          {selector.label}{" "}
          <Select
            aria-label={selector.label}
            value={selection}
            disabled={busy}
            onChange={(event) => {
              setSelection(event.target.value);
              setSelected([]);
              setResult(undefined);
              setRows([]);
              setPending(null);
              setError("");
            }}
          >
            {selector.all && (
              <option value={selector.all.value}>{selector.all.label}</option>
            )}
            {!selection && (
              <option value="">Choose {selector.label.toLowerCase()}</option>
            )}
            {options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </label>
      )}
      {!details && (feature.columns || []).length > 0 && (
        <details className="column-picker">
          <summary className="cursor-pointer rounded-md border border-border px-3 py-2 text-xs">
            Columns
          </summary>
          <div className="column-options">
            {feature.columns.map((column) => (
              <label
                key={column.label}
                className="flex items-center gap-2 text-sm"
              >
                <input
                  type="checkbox"
                  aria-label={column.label}
                  checked={!hiddenColumns.includes(column.label)}
                  onChange={() => toggleColumn(column.label)}
                />
                {column.label}
              </label>
            ))}
          </div>
        </details>
      )}
      {!details && feature.workflow?.create_label && (
        <Button asChild>
          <a href={link(target.id, feature.id, "~new")}>
            <ActionLabel
              action={{
                label: feature.workflow.create_label,
                icon: "plus",
              }}
            />
          </a>
        </Button>
      )}
      {!details && (feature.columns || []).length > 0 && (
        <label className="relative min-w-[12rem] flex-1 sm:max-w-64">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground"
          />
          <Input
            className="pl-9"
            type="search"
            placeholder="Search"
            aria-label="Search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
      )}
      {!details && (feature.columns || []).length > 0 && (
        <>
          <TableFilters
            definitions={feature.filters}
            values={filters}
            onChange={setFilters}
          />
          <ExportButtons
            columns={visibleColumns}
            rows={filteredRows}
            name={feature.id}
          />
          <RefreshControl
            value={refreshInterval}
            onChange={setRefreshInterval}
            disabled={feature.manual || bulkBusy}
          />
        </>
      )}
      <Button
        variant="outline"
        onClick={collect}
        disabled={busy || bulkBusy || (selector && !selection)}
      >
        {busy
          ? "Working…"
          : feature.manual && result === undefined
            ? "Collect"
            : "Refresh"}
      </Button>
      {actions
        .filter((action) =>
          details
            ? action.detail && (!action.requires || at(result, action.requires))
            : !action.row && !action.detail,
        )
        .map((action) => (
          <Button
            key={action.operation}
            disabled={
              busy ||
              (details && !result) ||
              (action.immediate && !details && selector && !selection)
            }
            title={action.help || action.confirmation || action.label}
            variant={action.variant}
            onClick={() => activate(action, details ? result : undefined)}
          >
            <ActionLabel action={action} />
          </Button>
        ))}
    </div>
  );
}
