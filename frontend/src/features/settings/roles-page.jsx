import { useDraftNavigation } from "../../app/draft-navigation";
import ActivationNotice from "./activation-notice";
import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
} from "../../components/ui/primitives";
import ConfigurationReview from "./configuration-review";

export default function RolesPage({ api, revision, onSaved }) {
  const [catalog, setCatalog] = useState(null);
  const [templateId, setTemplateId] = useState("");
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [targets, setTargets] = useState([]);
  const [path, setPath] = useState("roles.yaml");
  const [proposal, setProposal] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [savedRevision, setSavedRevision] = useState(null);
  const load = () => api("v1/settings/role-templates").then(setCatalog);
  useEffect(() => {
    setSavedRevision(null);
    setMessage("");
    setError("");
    load().catch((error) => setError(error.message));
  }, [revision]);
  const template = catalog?.templates.find((item) => item.id === templateId);
  useDraftNavigation(Boolean(id || targets.length || proposal));
  async function review() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      setProposal(
        await api("v1/settings/role-templates/review", "POST", {
          revision: catalog.revision,
          template: templateId,
          id,
          label,
          targets,
          path,
        }),
      );
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    setError("");
    try {
      const result = await api("v1/settings/changes/save", "POST", {
        ...proposal.draft,
        digest: proposal.review.digest,
      });
      setProposal(null);
      setId("");
      setTargets([]);
      await load();
      setSavedRevision(result.local ? result.revision : null);
      setMessage(
        result.local
          ? "Role saved and pending activation. Activate it before assigning it to a user."
          : result.message,
      );
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function activate(revision) {
    setBusy(true);
    setError("");
    try {
      const result = await api("v1/settings/reload", "POST", { revision });
      setSavedRevision(null);
      await load();
      setMessage("");
      await onSaved(result.message);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="space-y-6">
      <div className="page-head">
        <h1>Roles</h1>
        <Button asChild variant="outline">
          <a href="#/settings/~users">Assign roles to users</a>
        </Button>
      </div>
      <p>
        Roles define operation permissions. Users can combine multiple roles.
      </p>
      <Card className="space-y-4 p-4" aria-label="Anonymous dashboard access">
        <h2>Anonymous dashboard access</h2>
        {catalog ? (
          catalog.anonymous?.enabled ? (
            <p>
              Enabled in saved configuration for dashboards:{" "}
              {catalog.anonymous.pages.join(", ") || "None"}. Roles:{" "}
              {catalog.anonymous.roles.join(", ") || "None"}. Checks:{" "}
              {catalog.anonymous.checks?.join(", ") || "None"}.
            </p>
          ) : (
            <p>Disabled. Visitors must sign in.</p>
          )
        ) : (
          <p>Loading anonymous access settings…</p>
        )}
        <p>
          Configure auth.anonymous with explicit dashboard, role and check IDs
          in system configuration, then review, save and activate. Anonymous
          access permits only the selected dashboards’ read sources and
          configured inputs, and selected checks’ status and history.
        </p>
        <Button asChild variant="outline">
          <a href="#/settings">Configure public dashboards</a>
        </Button>
      </Card>
      <Card className="space-y-4 p-4" aria-label="Configured roles">
        <h2>Configured roles</h2>
        <p>
          Showing saved configuration. Activate changes before assigning new
          roles.
        </p>
        {error && (
          <Alert variant="destructive" role="alert">
            {error}
          </Alert>
        )}
        <ActivationNotice
          api={api}
          message={message}
          revision={
            savedRevision ||
            (catalog?.pending_activation ? catalog.revision : null)
          }
          disabled={busy || Boolean(id || targets.length || proposal)}
          onActivate={activate}
        />
        {savedRevision && catalog?.revision !== savedRevision && (
          <a className="view-link" href="#/settings">
            Review the latest saved revision
          </a>
        )}
        {catalog?.roles.map((role) => (
          <details
            key={role.id}
            className="rounded-lg border border-border p-3"
          >
            <summary className="cursor-pointer">
              {role.label}{" "}
              <span className="text-muted-foreground">
                ({role.id}){role.protected ? " · Protected" : ""}
              </span>
            </summary>
            {role.protected ? (
              <p>
                Full installation and target access. This role cannot be
                redefined.
              </p>
            ) : role.grants.length ? (
              role.grants.map((grant, index) => (
                <p key={index}>
                  {grant.targets?.join(", ") || "Installation"}:{" "}
                  {grant.operations.join(", ")}
                </p>
              ))
            ) : (
              <p>No permissions granted.</p>
            )}
          </details>
        ))}
        <Button asChild variant="outline">
          <a href="#/settings">Edit or activate configuration</a>
        </Button>
      </Card>
      <Card className="space-y-4 p-4" aria-label="Role templates">
        <h2>Role templates</h2>
        <p>
          Adapters provide starting points. Save creates an independent
          configured role; adapter updates never expand its grants. Nothing is
          assigned automatically.
        </p>
        {!catalog && <p role="status">Loading role templates…</p>}
        {catalog && !catalog.editable && (
          <Alert>Configuration is read-only.</Alert>
        )}
        <fieldset
          className="space-y-4"
          disabled={busy || Boolean(proposal) || !catalog?.editable}
        >
          <label className="block">
            Template
            <Select
              value={templateId}
              onChange={(event) => {
                const next = catalog.templates.find(
                  (item) => item.id === event.target.value,
                );
                setTemplateId(event.target.value);
                setLabel(next?.label || "");
                setTargets([]);
                setMessage("");
              }}
            >
              <option value="">Choose a template…</option>
              {catalog?.templates.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </Select>
          </label>
          {template && (
            <>
              <p>{template.description}</p>
              <p className="text-sm">
                Operations: {template.operations.join(", ")}
              </p>
              <label className="block">
                Role ID
                <Input value={id} onChange={(e) => setId(e.target.value)} />
              </label>
              <label className="block">
                Role label
                <Input
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                />
              </label>
              <fieldset>
                <legend>Target scope</legend>
                {template.targets.length === 0 && (
                  <Alert>
                    No targets enable every operation in this template. Enable
                    the required views first.
                  </Alert>
                )}
                {template.targets.map((target) => (
                  <label className="flex items-center gap-2" key={target.id}>
                    <input
                      type="checkbox"
                      checked={targets.includes(target.id)}
                      onChange={(e) =>
                        setTargets(
                          e.target.checked
                            ? [...targets, target.id]
                            : targets.filter((id) => id !== target.id),
                        )
                      }
                    />
                    {target.label} ({target.id})
                  </label>
                ))}
              </fieldset>
              {catalog.directory && (
                <label className="block">
                  Configuration document
                  <Input
                    value={path}
                    onChange={(e) => setPath(e.target.value)}
                    list="role-template-files"
                  />
                  <datalist id="role-template-files">
                    {catalog.files.map((file) => (
                      <option key={file} value={file} />
                    ))}
                  </datalist>
                </label>
              )}
              <Button
                disabled={!id || !label || !targets.length}
                onClick={review}
              >
                Review new role
              </Button>
            </>
          )}
        </fieldset>
        {proposal && (
          <ConfigurationReview
            review={proposal.review}
            busy={busy}
            onSave={save}
            onCancel={() => setProposal(null)}
          />
        )}
      </Card>
    </div>
  );
}
