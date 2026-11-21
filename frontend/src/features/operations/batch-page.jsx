import React, { useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Textarea,
} from "../../components/ui/primitives";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";

export default function BatchPage({
  definition,
  targets,
  api,
  evaluate,
  display,
}) {
  const [selected, setSelected] = useState(definition.targets);
  const [inputs, setInputs] = useState(() =>
    Object.fromEntries(
      Object.entries(definition.inputs)
        .filter(([, schema]) => "default" in schema)
        .map(([key, schema]) => [
          key,
          ["object", "list"].includes(schema.type)
            ? JSON.stringify(schema.default, null, 2)
            : schema.default,
        ]),
    ),
  );
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  async function run() {
    setBusy(true);
    setError("");
    setResults(null);
    setConfirm(false);
    try {
      const params = {};
      for (const [key, schema] of Object.entries(definition.inputs)) {
        if (inputs[key] === undefined && schema.required === false) continue;
        params[key] =
          schema.type === "integer"
            ? Number(inputs[key])
            : schema.type === "boolean"
              ? Boolean(inputs[key])
              : schema.type === "list" || schema.type === "object"
                ? JSON.parse(
                    inputs[key] || (schema.type === "list" ? "[]" : "{}"),
                  )
                : (inputs[key] ?? "");
      }
      const response = await api(
        "v1/batches/" + encodeURIComponent(definition.id) + "/run",
        "POST",
        {
          targets: selected,
          inputs: params,
          confirmed: Boolean(definition.confirmation),
        },
      );
      const rows = await Promise.all(
        response.results.map(async (row) => ({
          ...row,
          cells: await Promise.all(
            definition.columns.map(async (column) => {
              if (!row.ok) return null;
              try {
                return await evaluate(column.value, row);
              } catch (failure) {
                return "Mapping error: " + failure.message;
              }
            }),
          ),
        })),
      );
      setResults({ ...response, results: rows });
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-head">
        <h1>{definition.title}</h1>
      </div>
      <Card className="detail-body">
        <p>
          Run {definition.operation} against selected targets. Each host returns
          its own result; failures do not cancel other hosts.
        </p>
        <fieldset disabled={busy}>
          <legend className="mb-2">Targets</legend>
          {definition.targets.map((id) => (
            <label className="mr-4 inline-flex gap-2" key={id}>
              <input
                type="checkbox"
                checked={selected.includes(id)}
                onChange={(event) =>
                  setSelected((previous) =>
                    event.target.checked
                      ? [...previous, id]
                      : previous.filter((item) => item !== id),
                  )
                }
              />
              {targets.find((target) => target.id === id)?.label || id}
            </label>
          ))}
        </fieldset>
        <form
          className="editor-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (definition.confirmation) setConfirm(true);
            else run();
          }}
        >
          {Object.entries(definition.inputs).map(([key, schema]) => (
            <label key={key}>
              {key}
              {schema.type === "boolean" ? (
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={Boolean(inputs[key])}
                  onChange={(event) =>
                    setInputs((previous) => ({
                      ...previous,
                      [key]: event.target.checked,
                    }))
                  }
                />
              ) : schema.type === "choice" ? (
                <Select
                  required={schema.required !== false}
                  disabled={busy}
                  value={inputs[key] || ""}
                  onChange={(event) =>
                    setInputs((previous) => ({
                      ...previous,
                      [key]: event.target.value,
                    }))
                  }
                >
                  <option value="">Select…</option>
                  {schema.choices.map((choice) => (
                    <option key={choice}>{choice}</option>
                  ))}
                </Select>
              ) : schema.type === "text" ||
                schema.type === "list" ||
                schema.type === "object" ? (
                <Textarea
                  required={schema.required !== false}
                  rows={4}
                  disabled={busy}
                  value={inputs[key] || ""}
                  onChange={(event) =>
                    setInputs((previous) => ({
                      ...previous,
                      [key]: event.target.value,
                    }))
                  }
                />
              ) : (
                <Input
                  required={schema.required !== false}
                  type={schema.type === "integer" ? "number" : "text"}
                  disabled={busy}
                  min={schema.min}
                  max={schema.max}
                  value={inputs[key] ?? ""}
                  onChange={(event) =>
                    setInputs((previous) => ({
                      ...previous,
                      [key]: event.target.value,
                    }))
                  }
                />
              )}
            </label>
          ))}
          <Button disabled={busy || !selected.length}>
            {busy ? "Running…" : "Run on " + selected.length + " targets"}
          </Button>
        </form>
        {error && <Alert variant="destructive">{error}</Alert>}
        {results && (
          <>
            <p role="status">
              {results.passed} passed · {results.failed} failed
            </p>
            <Table aria-label="Batch results">
              <TableHeader>
                <TableRow>
                  <TableHead>Target</TableHead>
                  <TableHead>Status</TableHead>
                  {definition.columns.map((column) => (
                    <TableHead key={column.label}>{column.label}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {results.results.map((row) => (
                  <TableRow key={row.target}>
                    <TableCell>
                      {row.label}
                      <div className="text-xs text-muted-foreground">
                        {row.duration_ms} ms
                      </div>
                    </TableCell>
                    <TableCell>
                      {row.ok ? "Passed" : "Failed"}
                      {row.error && (
                        <p className="text-destructive">{row.error}</p>
                      )}
                      <details>
                        <summary>Full result</summary>
                        <pre className="max-h-80 max-w-xl overflow-auto whitespace-pre-wrap">
                          {JSON.stringify(
                            row.result ?? { error: row.error },
                            null,
                            2,
                          )}
                        </pre>
                      </details>
                    </TableCell>
                    {row.cells.map((cell, index) => (
                      <TableCell key={index}>{display(cell)}</TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </>
        )}
      </Card>
      {confirm && (
        <ConfirmationDialog
          title="Confirm multi-target operation"
          busy={busy}
          onCancel={() => setConfirm(false)}
        >
          <p>{definition.confirmation}</p>
          <p className="my-3">Targets: {selected.join(", ")}</p>
          <pre className="mb-4 overflow-auto whitespace-pre-wrap">
            {JSON.stringify(inputs, null, 2)}
          </pre>
          <div className="row-actions">
            <Button
              variant="outline"
              data-dialog-cancel
              onClick={() => setConfirm(false)}
            >
              Cancel
            </Button>
            <Button onClick={run}>Run on selected targets</Button>
          </div>
        </ConfirmationDialog>
      )}
    </>
  );
}
