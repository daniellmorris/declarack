import React from "react";

import ConfirmationDialog from "../../components/ui/confirmation-dialog";

import {
  Alert,
  Button,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";
import { display } from "../../lib/view-values.mjs";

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
  return (
    <ConfirmationDialog
      modal={Boolean(pending.action.confirmation)}
      title={pending.action.label}
      busy={busy}
      onCancel={() => setPending(null)}
    >
      <form
        className="editor-form confirmation rounded-lg border border-border bg-elevated/45 p-4"
        onSubmit={saveAction}
      >
        {!pending.action.confirmation && <h2>{pending.action.label}</h2>}
        {pending.action.confirmation && (
          <p className="text-sm text-muted-foreground">
            Target: {target.label}
            {pending.entry &&
              " · " +
                display(
                  pending.entry.Name ||
                    pending.entry.name ||
                    pending.entry.Spec?.Name ||
                    pending.entry.Names ||
                    pending.entry.RepoTags ||
                    pending.entry.Id ||
                    pending.entry.ID,
                )}
            .
          </p>
        )}
        {error && pending.action.confirmation && (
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
                    selection === selector?.all?.value ? "" : selection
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
                <Select name={name} defaultValue={schema.default}>
                  {schema.choices.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </Select>
              ) : schema.type === "object" || schema.type === "list" ? (
                <Textarea
                  name={name}
                  rows={6}
                  defaultValue={JSON.stringify(
                    schema.default ?? (schema.type === "list" ? [] : {}),
                    null,
                    2,
                  )}
                  required={schema.required !== false}
                />
              ) : (
                <Input
                  name={name}
                  defaultValue={
                    schema.type === "boolean" ? undefined : schema.default
                  }
                  defaultChecked={
                    schema.type === "boolean"
                      ? Boolean(schema.default)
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
