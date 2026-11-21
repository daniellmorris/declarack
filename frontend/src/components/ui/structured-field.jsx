import React, { useState } from "react";
import { Button, Input, Textarea, Select } from "./primitives";

export default function StructuredField({
  field,
  value,
  typedValue,
  error,
  disabled,
  onChange,
}) {
  const [advanced, setAdvanced] = useState(typeof value === "string");
  let rows = [];
  if (field.type === "key-value")
    rows = Array.isArray(value)
      ? value
      : Object.entries(typedValue || value || {}).map(([key, value]) => ({
          key,
          value,
        }));
  else rows = Array.isArray(value) ? value : typedValue || [];
  const columns =
    field.type === "key-value"
      ? [
          { key: "key", label: "Key", required: true },
          { key: "value", label: "Value" },
        ]
      : field.item_fields || [];
  function update(index, key, value) {
    onChange(
      rows.map((row, number) =>
        number === index
          ? field.type === "string-list"
            ? value
            : { ...row, [key]: value }
          : row,
      ),
    );
  }
  function add() {
    onChange([
      ...rows,
      field.type === "string-list"
        ? ""
        : Object.fromEntries(
            columns.map((column) => [
              column.key,
              column.default ?? (column.type === "checkbox" ? false : ""),
            ]),
          ),
    ]);
  }
  return (
    <fieldset className="my-3 space-y-2" disabled={disabled}>
      <legend className="font-medium">{field.label}</legend>
      {field.description && (
        <p className="text-xs text-muted-foreground">{field.description}</p>
      )}
      <Button
        type="button"
        variant="outline"
        disabled={disabled || Boolean(error)}
        onClick={() => {
          onChange(advanced ? typedValue : JSON.stringify(typedValue, null, 2));
          setAdvanced(!advanced);
        }}
      >
        {advanced ? "Use rows" : "Advanced JSON"}
      </Button>
      {advanced ? (
        <Textarea
          aria-label={field.label + " JSON"}
          rows={field.rows || 7}
          value={
            typeof value === "string"
              ? value
              : JSON.stringify(typedValue, null, 2)
          }
          onChange={(event) => onChange(event.target.value)}
          aria-invalid={Boolean(error)}
        />
      ) : (
        <>
          {rows.map((row, index) => (
            <div
              key={index}
              className="flex flex-wrap items-end gap-2 rounded-md border border-border p-2"
            >
              {field.type === "string-list" ? (
                <Input
                  aria-label={field.label + " row " + (index + 1)}
                  value={row}
                  onChange={(event) => update(index, null, event.target.value)}
                />
              ) : (
                columns.map((column) => (
                  <label className="min-w-32 flex-1 text-xs" key={column.key}>
                    {column.label}
                    {column.type === "select" ? (
                      <Select
                        aria-label={
                          field.label +
                          " row " +
                          (index + 1) +
                          " " +
                          column.label
                        }
                        value={row[column.key] ?? ""}
                        onChange={(event) =>
                          update(index, column.key, event.target.value)
                        }
                      >
                        <option value="">Select…</option>
                        {Object.entries(column.choices).map(
                          ([value, label]) => (
                            <option key={value} value={value}>
                              {label}
                            </option>
                          ),
                        )}
                      </Select>
                    ) : (
                      <Input
                        aria-label={
                          field.label +
                          " row " +
                          (index + 1) +
                          " " +
                          column.label
                        }
                        type={
                          column.type === "checkbox"
                            ? "checkbox"
                            : column.type === "number"
                              ? "number"
                              : "text"
                        }
                        value={
                          column.type === "checkbox"
                            ? undefined
                            : (row[column.key] ?? "")
                        }
                        checked={
                          column.type === "checkbox"
                            ? Boolean(row[column.key])
                            : undefined
                        }
                        min={column.min}
                        max={column.max}
                        onChange={(event) =>
                          update(
                            index,
                            column.key,
                            column.type === "checkbox"
                              ? event.target.checked
                              : column.type === "number"
                                ? event.target.value === ""
                                  ? ""
                                  : Number(event.target.value)
                                : event.target.value,
                          )
                        }
                      />
                    )}
                  </label>
                ))
              )}
              <Button
                type="button"
                variant="outline"
                aria-label={"Remove " + field.label + " row " + (index + 1)}
                onClick={() =>
                  onChange(rows.filter((_, number) => number !== index))
                }
              >
                Remove
              </Button>
            </div>
          ))}
          {!rows.length && (
            <p className="text-xs text-muted-foreground">No rows.</p>
          )}
          <Button
            type="button"
            variant="outline"
            disabled={rows.length >= (field.max_items || 256)}
            onClick={add}
          >
            Add row
          </Button>
        </>
      )}
      {error && (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </fieldset>
  );
}
