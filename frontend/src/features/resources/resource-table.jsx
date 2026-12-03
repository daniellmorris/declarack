import { outputRowKey } from "../../lib/action-output.mjs";
import { ActionOutput } from "../../components/ui/action-output";
import { ExpandableResourceRow } from "./related-resources";
import SortableHeader from "../../components/ui/sortable-header";
import { TablePagination } from "../../components/ui/table-tools";
import React from "react";
import { rowKey } from "../../lib/table-tools.mjs";
import ActionLabel from "../../components/ui/action-label";

import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/primitives";

import { display, evaluate } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";
import DisplayCell from "../../components/ui/display-cell";

export default function ResourceTable({
  feature,
  target,
  visibleColumns,
  hasBulk,
  busy,
  bulkBusy,
  pagedRows,
  selected,
  selectionKey,
  setSelected,
  sort,
  setSort,
  setPage,
  actions,
  filteredRows,
  run,
  activate,
  pageSize,
  setPageSize,
  currentPage,
  inlineFormKey,
  actionForm,
  outputs = {},
  closeOutput = () => {},
}) {
  const link = useWorkspaceLink();
  const hasRowActions = actions.some((action) => action.row && !action.detail);
  const columnCount =
    visibleColumns.length +
    (hasBulk ? 1 : 0) +
    (feature.children ? 1 : 0) +
    (hasRowActions ? 1 : 0);
  return (
    <div className="configured-table">
      <Table>
        <TableHeader>
          <TableRow>
            {feature.children && <TableHead scope="col">Expand</TableHead>}
            {hasBulk && (
              <TableHead>
                <input
                  type="checkbox"
                  aria-label="Select current page"
                  disabled={busy || bulkBusy}
                  checked={
                    Boolean(pagedRows.length) &&
                    pagedRows.every((row) =>
                      selected.includes(rowKey(row, selectionKey)),
                    )
                  }
                  onChange={(event) =>
                    setSelected(
                      event.target.checked
                        ? [
                            ...new Set([
                              ...selected,
                              ...pagedRows
                                .map((row) => rowKey(row, selectionKey))
                                .filter(Boolean),
                            ]),
                          ].slice(0, 100)
                        : selected.filter(
                            (key) =>
                              !pagedRows.some(
                                (row) => rowKey(row, selectionKey) === key,
                              ),
                          ),
                    )
                  }
                />
              </TableHead>
            )}
            {visibleColumns.map((column) => (
              <SortableHeader
                key={column.index}
                label={column.label}
                index={column.index}
                sort={sort}
                onSort={(next) => {
                  setSort(next);
                  setPage(1);
                }}
              />
            ))}
            {actions.some((action) => action.row && !action.detail) && (
              <TableHead scope="col">Actions</TableHead>
            )}
          </TableRow>
        </TableHeader>
        <TableBody>
          {filteredRows.length === 0 && (
            <TableRow>
              <TableCell
                colSpan={
                  visibleColumns.length +
                  (hasBulk ? 1 : 0) +
                  (feature.children ? 1 : 0) +
                  (actions.some((action) => action.row && !action.detail)
                    ? 1
                    : 0)
                }
              >
                No matching resources.
              </TableCell>
            </TableRow>
          )}
          {pagedRows.map(
            (
              { entry, cells, enabled, visible, tones, linkEnabled, rowTone },
              index,
            ) => (
              <ExpandableResourceRow
                key={outputRowKey(feature, entry) || index}
                definition={feature.children}
                rowEntry={entry}
                rowTone={rowTone}
                rowSelected={Boolean(
                  hasBulk &&
                    selected?.includes(rowKey({ entry }, selectionKey)),
                )}
                colSpan={columnCount}
                output={
                  inlineFormKey &&
                  inlineFormKey === outputRowKey(feature, entry)
                    ? actionForm
                    : outputs["row:" + outputRowKey(feature, entry)] && (
                        <ActionOutput
                          result={
                            outputs["row:" + outputRowKey(feature, entry)]
                          }
                          onClose={() =>
                            closeOutput("row:" + outputRowKey(feature, entry))
                          }
                        />
                      )
                }
                {...{ run, evaluate, display, target }}
              >
                {hasBulk && (
                  <TableCell>
                    <input
                      type="checkbox"
                      aria-label={"Select " + rowKey({ entry }, selectionKey)}
                      disabled={
                        !rowKey({ entry }, selectionKey) ||
                        busy ||
                        bulkBusy ||
                        (!selected.includes(rowKey({ entry }, selectionKey)) &&
                          selected.length >= 100)
                      }
                      checked={selected.includes(
                        rowKey({ entry }, selectionKey),
                      )}
                      onChange={(event) =>
                        setSelected(
                          event.target.checked
                            ? [...selected, rowKey({ entry }, selectionKey)]
                            : selected.filter(
                                (key) =>
                                  key !== rowKey({ entry }, selectionKey),
                              ),
                        )
                      }
                    />
                  </TableCell>
                )}
                {visibleColumns.map((column) => (
                  <TableCell key={column.index}>
                    {column.index === visibleColumns[0]?.index &&
                    linkEnabled?.[column.index] !== false &&
                    feature.details &&
                    entry?.[feature.details.row_id] ? (
                      <a
                        className="view-link"
                        href={link(
                          target.id,
                          feature.id,
                          entry[feature.details.row_id],
                        )}
                      >
                        <DisplayCell
                          value={cells[column.index]}
                          column={column}
                          overrideTone={tones?.[column.index]}
                        />
                      </a>
                    ) : (
                      <DisplayCell
                        value={cells[column.index]}
                        column={column}
                        overrideTone={tones?.[column.index]}
                      />
                    )}
                  </TableCell>
                ))}
                {actions.some((action) => action.row && !action.detail) && (
                  <TableCell>
                    <div className="row-actions">
                      {actions
                        .filter(
                          (action) =>
                            action.row &&
                            !action.detail &&
                            visible?.[
                              (feature.actions || []).indexOf(action)
                            ] !== false,
                        )
                        .map((action) => (
                          <span
                            key={action.operation}
                            className="inline-flex"
                            title={
                              action.help || action.confirmation || action.label
                            }
                          >
                            <Button
                              variant={action.variant || "outline"}
                              title={
                                action.help ||
                                action.confirmation ||
                                action.label
                              }
                              aria-label={action.label}
                              aria-expanded={
                                action.presentation?.placement === "row"
                                  ? outputs[
                                      "row:" + outputRowKey(feature, entry)
                                    ]?.operation === action.operation
                                  : undefined
                              }
                              className="h-8 w-8 p-0 [&_span]:sr-only"
                              disabled={
                                busy ||
                                bulkBusy ||
                                enabled?.[
                                  (feature.actions || []).indexOf(action)
                                ] === false ||
                                Boolean(
                                  action.disabled &&
                                    (Array.isArray(entry[action.disabled])
                                      ? entry[action.disabled].length
                                      : entry[action.disabled]),
                                )
                              }
                              onClick={() =>
                                activate(action, entry, display(cells[0]))
                              }
                            >
                              <ActionLabel action={action} />
                            </Button>
                          </span>
                        ))}
                    </div>
                  </TableCell>
                )}
              </ExpandableResourceRow>
            ),
          )}
        </TableBody>
      </Table>
      <TablePagination
        total={filteredRows.length}
        page={currentPage}
        size={pageSize}
        onPage={setPage}
        onSize={(next) => {
          setPageSize(next);
          localStorage.setItem("declarack-page-size", String(next));
        }}
        showEdges
        showRange
      />
    </div>
  );
}
