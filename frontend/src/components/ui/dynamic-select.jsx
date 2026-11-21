import React, { useEffect, useRef, useState, useId } from "react";
import { Button, Input, Select } from "./primitives";
import { optionQuery, loadOptions } from "../../lib/form-options.mjs";
export default function DynamicSelect({
  field,
  value,
  context,
  run,
  evaluate,
  disabled,
  onChange,
  onStatus,
}) {
  const id = useId(),
    counter = useRef(0),
    loader = useRef(run),
    status = useRef(onStatus);
  loader.current = run;
  status.current = onStatus;
  const [query, setQuery] = useState(null),
    [request, setRequest] = useState({ token: null, nonce: 0 }),
    [state, setState] = useState({ state: "loading", options: [] });
  const fingerprint = JSON.stringify([
    context.form,
    context.entry,
    context.provider,
    context.results,
    context.creating,
  ]);
  useEffect(() => {
    let active = true;
    optionQuery(field, context, evaluate)
      .then((next) => {
        if (active)
          setQuery((previous) =>
            previous?.key === next.key
              ? previous
              : { ...next, token: ++counter.current },
          );
      })
      .catch((error) => {
        if (active)
          setQuery({
            blocked: true,
            key: "error",
            error: error.message,
            token: ++counter.current,
          });
      });
    return () => {
      active = false;
    };
  }, [field, fingerprint, evaluate]);
  useEffect(() => {
    if (!query) return;
    if (query.blocked) {
      setState({
        state: query.error ? "error" : "blocked",
        error: query.error,
        options: [],
      });
      return;
    }
    if (field.options_from.manual && request.token !== query.token) {
      setState({ state: "idle", options: [] });
      return;
    }
    const controller = new AbortController();
    setState({ state: "loading", options: [] });
    loadOptions(field, query.inputs, {
      run: (...args) => loader.current(...args),
      evaluate,
      signal: controller.signal,
    })
      .then((result) => {
        if (!controller.signal.aborted) setState({ state: "ready", ...result });
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setState({ state: "error", error: error.message, options: [] });
      });
    return () => controller.abort();
  }, [field, query, request, evaluate]);
  useEffect(() => {
    status.current?.({
      state: state.state,
      values: state.options.map((option) => option.value),
      error: state.error,
    });
  }, [state]);
  const current = value ?? "",
    missing =
      current !== "" &&
      !state.options.some((option) => option.value === String(current));
  return (
    <div className="space-y-2">
      <label className="grid gap-2 text-sm" htmlFor={id}>
        {field.label}
        {field.allow_custom ? (
          <>
            <Input
              id={id}
              list={id + "-options"}
              value={current}
              disabled={disabled}
              onChange={(event) => onChange(event.target.value)}
            />
            <datalist id={id + "-options"}>
              {state.options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </datalist>
          </>
        ) : (
          <Select
            id={id}
            value={current}
            disabled={disabled || state.state !== "ready"}
            onChange={(event) => onChange(event.target.value)}
          >
            <option value="">Choose…</option>
            {missing && (
              <option value={current}>
                Current: {current} (not in loaded options)
              </option>
            )}
            {state.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        )}
      </label>
      {field.description && (
        <p className="text-xs text-muted-foreground">{field.description}</p>
      )}
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Button
          type="button"
          variant="outline"
          disabled={
            disabled || !query || query.blocked || state.state === "loading"
          }
          onClick={() =>
            setRequest({ token: query.token, nonce: request.nonce + 1 })
          }
        >
          {state.state === "idle" ? "Load options" : "Refresh options"}
        </Button>
        <span>
          {state.state === "loading"
            ? "Loading options…"
            : state.state === "blocked"
              ? "Fill dependent fields first."
              : state.state === "idle"
                ? "Options are collected on demand."
                : state.error ||
                  `${state.options.length} options loaded${state.truncated ? " (limited)" : ""}.`}
          {field.allow_custom ? " You can also enter a value." : ""}
        </span>
      </div>
    </div>
  );
}
