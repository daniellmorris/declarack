import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";
import { normalizeForm } from "../../lib/workflow-values.mjs";
export default function IntegrationSetup({ api, reload }) {
  const [catalog, setCatalog] = useState(null),
    [templateId, setTemplateId] = useState(""),
    [values, setValues] = useState({}),
    [environment, setEnvironment] = useState(""),
    [path, setPath] = useState(""),
    [preview, setPreview] = useState(null),
    [saved, setSaved] = useState(null),
    [applied, setApplied] = useState(false),
    [busy, setBusy] = useState(false),
    [status, setStatus] = useState(null);
  const template = catalog?.templates.find((item) => item.id === templateId),
    fields = template?.fields || [];
  const { errors } = normalizeForm(fields, values),
    valid = fields.length > 0 && !Object.keys(errors).length;
  async function readCatalog() {
    setBusy(true);
    setStatus(null);
    setPreview(null);
    try {
      setCatalog(await api("v1/settings/integrations"));
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    readCatalog();
  }, []);
  function choose(template) {
    setTemplateId(template.id);
    setValues(
      Object.fromEntries(
        template.fields.map((field) => [
          field.key,
          field.default ??
            (field.key === "label"
              ? template.title
              : field.type === "checkbox"
                ? false
                : ""),
        ]),
      ),
    );
    setPath("");
    setPreview(null);
    setSaved(null);
    setApplied(false);
    setStatus(null);
  }
  function change(key, value) {
    setValues((previous) => ({ ...previous, [key]: value }));
    setPreview(null);
    setStatus(null);
  }
  const filename =
    saved?.created_path ||
    path ||
    (catalog?.path_prefix || "zz-integrations/000001-") +
      (values.id || "target") +
      ".yaml";
  async function action(kind) {
    setBusy(true);
    setStatus(null);
    try {
      const body = {
        template: templateId,
        values,
        environment,
        path: filename,
        revision: catalog.revision,
        ...(kind === "save" ? { digest: preview.digest } : {}),
      };
      const result = await api(
        "v1/settings/integrations/" + kind,
        "POST",
        body,
      );
      if (kind === "preview") setPreview(result);
      if (kind === "test")
        setStatus(
          result.ok ? { message: result.message } : { error: result.message },
        );
      if (kind === "save") {
        setSaved(result);
        setCatalog((previous) => ({
          ...previous,
          revision: result.revision,
          path_prefix: result.path_prefix,
        }));
        setStatus({ message: result.message });
      }
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  async function apply() {
    setBusy(true);
    setStatus(null);
    try {
      const result = await api("v1/settings/reload", "POST", {
        revision: saved.revision,
      });
      await reload();
      setApplied(true);
      setStatus({ message: result.message });
    } catch (error) {
      setStatus({ error: error.message });
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <a className="view-link" href="#/~targets">
        Back to targets
      </a>
      <div className="page-head">
        <div>
          <h1>Add integration</h1>
          <a className="view-link" href="#/settings/~credentials">
            Manage credentials
          </a>
          <p className="mt-2 text-sm text-muted-foreground">
            Choose a template, review its YAML, save configuration, then
            activate it.
          </p>
        </div>
        <Button
          variant="outline"
          disabled={busy || Boolean(saved)}
          onClick={readCatalog}
        >
          Read catalog
        </Button>
      </div>
      {status && (
        <Alert
          variant={status.error ? "destructive" : "default"}
          role={status.error ? "alert" : "status"}
        >
          {status.error || status.message}
        </Alert>
      )}
      {catalog && !catalog.writable && (
        <Alert>
          Saving integrations requires a writable configuration folder with
          DECLARACK_CONFIG_EDIT=1. Installed templates are shown below.
        </Alert>
      )}
      {!template ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {catalog?.templates.map((template) => (
            <Card key={template.id} className="space-y-3 p-4">
              <h2>{template.title}</h2>
              <p className="text-sm text-muted-foreground">
                {template.description}
              </p>
              <Button variant="outline" onClick={() => choose(template)}>
                Configure {template.title}
              </Button>
            </Card>
          ))}
        </div>
      ) : (
        <Card className="detail-body">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2>{template.title}</h2>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => {
                setTemplateId("");
                setPreview(null);
              }}
            >
              Choose another template
            </Button>
          </div>
          <p className="text-sm text-muted-foreground">
            {template.description}
          </p>
          <fieldset disabled={busy || Boolean(saved)} className="editor-form">
            {fields.map((field) => (
              <label key={field.key}>
                {field.label}
                {field.required ? " *" : ""}
                {field.type === "select" ? (
                  <Select
                    aria-label={field.label}
                    value={values[field.key] ?? ""}
                    onChange={(event) => change(field.key, event.target.value)}
                  >
                    <option value="">Choose…</option>
                    {Object.entries(field.choices || {}).map(
                      ([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ),
                    )}
                  </Select>
                ) : (
                  <Input
                    aria-label={field.label}
                    type={
                      field.type === "number"
                        ? "number"
                        : field.type === "checkbox"
                          ? "checkbox"
                          : "text"
                    }
                    value={
                      field.type === "checkbox"
                        ? undefined
                        : (values[field.key] ?? "")
                    }
                    checked={
                      field.type === "checkbox"
                        ? Boolean(values[field.key])
                        : undefined
                    }
                    min={field.min}
                    max={field.max}
                    maxLength={field.max_length}
                    step={field.integer ? 1 : undefined}
                    onChange={(event) =>
                      change(
                        field.key,
                        field.type === "checkbox"
                          ? event.target.checked
                          : field.type === "number" && event.target.value !== ""
                            ? Number(event.target.value)
                            : event.target.value,
                      )
                    }
                  />
                )}{" "}
                {field.description && (
                  <small className="text-muted-foreground">
                    {field.description}
                  </small>
                )}
                {values[field.key] !== "" && errors[field.key] && (
                  <small className="text-destructive">
                    {errors[field.key]}
                  </small>
                )}
              </label>
            ))}
            <label>
              Environment (optional)
              <Input
                aria-label="Environment (optional)"
                list="integration-environments"
                value={environment}
                placeholder="Leave blank, choose an existing ID, or enter a new ID"
                onChange={(event) => {
                  setEnvironment(event.target.value);
                  setPreview(null);
                }}
              />
              <datalist id="integration-environments">
                {catalog.environments.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </datalist>
              <small className="text-muted-foreground">
                An existing group keeps its current targets. A new ID creates a
                group.
              </small>
            </label>
            <label>
              Configuration file
              <Input
                aria-label="Configuration file"
                value={filename}
                onChange={(event) => {
                  setPath(event.target.value);
                  setPreview(null);
                }}
              />
              <small className="text-muted-foreground">
                Relative path in the configuration folder. Existing files are
                never overwritten.
              </small>
            </label>
            <div className="row-actions">
              <Button
                type="button"
                disabled={!valid || !catalog.writable}
                onClick={() => action("preview")}
              >
                Review configuration
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={!valid || !catalog.writable}
                onClick={() => action("test")}
              >
                Test connection
              </Button>
            </div>
          </fieldset>
          {preview && (
            <section className="my-4 space-y-3">
              <h2>Generated configuration</h2>
              <p className="text-xs text-muted-foreground">
                Validated against the complete merged configuration. Save adds{" "}
                {preview.path}; it does not connect automatically or apply the
                target.
              </p>
              <Textarea
                aria-label="Generated configuration YAML"
                readOnly
                rows={18}
                value={preview.yaml}
              />
              <Button
                disabled={busy || Boolean(saved)}
                onClick={() => action("save")}
              >
                Save integration
              </Button>
            </section>
          )}
          {saved && (
            <div className="my-4 space-y-3">
              <p>
                {applied
                  ? "Integration applied. The target is available under Targets."
                  : "Saved " +
                    saved.created_path +
                    ". Review the file in Settings or activate configuration to apply the new target."}
              </p>
              <div className="row-actions">
                <Button disabled={busy || applied} onClick={apply}>
                  {applied ? "Configuration applied" : "Activate configuration"}
                </Button>
                <Button asChild variant="outline">
                  <a
                    href={
                      "#/settings/" + encodeURIComponent(saved.created_path)
                    }
                  >
                    Edit saved YAML
                  </a>
                </Button>
                <Button asChild variant="outline">
                  <a href="#/~targets">View targets</a>
                </Button>
              </div>
            </div>
          )}
        </Card>
      )}
    </>
  );
}
