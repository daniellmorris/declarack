import { useDraftNavigation } from "../../app/draft-navigation";
import ActivationNotice from "./activation-notice";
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
import ConfirmationDialog from "../../components/ui/confirmation-dialog";

const fresh = (type) => ({
  type,
  label: undefined,
  ...(type === "token"
    ? { token: { value: "" } }
    : type === "basic"
      ? { username: "", password: { value: "" } }
      : {
          username: "root",
          private_key: { value: "" },
          known_hosts: { value: "" },
        }),
});
const credentialTypes = {
  token: "Bearer token",
  basic: "Username and password / PAT",
  ssh: "SSH key and known hosts",
};
const allTypes = Object.keys(credentialTypes);
const secretNames = {
  token: "Bearer token",
  password: "Password / access token",
  private_key: "SSH private key (unencrypted)",
  known_hosts: "Known hosts",
};
function SecretField({ name, value, disabled, change, error }) {
  const file = "file" in value;
  return (
    <fieldset className="space-y-2 rounded-md border border-border p-3">
      <legend>{secretNames[name]}</legend>
      <Select
        aria-label={`${secretNames[name]} source`}
        disabled={disabled}
        value={file ? "file" : "value"}
        onChange={(event) => change({ [event.target.value]: "" })}
      >
        <option value="value">Enter or upload value</option>
        <option value="file">Mounted file path</option>
      </Select>
      {file ? (
        <>
          <p className="text-sm text-muted-foreground">
            Use an absolute path visible to the Declarack server or container.
            Review checks the path format. Test the connection to verify the
            file can be read and used.
          </p>
          <Input
            aria-label={`${secretNames[name]} file`}
            disabled={disabled}
            value={value.file}
            placeholder="/run/secrets/credential"
            onChange={(event) => change({ file: event.target.value })}
          />
        </>
      ) : (
        <>
          {name === "private_key" || name === "known_hosts" ? (
            <Textarea
              aria-label={secretNames[name]}
              disabled={disabled}
              rows={5}
              value={value.value}
              onChange={(event) => change({ value: event.target.value })}
            />
          ) : (
            <Input
              type="password"
              autoComplete="new-password"
              aria-label={secretNames[name]}
              disabled={disabled}
              value={value.value}
              onChange={(event) => change({ value: event.target.value })}
            />
          )}
          <label className="grid gap-2 text-sm">
            Upload text file
            <Input
              type="file"
              aria-label={`Upload ${secretNames[name]}`}
              disabled={disabled}
              onChange={async (event) => {
                const selected = event.target.files?.[0];
                if (!selected) return;
                try {
                  if (selected.size > 65536)
                    throw new Error("Credential uploads must be under 64 KiB.");
                  change({ value: await selected.text() });
                } catch (reason) {
                  error(reason.message);
                }
                event.target.value = "";
              }}
            />
          </label>
        </>
      )}
    </fieldset>
  );
}

