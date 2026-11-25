import React, { useEffect, useRef } from "react";

import ConfirmationDialog from "../../components/ui/confirmation-dialog";

import {
  Alert,
  Button,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";

export default function ResourceActionDialog({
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
}) {
  const form = useRef(null);
  useEffect(() => {
    if (!pending.action.confirmation) {
      form.current?.scrollIntoView({ block: "nearest" });
      form.current
        ?.querySelector("input, select, textarea")
        ?.focus({ preventScroll: true });
    }
  }, [pending.action, pending.entry]);
  const values = pending.values || {};
  return (
    <ConfirmationDialog
      modal={Boolean(pending.action.confirmation)}
      title={pending.action.label}
      busy={busy}
      onCancel={() => setPending(null)}
    >
      <form
        ref={form}
        className="action-output editor-form confirmation rounded-lg border border-border bg-elevated/45 p-4"
        onSubmit={saveAction}
        onChange={(event) => {
          const field = event.target;
          if (field.name)
            setPending(
              (current) =>
                current && {
                  ...current,
                  values: {
                    ...current.values,
                    [field.name]:
                      field.type === "checkbox" ? field.checked : field.value,
                  },
                },
            );
        }}
      >
        {!pending.action.confirmation && <h2>{pending.action.label}</h2>}
        <p className="break-words text-sm text-muted-foreground">
          Target: {target.label}
          {pending.resourceLabel && " · " + pending.resourceLabel}.
        </p>
        {error && (
          <Alert variant="destructive" role="alert">
            {error}
          </Alert>
        )}
        {pending.action.confirmation && <p>{pending.action.confirmation}</p>}
        {pending.action.help &&
          pending.action.help !== pending.action.confirmation && (
            <p className="text-sm text-muted-foreground">
              {pending.action.help}
            </p>
          )}
        {Object.entries(pending.action.inputs)
          .filter(([name]) => !pending.entry || !pending.action.row?.[name])
          .map(([name, schema]) => (
            <label key={name}>
              {schema.label || name.replaceAll("_", " ")}
              {name === selectorInput ? (
                <Select
                  name={name}
                  required
                  defaultValue={
                    values[name] ??
                    (selection === selector?.all?.value ? "" : selection)
                  }
                >
                  <option value="">
                    Choose {selector.label.toLowerCase()}
                  </option>
                  {options.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              ) : schema.type === "choice" ? (
                <Select
                  name={name}
                  defaultValue={values[name] ?? schema.default}
                >
                  {schema.choices.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </Select>
              ) : schema.type === "object" || schema.type === "list" ? (
                <Textarea
                  name={name}
                  rows={6}
                  defaultValue={
                    values[name] ??
                    JSON.stringify(
                      schema.default ?? (schema.type === "list" ? [] : {}),
                      null,
                      2,
                    )
                  }
                  required={schema.required !== false}
                />
              ) : (
                <Input
                  name={name}
                  defaultValue={
                    schema.type === "boolean"
                      ? undefined
                      : (values[name] ?? schema.default)
                  }
                  defaultChecked={
                    schema.type === "boolean"
                      ? Boolean(values[name] ?? schema.default)
                      : undefined
                  }
                  required={
                    schema.required !== false && schema.type !== "boolean"
                  }
                  min={schema.min}
                  max={schema.max}
                  type={
                    schema.type === "integer"
                      ? "number"
                      : schema.type === "boolean"
                        ? "checkbox"
                        : "text"
                  }
                />
              )}
            </label>
          ))}
        <div className="row-actions">
          <Button variant={pending.action.variant} disabled={busy}>
            {busy
              ? "Working…"
              : pending.action.confirmation
                ? "Confirm"
                : "Apply"}
          </Button>
          <Button
            data-dialog-cancel
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => setPending(null)}
          >
            Cancel
          </Button>
        </div>
      </form>
    </ConfirmationDialog>
  );
}
