import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
  Textarea,
} from "../../components/ui/primitives";

export default function NotificationTemplateEditor({
  catalog,
  api,
  blocked,
  onDirty,
  onReview,
  onDiscard,
}) {
  const [scope, setScope] = useState("~defaults"),
    [title, setTitle] = useState(""),
    [body, setBody] = useState("");
  const [base, setBase] = useState(""),
    [path, setPath] = useState("45-notifications.yaml"),
    [state, setState] = useState("failing");
  const [preview, setPreview] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [dirty, setDirty] = useState(false);
  const contract = catalog.template_contract;
  const defaults = scope === "~defaults";
  const selected = catalog.checks.find((check) => check.id === scope);
  function reset() {
    const values = defaults
      ? { ...contract.defaults, ...catalog.template_defaults }
      : selected?.notification_template || {};
    setTitle(values.title || "");
    setBody(values.body || "");
    setBase(catalog.template_defaults.base_url || "");
    setPath(
      catalog.template_owners[0] ||
        (catalog.directory ? "45-notifications.yaml" : catalog.files[0]),
    );
    setDirty(false);
    onDirty(false);
    setPreview(null);
    setError("");
  }
  useEffect(() => {
    reset();
  }, [catalog, scope]);
  if (!contract) return null;
  const template = defaults
    ? { title, body }
    : { ...(title ? { title } : {}), ...(body ? { body } : {}) };
  function change(action) {
    action();
    setDirty(true);
    onDirty(true);
    setPreview(null);
    setError("");
  }
  async function perform(action) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="my-4 space-y-4 p-4">
      <h2>Message templates</h2>
      <p>
        Set installation-wide title and body defaults, or override either field
        for a check. Blank check fields inherit the defaults. Template edits
        preserve health counters.
      </p>
      {catalog.demo && (
        <Alert>
          Demo preview only. Drafts stay in your browser; no messages are sent
          and notification configuration cannot be saved here.
        </Alert>
      )}
      <label className="grid gap-2">
        Edit template for
        <Select
          aria-label="Template scope"
          value={scope}
          disabled={blocked || busy || dirty}
          onChange={(event) => setScope(event.target.value)}
        >
          <option value="~defaults">Installation defaults</option>
          {catalog.checks.map((check) => (
            <option key={check.id} value={check.id}>
              {check.title}
            </option>
          ))}
        </Select>
      </label>
      {defaults && (
        <>
          <label className="grid gap-2">
            Declarack URL (optional)
            <Input
              aria-label="Declarack URL for notifications"
              value={base}
              disabled={blocked || busy}
              placeholder="https://declarack.example.com"
              onChange={(event) => change(() => setBase(event.target.value))}
            />
          </label>
          <p className="text-sm text-muted-foreground">
            Your existing Declarack address, used for{" "}
            <code>{"{check_url}"}</code>. Leave empty to omit the link; no extra
            server is needed.
          </p>
          <label className="grid gap-2">
            Configuration document
            <Input
              aria-label="Template configuration document"
              value={path}
              disabled={
                blocked ||
                busy ||
                !catalog.directory ||
                Boolean(catalog.template_owners.length)
              }
              onChange={(event) => change(() => setPath(event.target.value))}
            />
          </label>
        </>
      )}
      <label className="grid gap-2">
        Title template
        <Input
          aria-label="Notification title template"
          maxLength={contract.limits.title}
          value={title}
          disabled={blocked || busy}
          placeholder={defaults ? undefined : "Use installation default"}
          onChange={(event) => change(() => setTitle(event.target.value))}
        />
      </label>
      <label className="grid gap-2">
        Body template
        <Textarea
          aria-label="Notification body template"
          maxLength={contract.limits.body}
          rows={5}
          value={body}
          disabled={blocked || busy}
          placeholder={defaults ? undefined : "Use installation default"}
          onChange={(event) => change(() => setBody(event.target.value))}
        />
      </label>
      <details>
        <summary className="cursor-pointer font-medium">
          Available template variables
        </summary>
        <dl className="mt-3 space-y-2 text-sm">
          {Object.entries(contract.variables).map(([key, help]) => (
            <div key={key}>
              <dt>
                <code>{"{" + key + "}"}</code>
              </dt>
              <dd className="text-muted-foreground">{help}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-sm">
          Use double braces for literal braces. Plain text only; expressions and
          formatting directives are not supported. Raw probe errors and
          credentials are not available.
        </p>
      </details>
      <label className="grid gap-2">
        Preview event
        <Select
          aria-label="Template preview event"
          value={state}
          disabled={blocked || busy}
          onChange={(event) => {
            setState(event.target.value);
            setPreview(null);
          }}
        >
          <option value="failing">Failure</option>
          <option value="healthy">Recovery</option>
        </Select>
      </label>
      <div className="row-actions">
        <Button
          variant="outline"
          disabled={blocked || busy}
          onClick={() =>
            perform(async () =>
              setPreview(
                await api("v1/notifications/preview", "POST", {
                  check: defaults ? catalog.checks[0]?.id || null : scope,
                  state,
                  defaults: defaults
                    ? { ...template, base_url: base }
                    : catalog.template_defaults,
                  template: defaults ? {} : template,
                }),
              ),
            )
          }
        >
          Preview message (no send)
        </Button>
        <Button
          disabled={blocked || busy || !dirty || !catalog.editable}
          onClick={() =>
            perform(async () =>
              onReview(
                await api(
                  "v1/settings/notifications/templates/review",
                  "POST",
                  {
                    revision: catalog.revision,
                    check: defaults ? null : scope,
                    template,
                    base_url: base,
                    path,
                  },
                ),
              ),
            )
          }
        >
          Validate &amp; review template
        </Button>
        {dirty && (
          <Button
            variant="outline"
            disabled={blocked || busy}
            onClick={() => {
              reset();
              onDiscard();
            }}
          >
            Discard template draft
          </Button>
        )}
        {defaults && (
          <Button
            variant="outline"
            disabled={blocked || busy}
            onClick={() =>
              change(() => {
                setTitle(contract.defaults.title);
                setBody(contract.defaults.body);
              })
            }
          >
            Use built-in text
          </Button>
        )}
      </div>
      {error && (
        <Alert variant="destructive" role="alert">
          {error}
        </Alert>
      )}
      {preview && (
        <div className="space-y-2 rounded-md border border-border p-4">
          <h3 className="font-medium">Message preview</h3>
          <p className="text-sm text-muted-foreground">
            Sample values only. Nothing was sent. Rendered text is limited to{" "}
            {contract.limits.title} title characters and {contract.limits.body}{" "}
            body characters.
          </p>
          <pre
            aria-label="Rendered notification title"
            className="whitespace-pre-wrap break-all"
          >
            {preview.title}
          </pre>
          <pre
            aria-label="Rendered notification body"
            className="whitespace-pre-wrap break-all"
          >
            {preview.body}
          </pre>
        </div>
      )}
    </Card>
  );
}
