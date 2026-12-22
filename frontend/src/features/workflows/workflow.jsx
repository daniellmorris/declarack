import React, { useEffect, useState, useRef } from "react";
import {
  initializeForm,
  normalizeForm,
  workflowDefaults,
  mappedReset,
} from "../../lib/workflow-values.mjs";
import DynamicSelect from "../../components/ui/dynamic-select";
import { dependentFields } from "../../lib/form-options.mjs";
import StructuredField from "../../components/ui/structured-field";
import { RunSteps } from "../operations/operation-runs";
import { awaitOperationRun } from "../../lib/operation-run.mjs";
import ChangeReview from "../../components/ui/change-review";
import ActionLabel from "../../components/ui/action-label";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";

const read = (data, key) =>
  key?.split(".").reduce((value, part) => value?.[part], data);
const matches = (data, rule) =>
  Object.entries(rule || {}).every(
    ([key, expected]) => read(data, key) === expected,
  );
const present = (value) =>
  Array.isArray(value)
    ? value.length > 0
    : value !== undefined && value !== null && value !== "" && value !== false;

export default function Workflow({
  definition,
  feature,
  creating,
  entry,
  run,
  evaluate,
  display,
  reload,
  back,
  open,
  api,
  onCompleted,
}) {
  const [touched, setTouched] = useState({});
  const [form, setForm] = useState(() => ({
    ...workflowDefaults(definition, feature.provider),
    ...entry,
  }));
  const [initializing, setInitializing] = useState(
    Boolean(definition.initial || definition.seed),
  );
  const normalized = normalizeForm(definition.fields, form);
  const [results, setResults] = useState({});
  const [activeRun, setActiveRun] = useState(null);
  const [runId, setRunId] = useState(null);
  const resets = useRef(0),
    pendingReset = useRef(false),
    monitor = useRef(null);
  const [resetting, setResetting] = useState(false);
  useEffect(() => () => monitor.current?.abort(), []);
  const [summary, setSummary] = useState([]);
  const [panel, setPanel] = useState([]);
  const [confirmation, setConfirmation] = useState(null);
  const [error, setError] = useState("");
  const [output, setOutput] = useState("");
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [optionStates, setOptionStates] = useState({});
  const context = {
    form: normalized.values,
    entry: { running: false, ...entry },
    creating,
    results,
    provider: feature.provider,
  };
  const visibleFields = definition.fields.filter((field) =>
    matches(context, field.when),
  );
  useEffect(() => {
    let active = true;
    ++resets.current;
    if (definition.initial || definition.seed) {
      setInitializing(true);
      initializeForm(definition, entry, feature.provider, evaluate)
        .then((value) => {
          if (active) {
            setForm(value);
            setTouched({});
            setResults({});
            setDirty(false);
            setInitializing(false);
          }
        })
        .catch((err) => {
          if (active) setError(err.message);
        });
    }
    Promise.all(
      (definition.summary || []).map(async (field) => [
        field.label,
        await evaluate(field.value, entry),
      ]),
    )
      .then((items) => {
        if (active) setSummary(items.filter(([, value]) => present(value)));
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    Promise.all(
      (definition.summary_panel?.fields || []).map(async (field) => ({
        ...field,
        value: await evaluate(field.value, entry),
      })),
    )
      .then((fields) => {
        if (active) setPanel(fields.filter((field) => present(field.value)));
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [entry]);

  async function change(field, value) {
    if (pendingReset.current) return;
    const generation = ++resets.current;
    const cleared = dependentFields(definition.fields, [field.key]);
    setTouched((previous) => ({
      ...previous,
      [field.key]: true,
      ...Object.fromEntries(cleared.map((key) => [key, false])),
    }));
    setForm((current) => ({
      ...current,
      [field.key]: value,
      ...Object.fromEntries(cleared.map((key) => [key, ""])),
    }));
    setConfirmation(null);
    setActiveRun(null);
    setRunId(null);
    if (field.changes_source || definition.review || cleared.length) {
      setDirty(true);
      setResults({});
    }
    if (field.reset) {
      setForm((current) => ({
        ...current,
        ...field.reset,
        ...Object.fromEntries(
          dependentFields(definition.fields, Object.keys(field.reset)).map(
            (key) => [key, ""],
          ),
        ),
      }));
      setResults((current) =>
        Object.fromEntries(
          Object.entries(current).filter(
            ([key]) => !field.reset_results?.includes(key),
          ),
        ),
      );
    }
    if (field.reset_map) {
      pendingReset.current = true;
      setResetting(true);
      try {
        const values = await mappedReset(
          field,
          { ...context, form: { ...normalized.values, [field.key]: value } },
          evaluate,
        );
        if (resets.current === generation)
          setForm((current) => ({
            ...current,
            ...values,
            ...Object.fromEntries(
              dependentFields(definition.fields, Object.keys(values)).map(
                (key) => [key, ""],
              ),
            ),
          }));
      } catch (error) {
        setError(error.message);
      } finally {
        pendingReset.current = false;
        setResetting(false);
      }
    }
  }

  function fieldError(field) {
    if (normalized.errors[field.key]) return normalized.errors[field.key];
    if (
      field.options_from &&
      !field.required &&
      (form[field.key] === undefined ||
        form[field.key] === null ||
        form[field.key] === "")
    )
      return;
    if (field.options_from && !field.allow_custom) {
      const source = optionStates[field.key];
      if (source?.state !== "ready")
        return "Load valid options before continuing.";
      if (form[field.key] && !source.values.includes(String(form[field.key])))
        return "Choose a value from the loaded options.";
    }
  }

  async function fileValue(field, file) {
    setError("");
    if (!file) {
      change(field, undefined);
      return;
    }
    if (file.size > 500 * 1024) {
      change(field, undefined);
      setError("Choose a file no larger than 500 KiB.");
      return;
    }
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (const byte of bytes) binary += String.fromCharCode(byte);
      change(field, btoa(binary));
    } catch (err) {
      setError(err.message);
    }
  }

  async function execute(action) {
    const inputs = { ...action.values };
    if (
      initializing ||
      pendingReset.current ||
      visibleFields.some((field) => fieldError(field))
    ) {
      setError("Correct the form fields before continuing.");
      return;
    }
    try {
      for (const [name, expression] of Object.entries(action.map || {}))
        inputs[name] = await evaluate(expression, context);
    } catch (err) {
      setError(err.message);
      return;
    }
    for (const [name, path] of Object.entries(action.bind || {})) {
      if (
        path.startsWith("form.") &&
        !visibleFields.some((field) => field.key === path.slice(5))
      )
        continue;
      const value = read(context, path);
      if (value != null) inputs[name] = value;
    }
    if (
      action.validate &&
      visibleFields.some(
        (field) =>
          field.required &&
          (form[field.key] == null ||
            form[field.key] === "" ||
            (Array.isArray(form[field.key]) && !form[field.key].length)),
      )
    ) {
      setError("Fill in the required fields.");
      return;
    }
    setBusy(true);
    setError("");
    setOutput("");
    try {
      let response = await run(action.operation, inputs);
      if (action.await_run && response.run_id) {
        setRunId(response.run_id);
        setConfirmation(null);
        monitor.current = new AbortController();
        response = await awaitOperationRun(response.run_id, {
          api,
          onUpdate: setActiveRun,
          signal: monitor.current.signal,
        });
      }
      setConfirmation(null);
      if (action.reset)
        setForm((current) => ({
          ...current,
          ...Object.fromEntries(
            action.reset.map((key) => [key, definition.defaults?.[key] ?? ""]),
          ),
        }));
      if (action.store)
        setResults((previous) => ({ ...previous, [action.store]: response }));
      if (action.validate) setDirty(false);
      setOutput(
        action.output ? response[action.output] || "" : action.success || "",
      );
      await onCompleted?.(action);
      if (action.open_result && read(response, action.open_result))
        open(read(response, action.open_result));
      else if (action.back) back();
      else if (creating && action.open) open(inputs[action.open]);
      else if (action.reload) await reload();
    } catch (err) {
      setConfirmation(null);
      setError(err.message);
      if (err.status === 409 && action.needs === "results.preview.digest") {
        setResults(({ preview: _preview, ...current }) => current);
      }
      if (err.details?.run_id) setRunId(err.details.run_id);
      if (action.reload && action.reload_on_error !== false && !creating)
        await reload();
    } finally {
      setBusy(false);
    }
  }

  function renderField(field) {
    const value = form[field.key];
    const validationError = touched[field.key]
      ? normalized.errors[field.key]
      : undefined;
    const disabled =
      busy ||
      resetting ||
      initializing ||
      (field.locked && matches(context, field.locked));
    if (field.options_from)
      return (
        <div key={field.key}>
          <DynamicSelect
            {...{ field, value, context, run, evaluate, disabled }}
            onChange={(value) => change(field, value)}
            onStatus={(status) =>
              setOptionStates((previous) =>
                JSON.stringify(previous[field.key]) === JSON.stringify(status)
                  ? previous
                  : { ...previous, [field.key]: status },
              )
            }
          />
          {validationError && (
            <p className="text-xs text-destructive">{validationError}</p>
          )}
        </div>
      );
    if (field.type === "selection") {
      const choices = read(context, field.source);
      return (
        <Alert className="space-y-3" key={field.key}>
          <h2>{field.label}</h2>
          {field.description && <p>{field.description}</p>}
          {read(context, field.warnings)?.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
          {choices && !choices.length && (
            <p>{field.empty || "No eligible items found."}</p>
          )}
          {choices?.map((item, index) => {
            const selected = Array.isArray(value) ? value : [];
            const choice = field.value_key ? item[field.value_key] : item;
            const checked = selected.includes(choice);
            return (
              <label className="stack-checkbox" key={index}>
                <Input
                  type="checkbox"
                  checked={checked}
                  disabled={
                    busy || (!checked && selected.length >= field.limit)
                  }
                  onChange={(event) =>
                    change(
                      field,
                      event.target.checked
                        ? [...selected, choice]
                        : selected.filter((value) => value !== choice),
                    )
                  }
                />
                {field.label_fields
                  .map((key) => display(item[key]))
                  .join(" · ")}
              </label>
            );
          })}
        </Alert>
      );
    }
    if (["key-value", "collection", "string-list"].includes(field.type))
      return (
        <StructuredField
          key={field.key}
          {...{ field, value, disabled }}
          typedValue={normalized.values[field.key]}
          error={validationError}
          onChange={(value) => change(field, value)}
        />
      );
    if (field.type === "json")
      return (
        <label key={field.key}>
          {field.label}
          <Textarea
            aria-label={field.label}
            value={
              typeof value === "string"
                ? value
                : JSON.stringify(
                    value ?? (field.json_type === "array" ? [] : {}),
                    null,
                    2,
                  )
            }
            rows={field.rows || 7}
            spellCheck={false}
            aria-invalid={Boolean(validationError)}
            disabled={disabled || initializing}
            onChange={(event) => change(field, event.target.value)}
          />
          {field.description && (
            <small className="text-muted-foreground">{field.description}</small>
          )}
          {validationError && (
            <small className="text-destructive">{validationError}</small>
          )}
        </label>
      );
    if (field.type === "checkbox")
      return (
        <label className="stack-checkbox" key={field.key}>
          <Input
            aria-label={field.label}
            type="checkbox"
            checked={Boolean(value)}
            disabled={disabled}
            onChange={(event) => change(field, event.target.checked)}
          />
          {field.label}
        </label>
      );
    return (
      <label key={field.key}>
        {field.label}
        {field.type === "textarea" ? (
          <Textarea
            aria-label={field.label}
            value={value || ""}
            rows={field.rows || 7}
            spellCheck={false}
            disabled={disabled}
            onChange={(event) => change(field, event.target.value)}
          />
        ) : field.type === "select" ? (
          <Select
            aria-label={field.label}
            value={value || ""}
            disabled={disabled}
            onChange={(event) => change(field, event.target.value)}
          >
            {Object.entries(field.choices || {}).map(([option, label]) => (
              <option key={option} value={option}>
                {label}
              </option>
            ))}
          </Select>
        ) : field.type === "file" ? (
          <Input
            aria-label={field.label}
            type="file"
            disabled={disabled}
            onChange={(event) => fileValue(field, event.target.files[0])}
          />
        ) : (
          <Input
            aria-label={field.label}
            type={field.type || "text"}
            min={field.min}
            max={field.max}
            step={field.integer ? 1 : undefined}
            maxLength={field.max_length}
            value={value ?? ""}
            disabled={disabled}
            autoComplete={field.type === "password" ? "new-password" : "off"}
            onChange={(event) =>
              change(
                field,
                field.type === "number" && event.target.value !== ""
                  ? Number(event.target.value)
                  : event.target.value,
              )
            }
          />
        )}
        {validationError && (
          <small className="text-destructive">{validationError}</small>
        )}
        {field.description && (
          <small className="text-muted-foreground">{field.description}</small>
        )}
      </label>
    );
  }

  function renderAction(action) {
    const message =
      action.confirmation ||
      action.confirmation_by?.choices[
        read(context, action.confirmation_by.field)
      ];
    const disabled =
      busy ||
      resetting ||
      initializing ||
      visibleFields.some((field) => fieldError(field)) ||
      (action.clean && dirty) ||
      (action.needs && !present(read(context, action.needs))) ||
      (action.disabled && present(read(context, action.disabled)));
    return (
      <Button
        key={action.label}
        variant={action.variant || (action.primary ? "default" : "outline")}
        title={action.help || message || action.label}
        disabled={disabled}
        onClick={() =>
          message ? setConfirmation({ action, message }) : execute(action)
        }
      >
        <ActionLabel action={action} />
      </Button>
    );
  }

  const visibleActions = definition.actions.filter((action) =>
    matches(context, action.when),
  );
  const groups = definition.sections || [{ id: undefined }];
  return (
    <>
      {panel.length > 0 && (
        <Card
          className="space-y-3 p-4"
          aria-label={definition.summary_panel.title}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">
              {definition.summary_panel.title}
            </h2>
            {!creating && (
              <Button
                variant="outline"
                disabled={dirty || busy}
                onClick={reload}
              >
                Refresh status
              </Button>
            )}
          </div>
          <dl className="grid gap-3 sm:grid-cols-2">
            {panel.map(({ label, value, run_link: runLink }) => (
              <div key={label} className="min-w-0">
                <dt className="text-sm text-muted-foreground">{label}</dt>
                <dd className="break-all">
                  {runLink && /^[a-f0-9]{32}$/.test(value) ? (
                    <a className="view-link" href={"#/~runs/" + value}>
                      View operation run
                    </a>
                  ) : (
                    display(value)
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </Card>
      )}
      {summary.length > 0 && (
        <dl>
          {summary.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{display(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {definition.readout &&
        (entry[definition.readout.download] ? (
          <Button asChild variant="outline">
            <a
              download={entry[definition.readout.filename]}
              href={
                "data:application/octet-stream;base64," +
                entry[definition.readout.download]
              }
            >
              Download file
            </a>
          </Button>
        ) : (
          entry[definition.readout.text] !== undefined && (
            <pre>{entry[definition.readout.text]}</pre>
          )
        ))}
      <div className={definition.sections ? "workflow-sections" : ""}>
        {groups.map((group) => {
          const fields = visibleFields.filter(
            (field) => field.section === group.id,
          );
          const actions = visibleActions.filter(
            (action) => action.section === group.id,
          );
          if (!fields.length && !actions.length) return null;
          const Section = group.collapsible ? "details" : "div";
          return (
            <Section
              key={group.id || "default"}
              open={group.collapsible ? !group.collapsed : undefined}
              className={definition.sections ? "workflow-section" : ""}
            >
              {group.title &&
                (group.collapsible ? (
                  <summary className="cursor-pointer font-semibold">
                    {group.title}
                  </summary>
                ) : (
                  <h2>{group.title}</h2>
                ))}
              {fields.length > 0 && (
                <div className="editor-form">{fields.map(renderField)}</div>
              )}
              {actions.length > 0 && (
                <div className="row-actions editor-actions">
                  {actions.map(renderAction)}
                </div>
              )}
            </Section>
          );
        })}
      </div>
      {activeRun && <RunSteps run={activeRun} />}
      {runId && !activeRun && (
        <a className="view-link" href={"#/~runs/" + runId}>
          View operation {runId.slice(0, 12)}
        </a>
      )}
      {definition.review && (
        <ChangeReview value={read(context, definition.review)} />
      )}
      {confirmation && (
        <ConfirmationDialog
          title={confirmation.action.label}
          busy={busy}
          onCancel={() => setConfirmation(null)}
        >
          <div className="space-y-4">
            {error && (
              <Alert variant="destructive" role="alert">
                {error}
              </Alert>
            )}
            <p>
              {confirmation.message} Target: {feature.targetLabel}.
            </p>
            {definition.review && (
              <ChangeReview value={read(context, definition.review)} />
            )}
            <div className="row-actions">
              <Button
                variant="destructive"
                disabled={busy}
                onClick={() => execute(confirmation.action)}
              >
                Confirm
              </Button>
              <Button
                data-dialog-cancel
                variant="outline"
                disabled={busy}
                onClick={() => setConfirmation(null)}
              >
                Cancel
              </Button>
            </div>
          </div>
        </ConfirmationDialog>
      )}
      {busy && <p role="status">Working…</p>}
      {output && <pre role="status">{output}</pre>}
      {error && (
        <pre className="form-error" role="alert">
          {error}
        </pre>
      )}
    </>
  );
}
