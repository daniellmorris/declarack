import React, { useEffect, useId, useState } from "react";
import { useDraftNavigation } from "../../app/draft-navigation";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
} from "../../components/ui/primitives";
import { link } from "../../lib/workspace-route.mjs";
import { normalizeForm } from "../../lib/workflow-values.mjs";
import ActivationNotice from "./activation-notice";
import ConfigurationReview from "./configuration-review";

function Field({ field, value, disabled, onChange }) {
  const helpId = useId();
  const accessibility = {
    "aria-label": field.label,
    "aria-describedby": helpId,
  };
  return (
    <label className="grid gap-2">
      <span>{field.label}</span>
      {field.type === "select" ? (
        <Select
          {...accessibility}
          value={value}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
        >
          {!Object.hasOwn(field.choices, "") && (
            <option value="">Choose…</option>
          )}
          {value && !Object.hasOwn(field.choices, value) && (
            <option value={value}>{value}</option>
          )}
          {Object.entries(field.choices).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </Select>
      ) : field.type === "checkbox" ? (
        <Input
          {...accessibility}
          type="checkbox"
          checked={Boolean(value)}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
        />
      ) : (
        <Input
          {...accessibility}
          type={field.type === "number" ? "number" : "text"}
          min={field.min}
          max={field.max}
          step={field.integer ? 1 : undefined}
          value={value}
          disabled={disabled}
          onChange={(event) =>
            onChange(
              field.type === "number" && event.target.value !== ""
                ? Number(event.target.value)
                : event.target.value,
            )
          }
        />
      )}
      {field.description && (
        <small className="text-muted-foreground">{field.description}</small>
      )}
      <small id={helpId} className="text-muted-foreground">
        {field.source ? (
          <>
            Supplied by <code>{field.source}</code>
          </>
        ) : (
          <>
            Default · saves to <code>{field.document}</code>
          </>
        )}
      </small>
    </label>
  );
}

export default function ConnectionSettings({ api, target, reload }) {
  const endpoint = "v1/settings/connections/" + encodeURIComponent(target);
  const [connection, setConnection] = useState(null);
  const [path, setPath] = useState("");
  const [changes, setChanges] = useState({});
  const [proposal, setProposal] = useState(null);
  const [savedRevision, setSavedRevision] = useState(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const dirty = Object.keys(changes).length > 0;
  useDraftNavigation(dirty);
  function show(result, preferredPath) {
    setConnection(result);
    const fields = result.fields || [];
    const defaultField =
      fields.find((field) => field.key !== "label") || fields[0];
    setPath(
      fields.some((field) => field.document === preferredPath)
        ? preferredPath
        : defaultField?.document || "",
    );
  }
  useEffect(() => {
    let active = true;
    api(endpoint)
      .then((result) => {
        if (active) show(result);
      })
      .catch((reason) => {
        if (active) setError(reason.message);
      });
    return () => {
      active = false;
    };
  }, [api, endpoint]);

  const fields = connection?.fields || [];
  const fieldDocuments = [
    ...new Set(fields.map((field) => field.document)),
  ].sort();
  const editedFields = fields.filter((field) =>
    Object.hasOwn(changes, field.key),
  );
  const invalid =
    Object.keys(normalizeForm(editedFields, changes).errors).length > 0;
  const draft = { path, revision: connection?.revision, values: changes };
  async function run(action) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }
  function change(field, value) {
    setChanges((current) => {
      const next = { ...current, [field.key]: value };
      if (value === field.value) delete next[field.key];
      return next;
    });
    setMessage("");
    setError("");
  }
  return (
    <>
      <a className="view-link" href="#/~targets">
        Back to targets
      </a>
      <div className="page-head">
        <h1>Connection settings</h1>
      </div>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {!error && !connection && (
        <p role="status">Loading connection settings…</p>
      )}
      {connection && (
        <Card className="space-y-4 p-4">
          <h2>{connection.label}</h2>
          <p className="text-sm text-muted-foreground">
            Target <code>{target}</code> ·{" "}
            {connection.connection.replaceAll("_", " ")}
          </p>
          <ActivationNotice
            api={api}
            message={message}
            revision={
              savedRevision ||
              (connection.pending_activation ? connection.revision : null)
            }
            disabled={busy || dirty}
            onActivate={(revision) =>
              run(async () => {
                const result = await api("v1/settings/reload", "POST", {
                  revision,
                });
                setSavedRevision(null);
                show(await api(endpoint), path);
                setMessage(result.message);
                await reload();
              })
            }
          />
          {Boolean(fields.length) && (
            <>
              <p className="text-sm text-muted-foreground">
                Edit settings in the document that supplies them. Saving
                preserves the other documents and rewrites YAML formatting in
                this document.
              </p>
              {fieldDocuments.length > 1 && (
                <label className="grid max-w-md gap-2">
                  Editing document
                  <Select
                    value={path}
                    disabled={dirty || busy}
                    onChange={(event) => {
                      setPath(event.target.value);
                      setError("");
                      setMessage("");
                    }}
                  >
                    {fieldDocuments.map((file) => (
                      <option key={file} value={file}>
                        {file}
                      </option>
                    ))}
                  </Select>
                </label>
              )}
              <div className="grid gap-4 sm:grid-cols-2">
                {fields.map((field) => (
                  <Field
                    key={field.key}
                    field={field}
                    value={changes[field.key] ?? field.value}
                    disabled={
                      !connection.editable ||
                      busy ||
                      Boolean(proposal) ||
                      field.document !== path
                    }
                    onChange={(value) => change(field, value)}
                  />
                ))}
              </div>
              {!connection.editable && (
                <Alert>Configuration editing is disabled.</Alert>
              )}
              {connection.editable && !proposal && (
                <div className="row-actions">
                  <Button
                    disabled={busy || !dirty || invalid}
                    onClick={() =>
                      run(async () => {
                        setProposal(
                          await api(endpoint + "/review", "POST", draft),
                        );
                      })
                    }
                  >
                    Review connection changes
                  </Button>
                  <Button
                    variant="outline"
                    disabled={busy || !dirty || invalid}
                    onClick={() =>
                      run(async () => {
                        await api(endpoint + "/test-draft", "POST", draft);
                        setMessage("Draft connection passed.");
                      })
                    }
                  >
                    Test draft connection
                  </Button>
                  {dirty && (
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => {
                        setChanges({});
                        setError("");
                        setMessage("");
                      }}
                    >
                      Discard draft
                    </Button>
                  )}
                  {!dirty && (
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          show(await api(endpoint), path);
                          setSavedRevision(null);
                        })
                      }
                    >
                      Refresh connection
                    </Button>
                  )}
                </div>
              )}
              {invalid && (
                <p className="text-sm text-muted-foreground">
                  Complete the required fields and correct any invalid values
                  before continuing.
                </p>
              )}
              {proposal && (
                <ConfigurationReview
                  review={proposal.review}
                  busy={busy}
                  onCancel={() => setProposal(null)}
                  onSave={() =>
                    run(async () => {
                      const result = await api(
                        "v1/settings/changes/save",
                        "POST",
                        {
                          ...proposal.draft,
                          digest: proposal.review.digest,
                        },
                      );
                      setProposal(null);
                      setChanges({});
                      setSavedRevision(result.local ? result.revision : null);
                      show(await api(endpoint), path);
                      setMessage(result.message);
                    })
                  }
                />
              )}
            </>
          )}
          {connection.directory ? (
            connection.sources.length ? (
              <details open={!fields.length}>
                <summary>Configuration documents</summary>
                <ul className="space-y-2">
                  {connection.sources.map((file) => (
                    <li key={file}>
                      <a className="view-link" href={link("settings", file)}>
                        {file}
                      </a>
                    </li>
                  ))}
                </ul>
              </details>
            ) : (
              <p>This target has no definition in the saved configuration.</p>
            )
          ) : (
            <a className="view-link" href="#/settings">
              Open configuration YAML
            </a>
          )}
          {!fields.length && (
            <p className="text-sm text-muted-foreground">
              Use the YAML editor for connection settings that have no guided
              form.
            </p>
          )}
        </Card>
      )}
    </>
  );
}
