import React from "react";

import Workflow from "../workflows/workflow";

import RelatedResources from "./related-resources";
import JsonInspector from "../../components/ui/json-inspector";
import ActionLabel from "../../components/ui/action-label";
import { ArrowLeft } from "lucide-react";
import { Alert, Button, Card } from "../../components/ui/primitives";
import { display, evaluate } from "../../lib/view-values.mjs";
import { useWorkspaceLink } from "../../app/workspace-navigation";

export default function ResourceWorkflow({
  target,
  feature,
  title,
  error,
  creating,
  actions,
  busy,
  result,
  activate,
  jsonOutput,
  setJsonOutput,
  run,
  EMPTY,
  api,
  collect,
  back,
}) {
  const link = useWorkspaceLink();
  return (
    <>
      <a className="view-link back-link" href={link(target.id, feature.id)}>
        <ArrowLeft className="size-4" aria-hidden="true" /> Back to{" "}
        {feature.title.toLowerCase()}
      </a>
      <div className="page-head">
        <h1>{title}</h1>
      </div>
      <Card className="detail-body">
        {error && (
          <Alert variant="destructive" role="alert">
            {error}
          </Alert>
        )}
        {!creating &&
          actions
            .filter((action) => action.detail && action.output === "json")
            .map((action) => (
              <Button
                key={action.operation}
                variant="outline"
                disabled={busy || !result}
                onClick={() => activate(action, result)}
              >
                <ActionLabel action={action} />
              </Button>
            ))}
        {jsonOutput !== null && (
          <JsonInspector
            value={jsonOutput}
            onClose={() => setJsonOutput(null)}
          />
        )}
        {!creating && result && feature.related && (
          <RelatedResources
            definition={feature.related}
            entry={result}
            {...{ run, evaluate, display, target }}
          />
        )}
        {(creating || result !== undefined) && (
          <Workflow
            definition={feature.workflow}
            feature={{
              ...feature,
              targetLabel: target.label,
              provider: target.provider,
            }}
            entry={result || EMPTY}
            creating={creating}
            run={run}
            evaluate={evaluate}
            display={display}
            api={api}
            reload={collect}
            back={back}
            open={(id) => {
              location.hash = link(target.id, feature.id, id);
            }}
          />
        )}
      </Card>
    </>
  );
}
