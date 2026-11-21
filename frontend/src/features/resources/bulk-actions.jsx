import React, { useEffect, useState, useRef } from "react";
import { Alert, Button } from "../../components/ui/primitives";
import ConfirmationDialog from "../../components/ui/confirmation-dialog";
import ActionLabel from "../../components/ui/action-label";
import { RunSteps } from "../operations/operation-runs";
import { awaitOperationRun } from "../../lib/operation-run.mjs";
export default function BulkActions({
  target,
  feature,
  keys,
  inputs,
  api,
  disabled,
  onComplete,
  onBusyChange,
  onClear,
}) {
  const [preview, setPreview] = useState(null),
    [body, setBody] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [run, setRun] = useState(null);
  const generation = useRef(0),
    controller = useRef(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    onBusyChange(busy);
    return () => onBusyChange(false);
  }, [busy]);
  useEffect(() => {
    ++generation.current;
    setPreview(null);
  }, [JSON.stringify(keys), JSON.stringify(inputs)]);
  const endpoint =
    "v1/targets/" +
    encodeURIComponent(target.id) +
    "/features/" +
    encodeURIComponent(feature.id) +
    "/bulk/";
  async function review(action) {
    setBusy(true);
    setError("");
    setRun(null);
    const version = ++generation.current;
    const body = { operation: action.operation, keys, inputs };
    setBody(body);
    try {
      const next = await api(endpoint + "preview", "POST", body);
      if (version === generation.current) setPreview(next);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function execute() {
    setBusy(true);
    setError("");
    try {
      const result = await api(endpoint + "run", "POST", {
        ...body,
        digest: preview.digest,
        confirmed: true,
      });
      setPreview(null);
      controller.current = new AbortController();
      await awaitOperationRun(result.run_id, {
        api,
        onUpdate: setRun,
        signal: controller.current.signal,
      });
      onComplete();
    } catch (error) {
      if (!controller.current?.signal.aborted) {
        setError(error.message);
        onComplete();
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="Bulk actions" className="my-3 space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm">{keys.length} selected</span>
        {keys.length > 0 && (
          <Button variant="ghost" disabled={busy} onClick={onClear}>
            Clear selection
          </Button>
        )}
        {keys.length > 0 &&
          feature.actions
            .filter((action) => action.bulk)
            .map((action) => (
              <Button
                key={action.operation}
                variant={action.variant || "outline"}
                disabled={disabled || busy || !keys.length || keys.length > 100}
                onClick={() => review(action)}
              >
                <ActionLabel
                  action={{ ...action, label: action.label + " selected" }}
                />
              </Button>
            ))}
      </div>
      {error && <Alert variant="destructive">{error}</Alert>}
      {run && (
        <details open={run.status !== "completed"}>
          <summary className="cursor-pointer text-sm">
            Last bulk operation: {run.status}
          </summary>
          <RunSteps run={run} />
        </details>
      )}
      {preview && (
        <ConfirmationDialog
          title="Review bulk action"
          busy={busy}
          onCancel={() => setPreview(null)}
        >
          <p>{preview.confirmation}</p>
          <p className="my-3">
            Target: {target.label}. {preview.eligible} eligible of{" "}
            {preview.selected} selected. Each operation runs once; failures do
            not stop the remaining resources.
          </p>
          <div className="max-h-64 overflow-auto text-xs">
            {preview.items.map((item) => (
              <p className="my-2 break-all" key={item.key}>
                <strong>{item.label}</strong>
                <small className="block text-muted-foreground">
                  {item.key}
                </small>
              </p>
            ))}
            {preview.skipped.map((item) => (
              <p key={item.key}>
                Skipped {item.key}: {item.reason}
              </p>
            ))}
          </div>
          <div className="mt-4 flex gap-2">
            <Button
              variant="destructive"
              disabled={busy || !preview.eligible}
              onClick={execute}
            >
              Confirm {preview.eligible} operations
            </Button>
            <Button
              data-dialog-cancel
              variant="outline"
              disabled={busy}
              onClick={() => setPreview(null)}
            >
              Cancel
            </Button>
          </div>
        </ConfirmationDialog>
      )}
    </section>
  );
}
