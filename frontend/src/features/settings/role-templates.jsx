import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Input,
  Select,
} from "../../components/ui/primitives";
import ConfigurationReview from "./configuration-review";

export default function RoleTemplates({ api, disabled, onSaved }) {
  const [catalog, setCatalog] = useState(null);
  const [templateId, setTemplateId] = useState("");
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [targets, setTargets] = useState([]);
  const [path, setPath] = useState("roles.yaml");
  const [proposal, setProposal] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const load = () => api("v1/settings/role-templates").then(setCatalog);
  useEffect(() => {
    load().catch((error) => setMessage(error.message));
  }, []);
  const template = catalog?.templates.find((item) => item.id === templateId);
  async function review() {
    setBusy(true);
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
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    setMessage("");
    try {
      await api("v1/settings/changes/save", "POST", {
        ...proposal.draft,
        digest: proposal.review.digest,
      });
      setProposal(null);
      setId("");
      setTargets([]);
      await load();
      await onSaved();
      setMessage(
        "Role saved. Activate configuration, then assign it in Settings → Users.",
      );
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="space-y-4 p-4" aria-label="Role templates">
      <h2>Role templates</h2>
      <p>
        Adapters provide starting points. Save creates an independent configured
        role; adapter updates never expand its grants. Nothing is assigned
        automatically.
      </p>
      {message && <Alert>{message}</Alert>}
      {!catalog && <p role="status">Loading role templates…</p>}
      {catalog && !catalog.editable && (
        <Alert>Configuration is read-only.</Alert>
      )}
      <fieldset
        className="space-y-4"
        disabled={disabled || busy || Boolean(proposal) || !catalog?.editable}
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
              <Input value={label} onChange={(e) => setLabel(e.target.value)} />
            </label>
            <fieldset>
              <legend>Target scope</legend>
              {template.targets.length === 0 && (
                <Alert>
                  No targets enable every operation in this template. Enable the
                  required features first.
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
          busy={busy || disabled}
          onSave={save}
          onCancel={() => setProposal(null)}
        />
      )}
    </Card>
  );
}
