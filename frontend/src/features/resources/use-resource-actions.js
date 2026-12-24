import { useReducer, useRef, useState } from "react";
import { at, display } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";
import {
  actionOutputReducer,
  outputPresentation,
  outputRowKey,
  outputValue,
} from "../../lib/action-output.mjs";
export default function useResourceActions({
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
}) {
  const link = useWorkspaceLink();
  const sequence = useRef(0);
  const [outputs, dispatchOutput] = useReducer(actionOutputReducer, {});
  const closeOutput = (slot) => dispatchOutput({ type: "close", slot });
  const clearOutputs = () => dispatchOutput({ type: "clear" });
  const [pending, setPending] = useState(null);
  const [notice, setNotice] = useState("");
  async function saveAction(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const { action, entry } = pending;
    const params = {};
    for (const [name, schema] of Object.entries(action.inputs)) {
      const source = action.row?.[name];
      if (source && entry) params[name] = at(entry, source);
      else if (name === selectorInput)
        params[name] = form.get(name) || selection;
      else if (schema.type === "boolean") params[name] = form.has(name);
      else if (schema.type === "integer") params[name] = Number(form.get(name));
      else if (schema.type === "object" || schema.type === "list") {
        try {
          params[name] = JSON.parse(form.get(name));
        } catch {
          setError("Enter valid JSON for " + name + ".");
          return;
        }
      } else params[name] = form.get(name);
    }
    await executeAction(action, params, entry);
  }
  async function executeAction(action, params, entry) {
    const presentation = outputPresentation(action);
    const inline =
      action.output && presentation.placement === "row" && !details;
    const key = inline ? outputRowKey(feature, entry) : null;
    if (inline && !key) {
      setError("This row has no stable identity for inline output.");
      return;
    }
    const slot = inline ? "row:" + key : "page";
    const request = ++sequence.current;
    if (action.output)
      dispatchOutput({
        type: "start",
        slot,
        result: {
          ...presentation,
          title: action.label,
          operation: action.operation,
          state: "loading",
          request,
          refresh:
            presentation.viewer === "logs"
              ? () =>
                  run(action.operation, params).then((value) =>
                    outputValue(action, value),
                  )
              : undefined,
        },
      });
    if (action.output) setPending(null);
    if (!inline) {
      setError("");
      setBusy(true);
    }
    try {
      const response = await run(action.operation, params);
      setPending(null);
      if (action.output)
        dispatchOutput({
          type: "finish",
          slot,
          request,
          result: { state: "ready", value: outputValue(action, response) },
        });
      else setNotice(action.label + " completed.");
      if (action.result === "replace") await updateResult(response);
      else if (action.back && details)
        location.hash = link(target.id, feature.id);
      else if (!action.output && (details || result !== undefined))
        await collect();
      if (!action.output) await onChanged?.();
    } catch (err) {
      if (action.output)
        dispatchOutput({
          type: "finish",
          slot,
          request,
          result: { state: "error", error: err.message },
        });
      else {
        setError(err.message);
        if (result !== undefined && action.result !== "replace") {
          const reloadInputs = details
            ? { [details.input]: item }
            : selectionInputs;
          await run(details?.operation || feature.operation, reloadInputs)
            .then(updateResult)
            .catch(() => {});
        }
      }
    } finally {
      if (!inline) setBusy(false);
    }
  }
  const actions = (feature.actions || []).filter((action) => !action.hidden);
  const activate = (action, entry, resourceLabel) => {
    if (bulkBusy) return;
    setError("");
    const inputs = Object.fromEntries(
      Object.entries(action.row || {}).map(([name, path]) => [
        name,
        at(entry, path),
      ]),
    );
    if (action.file_browser || action.terminal) {
      const prefix = action.file_browser ? "~files:" : "~terminal:";
      location.hash = link(
        target.id,
        feature.id,
        prefix + JSON.stringify(inputs),
      );
    } else if (action.immediate) {
      const candidates = { ...selectionInputs, ...inputs };
      executeAction(
        action,
        Object.fromEntries(
          Object.keys(action.inputs || {})
            .filter((key) => candidates[key] !== undefined)
            .map((key) => [key, candidates[key]]),
        ),
        entry,
      );
    } else {
      setPending({
        action,
        entry,
        resourceLabel: entry
          ? resourceLabel && resourceLabel !== "—"
            ? resourceLabel
            : display(
                at(
                  entry,
                  feature.details?.title ||
                    feature.details?.row_id ||
                    feature.selection_key,
                ),
              )
          : undefined,
      });
    }
  };

  return {
    pending,
    setPending,
    notice,
    outputs,
    closeOutput,
    clearOutputs,
    actions,
    activate,
    saveAction,
  };
}
