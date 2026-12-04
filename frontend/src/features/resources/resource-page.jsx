import FormattedValue from "../../components/ui/formatted-value";
import { outputRowKey } from "../../lib/action-output.mjs";
import { mapSummaryPanels } from "../../lib/summary-panels.mjs";
import ResourceSession from "./resource-session";
import ResourceWorkflow from "./resource-workflow";
import useResourceActions from "./use-resource-actions";
import ResourceActionDialog from "./resource-action-dialog";
import ResourceToolbar from "./resource-toolbar";
import ResourceSummary from "./resource-summary";
import { mapTableRows } from "../../lib/table-rows.mjs";
import { selectionOptions } from "../../lib/resource-capabilities.mjs";
import React, { useEffect, useState } from "react";
import { readPreference } from "../../lib/preferences.mjs";
import { sortRows } from "../../lib/sort-rows.mjs";
import Workflow from "../workflows/workflow";
import BulkActions from "./bulk-actions";
import { filterRows } from "../../lib/table-tools.mjs";
import { startAutoRefresh } from "../../lib/auto-refresh.mjs";

import RelatedResources from "./related-resources";
import { StructuredValue } from "../../components/ui/json-inspector";
import PageActionOutput from "../../components/ui/action-output";

import { ArrowLeft } from "lucide-react";
import { Alert, Card } from "../../components/ui/primitives";

import { at, display, evaluate } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";

import CollectionStatus from "./collection-status";
import ResourceTable from "./resource-table";

const EMPTY = Object.freeze({});