export default function CredentialsPage({
  api,
  saved,
  allowedTypes = allTypes,
  onCreated,
  onBusy,
  onDirty,
}) {
  const [catalog, setCatalog] = useState(null),
    [id, setId] = useState(""),
    [creating, setCreating] = useState(true),
    [profile, setProfile] = useState(() => fresh(allowedTypes[0])),
    [path, setPath] = useState("15-credentials.yaml");
  const [dirty, setDirty] = useState(false),
    [review, setReview] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [status, setStatus] = useState(""),
    [confirm, setConfirm] = useState(false),
    [savedRevision, setSavedRevision] = useState(null);
  useDraftNavigation(dirty || Boolean(review));
  useEffect(
    () => onDirty?.(dirty || Boolean(review)),
    [dirty, review, onDirty],
  );
  function select(data, identifier) {
    const item =
      data.credentials.find((entry) => entry.id === identifier) ||
      (!data.editable ? data.credentials[0] : undefined);
    setId(item?.id || "");
    setCreating(!item);
    setProfile(item ? { ...item.profile } : fresh(allowedTypes[0]));
    setPath(
      item?.owners[0] ||
        (data.directory ? "15-credentials.yaml" : data.files[0]),
    );
    setDirty(false);
    setReview(null);
  }
  async function read(identifier = id) {
    const data = await api("v1/settings/credentials");
    setCatalog(data);
    select(data, identifier);
  }
  useEffect(() => {
    read().catch((reason) => setError(reason.message));
  }, []);
  function change(next) {
    setProfile(next);
    setDirty(true);
    setReview(null);
    setError("");
  }
  async function perform(action) {
    setBusy(true);
    onBusy?.(true);
    setError("");
    try {
      await action();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
      onBusy?.(false);
    }
  }
  const item = catalog?.credentials.find((entry) => entry.id === id),
    ambiguous = (item?.owners.length || 0) > 1;
  async function preview(remove = false) {
    await perform(async () =>
      setReview(
        await api("v1/settings/credentials/review", "POST", {
          revision: catalog.revision,
          id,
          create: creating,
          path,
          profile,
          remove,
        }),
      ),
    );
  }
  return (
    <>
      {!onCreated && (
        <div className="page-head">
          <h1>Credentials</h1>
          <a className="view-link" href="#/settings">
            Configuration
          </a>
        </div>
      )}
      <p className="mb-4 text-muted-foreground">
        Create reusable profiles, then select them for connections, tunnels,
        registries and Git sources.
      </p>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {!onCreated && (
        <ActivationNotice
          api={api}
          message={status}
          revision={
            savedRevision ||
            (catalog?.pending_activation ? catalog.revision : null)
          }
          disabled={busy || dirty || Boolean(review)}
          onActivate={(revision) =>
            perform(async () => {
              const result = await api("v1/settings/reload", "POST", {
                revision,
              });
              setSavedRevision(null);
              await saved();
              await read(id);
              setStatus(result.message);
            })
          }
        />
      )}
      {catalog && (
        <Card className="space-y-4 p-4">
          {!catalog.editable && (
            <Alert>
              Configuration editing is disabled. Profiles can be inspected but
              not saved.
            </Alert>
          )}
          {!onCreated && (
            <>
              <label>
                Credential
                <Select
                  aria-label="Select credential"
                  value={creating ? "~new" : id}
                  disabled={busy || dirty || Boolean(review)}
                  onChange={(event) => select(catalog, event.target.value)}
                >
                  <option value="~new" disabled={!catalog.editable}>
                    {catalog.editable
                      ? "Create credential…"
                      : "No credentials configured"}
                  </option>
                  {catalog.credentials.map((entry) => (
                    <option key={entry.id} value={entry.id}>
                      {entry.profile.label || entry.id} ({entry.id})
                    </option>
                  ))}
                </Select>
              </label>
              <div className="row-actions">
                <Button
                  variant="outline"
                  disabled={busy || dirty || Boolean(review)}
                  onClick={() =>
                    perform(async () => {
                      await read();
                      setSavedRevision(null);
                      setStatus("");
                    })
                  }
                >
                  Read credentials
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
            </>
          )}
          {ambiguous ? (
            <Alert variant="destructive">
              Defined in multiple documents: {item.owners.join(", ")}.
              Consolidate the profile in YAML first.
            </Alert>
          ) : (
            <fieldset disabled={!catalog.editable} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label>
                  Credential ID
                  <Input
                    aria-label="Credential ID"
                    value={id}
                    disabled={busy || !creating}
                    onChange={(event) => {
                      setId(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                  />
                </label>
                <label>
                  Label
                  <Input
                    aria-label="Credential label"
                    value={profile.label || ""}
                    disabled={busy}
                    onChange={(event) =>
                      change({
                        ...profile,
                        label: event.target.value || undefined,
                      })
                    }
                  />
                </label>
                <label>
                  Type
                  <Select
                    aria-label="Credential type"
                    value={profile.type}
                    disabled={busy}
                    onChange={(event) =>
                      change({
                        ...fresh(event.target.value),
                        label: profile.label,
                      })
                    }
                  >
                    {allowedTypes.map((type) => (
                      <option key={type} value={type}>
                        {credentialTypes[type]}
                      </option>
                    ))}
                  </Select>
                </label>
                <label>
                  Configuration document
                  <Input
                    aria-label="Credential document"
                    value={path}
                    disabled={
                      busy || !catalog.directory || Boolean(item?.owners.length)
                    }
                    onChange={(event) => {
                      setPath(event.target.value);
                      setDirty(true);
                      setReview(null);
                    }}
                  />
                </label>
                {profile.type !== "token" && (
                  <label>
                    Username
                    <Input
                      aria-label="Credential username"
                      value={profile.username}
                      disabled={busy}
                      onChange={(event) =>
                        change({ ...profile, username: event.target.value })
                      }
                    />
                  </label>
                )}
                <label>
                  Host restriction (required for Git)
                  <Input
                    aria-label="Credential host"
                    value={profile.host || ""}
                    disabled={busy}
                    placeholder="git.example.com"
                    onChange={(event) =>
                      change({
                        ...profile,
                        host: event.target.value || undefined,
                      })
                    }
                  />
                </label>
              </div>
              <p className="text-sm text-muted-foreground">
                Entered values are stored in configuration, revision history and
                exports. Mounted-file references keep secret contents external.
                SSH requires trusted known-host entries; encrypted private keys
                are not supported.
              </p>
              {(profile.type === "token"
                ? ["token"]
                : profile.type === "basic"
                  ? ["password"]
                  : ["private_key", "known_hosts"]
              ).map((name) => (
                <SecretField
                  key={name}
                  name={name}
                  value={profile[name]}
                  disabled={busy}
                  change={(value) => change({ ...profile, [name]: value })}
                  error={setError}
                />
              ))}
              <p className="text-sm">
                Used by: {item?.references.join(", ") || "No connections yet"}
              </p>
              <div className="row-actions">
                <Button
                  disabled={busy || !dirty || !id || !catalog.editable}
                  onClick={() => preview()}
                >
                  Validate & review credential
                </Button>
                {!creating && (
                  <Button
                    variant="destructive"
                    disabled={
                      busy ||
                      dirty ||
                      Boolean(item?.references.length) ||
                      !catalog.editable
                    }
                    onClick={() => setConfirm(true)}
                  >
                    Remove credential
                  </Button>
                )}
              </div>
            </fieldset>
          )}
          {review && (
            <ConfigurationReview
              review={review.review}
              busy={busy || !catalog.editable}
              onCancel={() => setReview(null)}
              onSave={() =>
                perform(async () => {
                  const removed = review.remove;
                  const result = await api("v1/settings/changes/save", "POST", {
                    ...review.draft,
                    digest: review.review.digest,
                  });
                  setStatus(result.message);
                  setSavedRevision(result.local ? result.revision : null);
                  setReview(null);
                  setDirty(false);
                  if (onCreated) onCreated(id);
                  else await read(removed ? "~new" : id);
                })
              }
            />
          )}
          {!onCreated && (
            <a className="view-link" href="#/~integrations">
              Add an integration with these credentials
            </a>
          )}
        </Card>
      )}
      {confirm && (
        <ConfirmationDialog
          title="Remove credential?"
          onCancel={() => setConfirm(false)}
        >
          <p>Review removal of {id}. This does not delete mounted files.</p>
          <div className="row-actions mt-4">
            <Button
              data-dialog-cancel
              variant="outline"
              onClick={() => setConfirm(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirm(false);
                preview(true);
              }}
            >
              Review removal
            </Button>
          </div>
        </ConfirmationDialog>
      )}
    </>
  );
}
