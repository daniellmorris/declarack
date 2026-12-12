import { useDraftNavigation } from "../../app/draft-navigation";
import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";
import ConfigurationReview from "./configuration-review";
import EnvironmentNavigation from "./environment-navigation";

const empty = {
  label: "",
  targets: [],
  pages: [],
  batches: [],
  navigation: [],
};

export default function EnvironmentEditor({ api, saved }) {
  const [catalog, setCatalog] = useState(null);
  const [id, setId] = useState("root");
  const [creating, setCreating] = useState(false);
  const [value, setValue] = useState(empty);
  const [path, setPath] = useState("");
  const [dirty, setDirty] = useState(false);
  const [review, setReview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [publication, setPublication] = useState(null);
  const [error, setError] = useState("");
  const [reloadRevision, setReloadRevision] = useState(null);
  function select(data, identifier) {
    const environment = data.environments.find(
      (entry) => entry.id === identifier,
    );
    setCreating(!environment);
    setId(environment?.id || "");
    setValue(
      environment
        ? Object.fromEntries(
            Object.keys(empty).map((key) => [key, environment[key]]),
          )
        : empty,
    );
    setPath(
      environment?.owners[0] ||
        (data.directory ? "90-environments.yaml" : data.files[0]),
    );
    setDirty(false);
    setReview(null);
  }
  async function read(identifier = id || "root") {
    const data = await api("v1/settings/environments");
    setCatalog(data);
    if (data.managed)
      setReloadRevision(data.pending_activation ? data.revision : null);
    select(data, identifier);
    return data;
  }
  useEffect(() => {
    read("root").catch((error) => setError(error.message));
  }, []);
  useDraftNavigation(dirty || Boolean(review));
  function change(next) {
    setValue(next);
    setDirty(true);
    setReview(null);
    setError("");
  }
  const owner = catalog?.environments.find((entry) => entry.id === id);
  const ambiguous = (owner?.owners.length || 0) > 1;
  async function perform(action) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  function membership(kind, identifier, checked) {
    const field = kind === "pages" ? "page" : "batch";
    const members = checked
      ? [...value[kind], identifier]
      : value[kind].filter((item) => item !== identifier);
    const navigation =
      kind === "targets"
        ? value.navigation
        : checked
          ? [...value.navigation, { [field]: identifier }]
          : value.navigation.filter((entry) => entry[field] !== identifier);
    change({ ...value, [kind]: members, navigation });
  }
  return (
    <>
      <div className="page-head">
        <h1>Home & environments</h1>
        <a className="view-link" href="#/settings">
          YAML settings & history
        </a>
      </div>
      <p className="mb-4 text-muted-foreground">
        Arrange Home and environment navigation. Review the generated source
        changes, save, then activate to apply.
      </p>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {message && (
        <Alert role="status">
          {message}
          {publication && (
            <a className="view-link" href={publication}>
              View publication
            </a>
          )}
        </Alert>
      )}
      {catalog && (
        <Card className="space-y-4 p-4">
          {!catalog.editable && (
            <Alert>
              This configuration is read-only. You can inspect existing
              environments. Enable configuration editing to make changes.
            </Alert>
          )}
          <div className="flex flex-wrap gap-3">
            <label>
              Environment
              <Select
                aria-label="Edit environment"
                disabled={busy || dirty || Boolean(review)}
                value={creating ? "~new" : id}
                onChange={(event) => select(catalog, event.target.value)}
              >
                {catalog.environments.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {entry.label} ({entry.id})
                  </option>
                ))}
                {catalog.editable && (
                  <option value="~new">Create environment…</option>
                )}
              </Select>
            </label>
            <Button
              variant="outline"
              disabled={busy || dirty || Boolean(review)}
              onClick={() => perform(() => read())}
            >
              Read environments
            </Button>
            {(dirty || review) && (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => select(catalog, creating ? "~new" : id)}
              >
                Discard draft
              </Button>
            )}
          </div>
          {ambiguous ? (
            <Alert variant="destructive">
              This environment is defined across {owner.owners.join(", ")}.
              Consolidate its definition in the YAML editor before using this
              editor.
            </Alert>
          ) : (
            <fieldset disabled={!catalog.editable} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label>
                  Environment ID
                  <Input
                    aria-label="Environment ID"
                    value={id}
                    disabled={!creating || busy}
                    onChange={(event) => {
                      setId(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                  />
                </label>
                <label>
                  Display name
                  <Input
                    aria-label="Environment display name"
                    value={value.label}
                    disabled={busy}
                    onChange={(event) =>
                      change({ ...value, label: event.target.value })
                    }
                  />
                </label>
                <label>
                  Source file
                  <Input
                    aria-label="Environment source file"
                    value={path}
                    disabled={
                      busy ||
                      !catalog.directory ||
                      Boolean(owner?.owners.length)
                    }
                    onChange={(event) => {
                      setPath(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                    list="environment-source-files"
                  />
                  <datalist id="environment-source-files">
                    {catalog.files.map((file) => (
                      <option key={file} value={file} />
                    ))}
                  </datalist>
                </label>
              </div>
              <p className="text-sm text-muted-foreground">
                Root is the reserved Home environment. Settings, checks and
                operation history remain installation-wide. Saving YAML
                normalizes formatting and removes comments in the selected file;
                inspect its diff before saving.
              </p>
              <div className="grid gap-4 sm:grid-cols-3">
                {["targets", "pages", "batches"].map((kind) => (
                  <fieldset key={kind} className="space-y-2">
                    <legend className="font-semibold">
                      {kind === "pages"
                        ? "Dashboards"
                        : kind === "batches"
                          ? "Fleet tools"
                          : "Targets"}
                    </legend>
                    {catalog[kind].map((entry) => (
                      <label
                        key={entry.id}
                        className="flex items-center gap-2 text-sm"
                      >
                        <Input
                          type="checkbox"
                          aria-label={`${kind}: ${entry.label}`}
                          checked={value[kind].includes(entry.id)}
                          disabled={busy}
                          onChange={(event) =>
                            membership(kind, entry.id, event.target.checked)
                          }
                        />
                        {entry.label}
                      </label>
                    ))}
                    {!catalog[kind].length && <p>None configured.</p>}
                  </fieldset>
                ))}
              </div>
              <EnvironmentNavigation
                {...{ id, value, catalog, busy, change }}
              />
              <Button
                disabled={
                  busy ||
                  !catalog.editable ||
                  !dirty ||
                  !id ||
                  !value.label ||
                  !path
                }
                onClick={() =>
                  perform(async () => {
                    const result = await api(
                      "v1/settings/environments/review",
                      "POST",
                      {
                        revision: catalog.revision,
                        id,
                        create: creating,
                        path,
                        environment: value,
                      },
                    );
                    setReview(result);
                  })
                }
              >
                Validate & review changes
              </Button>
            </fieldset>
          )}
          {review && (
            <>
              <details open>
                <summary>Generated source YAML</summary>
                <Textarea
                  aria-label="Generated environment YAML"
                  readOnly
                  rows={14}
                  value={review.draft.yaml}
                />
              </details>
              <ConfigurationReview
                review={review.review}
                busy={busy || !catalog.editable}
                onCancel={() => setReview(null)}
                onSave={() =>
                  perform(async () => {
                    const result = await api(
                      "v1/settings/changes/save",
                      "POST",
                      { ...review.draft, digest: review.review.digest },
                    );
                    setMessage(result.message);
                    setPublication(result.url || null);
                    setReview(null);
                    setDirty(false);
                    const next = await read(id);
                    setReloadRevision(result.local ? next.revision : null);
                  })
                }
              />
            </>
          )}
          {reloadRevision && (
            <Button
              disabled={busy || dirty || Boolean(review)}
              onClick={() =>
                perform(async () => {
                  const result = await api("v1/settings/reload", "POST", {
                    revision: reloadRevision,
                  });
                  await saved();
                  await read(id);
                  setMessage(result.message);
                  setReloadRevision(null);
                })
              }
            >
              {catalog.managed
                ? "Activate saved changes"
                : "Reload configuration"}
            </Button>
          )}
        </Card>
      )}
    </>
  );
}
