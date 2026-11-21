import { useState } from "react";
import { at } from "../../lib/view-values.mjs";
import { link } from "../../lib/workspace-route.mjs";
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
  setBusy,
  setError,
}) {
  const [pending, setPending] = useState(null);
  const [notice, setNotice] = useState("");
  const [output, setOutput] = useState(null);
  const [jsonOutput, setJsonOutput] = useState(null);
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
    await executeAction(action, params);
  }
  async function executeAction(action, params) {
    setError("");
    setBusy(true);
    try {
      const response = await run(action.operation, params);
      if (action.output === "json") setJsonOutput(response);
      else if (action.output)
        setOutput(
          action.output === "$"
            ? JSON.stringify(response, null, 2)
            : response?.[action.output],
        );
      setPending(null);
      setNotice(action.label + " completed.");
      if (action.result === "replace") await updateResult(response);
      else if (action.back && details)
        location.hash = link(target.id, feature.id);
      else if (!action.output && (details || result !== undefined))
        await collect();
    } catch (err) {
      setError(err.message);
      if (result !== undefined && action.result !== "replace") {
        const reloadInputs = details
          ? { [details.input]: item }
          : selectionInputs;
        await run(details?.operation || feature.operation, reloadInputs)
          .then(updateResult)
          .catch(() => {});
      }
    } finally {
      setBusy(false);
    }
  }
  const actions = (feature.actions || []).filter((action) => !action.hidden);
  const activate = (action, entry) => {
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
      executeAction(action, { ...selectionInputs, ...inputs });
    } else {
      setPending({ action, entry });
    }
  };

  return {
    pending,
    setPending,
    notice,
    output,
    jsonOutput,
    setJsonOutput,
    actions,
    activate,
    saveAction,
  };
}