export default function ResourcePage({
  target,
  feature,
  item,
  api,
  revision,
  selectedValue,
  onChanged,
  initialInputs = EMPTY,
}) {
  const link = useWorkspaceLink();
  const [options, setOptions] = useState([]);
  const selector = feature.selector;
  const selectorInput = selector?.input;
  const [selection, setSelection] = useState(
    selectedValue ?? initialInputs[selectorInput] ?? selector?.all?.value ?? "",
  );
  const selectionInputs = {
    ...initialInputs,
    ...(selectorInput && selection ? { [selectorInput]: selection } : {}),
  };
  const [result, setResult] = useState();
  const [rows, setRows] = useState([]);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [density, setDensity] = useState(
    () => readPreference("declarack-density") || "compact",
  );
  const [hiddenColumns, setHiddenColumns] = useState(() => {
    try {
      return (
        JSON.parse(readPreference("declarack-columns-" + feature.id)) ||
        (feature.columns || [])
          .filter(
            (column) =>
              column.optional_by_provider?.[target.provider] ?? column.optional,
          )
          .map((column) => column.label)
      );
    } catch {
      return [];
    }
  });
  const visibleColumns = (feature.columns || [])
    .map((column, index) => ({ ...column, index }))
    .filter((column) => !hiddenColumns.includes(column.label));
  function toggleColumn(label) {
    const next = hiddenColumns.includes(label)
      ? hiddenColumns.filter((value) => value !== label)
      : [...hiddenColumns, label];
    if (next.length >= (feature.columns || []).length) return;
    setHiddenColumns(next);
    localStorage.setItem(
      "declarack-columns-" + feature.id,
      JSON.stringify(next),
    );
  }

  const terminalMode = item?.startsWith("~terminal:");
  const fileMode = item?.startsWith("~files:");
  const creating = item === "~new" && Boolean(feature.workflow?.create_label);
  const details =
    item !== undefined && !creating && !terminalMode && !fileMode
      ? feature.details
      : undefined;
  const workflow =
    feature.workflow &&
    (creating || (details && !feature.workflow.create_only));
  const [cards, setCards] = useState([]);
  const [panels, setPanels] = useState([]);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState({});
  const [selected, setSelected] = useState([]);
  const [refreshInterval, setRefreshInterval] = useState(
    feature.refresh_interval || 0,
  );
  const [bulkBusy, setBulkBusy] = useState(false);
  const selectionKey = feature.selection_key || feature.details?.row_id;
  const hasBulk = Boolean(
    selectionKey && feature.actions.some((action) => action.bulk),
  );
  const [pageSize, setPageSize] = useState(() => {
    const saved = Number(readPreference("declarack-page-size"));
    return [10, 25, 50, 100, 250].includes(saved) ? saved : 25;
  });
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({ column: null, direction: "asc" });
  useEffect(() => {
    setPage(1);
  }, [search, pageSize, filters]);
  const run = (name, inputs, options = {}) =>
    api(
      "v1/targets/" +
        encodeURIComponent(target.id) +
        "/operations/" +
        encodeURIComponent(name) +
        "/run",
      "POST",
      inputs,
      options,
    ).then((response) => response.result);

  async function updateResult(raw) {
    setResult(raw);
    if (feature.cards) {
      setCards(
        await Promise.all(
          feature.cards.map(async (card) => ({
            ...card,
            result: await evaluate(card.value, raw),
            detail: card.caption
              ? await evaluate(card.caption, raw)
              : undefined,
          })),
        ),
      );
      setPanels(await mapSummaryPanels(feature.panels || [], raw, evaluate));
      return;
    }
    if (details) {
      setRows(
        await Promise.all(
          details.fields.map(async (field) => [
            field.label,
            await evaluate(field.value, raw),
          ]),
        ),
      );
      return;
    }
    setSelected([]);
    setRows(await mapTableRows(feature, raw, evaluate));
  }

  async function collect() {
    clearOutputs();
    setBusy(true);
    setError("");
    try {
      const inputs = details ? { [details.input]: item } : selectionInputs;
      await updateResult(
        await run(details?.operation || feature.operation, inputs),
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const {
    pending,
    setPending,
    notice,
    outputs,
    closeOutput,
    clearOutputs,
    actions,
    activate,
    saveAction,
  } = useResourceActions({
    feature,
    target,
    item,
    details,
    result,
    selection,
    selectionInputs,
    selectorInput,
    bulkBusy,
    run,
    updateResult,
    collect,
    onChanged,
    setBusy,
    setError,
  });

  useEffect(() => {
    if (!feature.selector || details) return;
    let active = true;
    run(selector.operation, selector.inputs || {})
      .then(async (data) => {
        const values = await selectionOptions(selector, data, evaluate);
        if (!active) return;
        setOptions(values);
        setSelection((previous) =>
          selector.all?.value === previous ||
          values.some((option) => option.value === previous)
            ? previous
            : selector.all?.value || values[0]?.value || "",
        );
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [feature.selector, revision]);

  useEffect(() => {
    if (
      !fileMode &&
      !terminalMode &&
      !creating &&
      (details || !feature.manual) &&
      (!selector || selection)
    )
      collect();
  }, [revision, selection]);

  useEffect(() => {
    if (
      details ||
      creating ||
      fileMode ||
      terminalMode ||
      feature.manual ||
      busy ||
      bulkBusy ||
      pending ||
      selected.length ||
      !result
    )
      return;
    return startAutoRefresh({ seconds: refreshInterval, read: collect });
  }, [
    refreshInterval,
    busy,
    bulkBusy,
    pending,
    selection,
    details,
    creating,
    fileMode,
    terminalMode,
    feature.manual,
    result,
    selected.length,
  ]);

  if (fileMode || terminalMode)
    return (
      <ResourceSession
        {...{
          fileMode,
          actions,
          item,
          run,
          feature,
          target,
          terminalMode,
          revision,
        }}
      />
    );
  const title = creating
    ? feature.workflow.create_label
    : details
      ? display(at(result, details.title) || item)
      : feature.title;
  const back = () => {
    location.hash = link(target.id, feature.id);
  };
  const filteredRows = details
    ? rows
    : sortRows(filterRows(rows, search, filters), sort.column, sort.direction);
  const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pagedRows = filteredRows.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize,
  );
  if (workflow && (creating || !feature.workflow.embedded))
    return (
      <ResourceWorkflow
        onChanged={onChanged}
        {...{
          target,
          feature,
          title,
          error,
          creating,
          actions,
          busy,
          result,
          activate,
          outputs,
          closeOutput,
          run,
          EMPTY,
          api,
          collect,
          back,
        }}
      />
    );
  const inlineFormKey =
    !details && pending?.entry && !pending.action.confirmation
      ? outputRowKey(feature, pending.entry)
      : null;
  const actionForm = pending && (
    <ResourceActionDialog
      {...{
        pending,
        busy,
        setPending,
        saveAction,
        target,
        error,
        selectorInput,
        selection,
        selector,
        options,
      }}
    />
  );
  if (feature.cards)
    return <ResourceSummary {...{ feature, error, cards, target, panels }} />;
  return (
    <>
      {details && (
        <a className="view-link back-link" href={link(target.id, feature.id)}>
          <ArrowLeft className="size-4" aria-hidden="true" /> Back to{" "}
          {feature.title.toLowerCase()}
        </a>
      )}
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {feature.description && <p>{feature.description}</p>}
        </div>
      </div>
      <Card className={"detail-body density-" + density}>
        <ResourceToolbar
          {...{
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
          }}
        />
        {!details && hasBulk && (
          <BulkActions
            {...{ target, feature, api }}
            keys={selected}
            inputs={selectionInputs}
            disabled={busy}
            onBusyChange={setBulkBusy}
            onClear={() => setSelected([])}
            onComplete={async () => {
              await collect();
              await onChanged?.();
            }}
          />
        )}
        {!inlineFormKey && actionForm}
        {notice && <Alert>{notice}</Alert>}
        <PageActionOutput
          result={outputs.page}
          onClose={() => closeOutput("page")}
        />

        {error && !pending && (
          <Alert variant="destructive" role="alert">
            {error}
          </Alert>
        )}
        {result?.warning && <Alert>{result.warning}</Alert>}
        {feature.collection_status && result && (
          <CollectionStatus
            definition={feature.collection_status}
            data={result}
            evaluate={evaluate}
          />
        )}

        {details && result && feature.children && (
          <RelatedResources
            definition={feature.children}
            entry={result}
            {...{ run, evaluate, display, target }}
          />
        )}
        {details && result && feature.workflow?.embedded && (
          <Workflow
            definition={feature.workflow}
            feature={{
              ...feature,
              targetLabel: target.label,
              provider: target.provider,
            }}
            entry={result}
            creating={false}
            {...{ run, evaluate, display, api }}
            reload={collect}
            back={back}
            open={(id) => {
              location.hash = link(target.id, feature.id, id);
            }}
          />
        )}
        {details ? (
          <dl className="detail-grid">
            {rows.map(([label, value], index) => (
              <div key={index}>
                <dt>{label}</dt>
                <dd>
                  {details.fields[index]?.format ? (
                    <FormattedValue
                      value={value}
                      format={details.fields[index].format}
                    />
                  ) : (
                    <StructuredValue value={value} />
                  )}
                </dd>
              </div>
            ))}
          </dl>
        ) : rows.length ? (
          <ResourceTable
            {...{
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
              outputs,
              closeOutput,
              inlineFormKey,
              actionForm,
              pageSize,
              setPageSize,
              currentPage,
              pageCount,
            }}
          />
        ) : (
          <p className="empty">
            {result !== undefined
              ? "No matching resources."
              : feature.manual
                ? "Collect data when you need it."
                : busy
                  ? "Loading…"
                  : ""}
          </p>
        )}
      </Card>
    </>
  );
}
