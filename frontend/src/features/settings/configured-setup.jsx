import React, { useEffect, useState } from "react";
import ActivationPreview from "./activation-preview";
import Workflow from "../workflows/workflow";
import { Alert, Card } from "../../components/ui/primitives";
import { evaluate, display } from "../../lib/view-values.mjs";

// Settings workflows use the same renderer and JSONata contract as resource forms.
export default function ConfiguredSetup({
  api,
  endpoint,
  reload,
  backHref,
  backLabel = "Back to checks",
  introduction = "Choose a probe, configure its schedule and alerts, then review, save and activate.",
}) {
  const [page, setPage] = useState(null),
    [generation, setGeneration] = useState(0),
    [error, setError] = useState(""),
    [activationRevision, setActivationRevision] = useState(null);
  useEffect(() => {
    let active = true;
    setPage(null);
    setActivationRevision(null);
    api(endpoint)
      .then((value) => {
        if (active) setPage(value);
      })
      .catch((error) => {
        if (active) setError(error.message);
      });
    return () => {
      active = false;
    };
  }, [api, endpoint]);
  async function run(operation, inputs) {
    let result;
    if (operation === "save") {
      result = await api("v1/settings/changes/save", "POST", {
        ...inputs.draft,
        digest: inputs.digest,
      });
      if (result.managed) setActivationRevision(result.revision);
    } else if (operation === "activate") {
      result = await api("v1/settings/reload", "POST", inputs);
      setActivationRevision(null);
      setPage((current) => ({ ...current, pending_activation: false }));
      await reload();
    } else {
      const base = endpoint.split("?")[0];
      result = await api(base + "/" + operation, "POST", inputs);
    }
    if (result.form) {
      setPage(result);
      setGeneration((value) => value + 1);
    }
    return result;
  }
  const displayedRevision =
    activationRevision ||
    (page?.pending_activation ? page.entry?.revision : null);
  return (
    <>
      <a className="view-link" href={backHref}>
        {backLabel}
      </a>
      <div className="page-head">
        <h1>{page?.form.title || "Configuration setup"}</h1>
      </div>
      {!page?.needs_target && (
        <p className="mb-4 text-sm text-muted-foreground">
          {introduction}
          <a className="view-link ml-2" href="#/settings/~notifications">
            Manage notifications
          </a>
        </p>
      )}
      {page?.editable && page.needs_target && (
        <Alert>
          Connect a target before creating a check.{" "}
          <a className="view-link" href="#/~integrations">
            Connect a server or API
          </a>
        </Alert>
      )}
      {page?.description && <Alert>{page.description}</Alert>}
      {page?.documentation && (
        <a
          className="view-link mb-4 block"
          href={page.documentation}
          target="_blank"
          rel="noreferrer"
        >
          Service setup instructions
        </a>
      )}
      {error && <Alert variant="destructive">{error}</Alert>}
      {!page && !error && <p role="status">Loading configuration form…</p>}
      {page && !page.editable && (
        <Alert>
          Configuration is read only. Enable configuration editing to use this
          form.
        </Alert>
      )}
      {page?.editable && !page.needs_target && (
        <Card className="detail-body">
          {displayedRevision && (
            <ActivationPreview
              key={displayedRevision}
              revision={displayedRevision}
              api={api}
            />
          )}
          <Workflow
            key={generation}
            definition={page.form}
            entry={page.entry}
            creating={page.creating}
            feature={{
              provider: "configuration",
              targetLabel: page.entry.target || "Installation",
            }}
            {...{ run, api, evaluate, display, reload }}
            back={() => {
              window.location.hash = backHref.slice(1);
            }}
            open={(href) => {
              window.location.hash = href;
            }}
          />
        </Card>
      )}
    </>
  );
}
