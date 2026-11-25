import { terminalScope } from "../../lib/resource-capabilities.mjs";
import React, { lazy, Suspense } from "react";

import FileBrowser from "./file-browser";

import { Alert } from "../../components/ui/primitives";

import { useWorkspaceLink } from "../../app/workspace-navigation";

const InteractiveTerminal = lazy(() => import("./terminal"));
export default function ResourceSession({
  fileMode,
  actions,
  item,
  run,
  feature,
  target,
  terminalMode,
  revision,
}) {
  const link = useWorkspaceLink();
  if (fileMode) {
    const action = actions.find((action) => action.file_browser);
    let scope;
    try {
      scope = JSON.parse(item.slice(7));
    } catch {
      return <Alert>Invalid file browser location.</Alert>;
    }
    if (
      !scope ||
      typeof scope !== "object" ||
      Object.values(scope).some((value) => typeof value !== "string")
    )
      return <Alert>Invalid file browser location.</Alert>;
    return action ? (
      <FileBrowser
        key={item}
        {...{ action, scope, run, revision }}
        backLabel={feature.title.toLowerCase()}
        back={() => {
          location.hash = link(target.id, feature.id);
        }}
      />
    ) : (
      <Alert>File browser unavailable.</Alert>
    );
  }
  if (terminalMode) {
    let action, scope;
    for (const candidate of actions.filter((candidate) => candidate.terminal)) {
      try {
        scope = terminalScope(candidate, item.slice(10));
        action = candidate;
        break;
      } catch {
        /* Try the next configured terminal identity. */
      }
    }
    if (!action)
      return <Alert>No terminal matches this resource identity.</Alert>;
    return action ? (
      <Suspense fallback={<Alert>Loading terminal…</Alert>}>
        <InteractiveTerminal
          action={action}
          scope={scope}
          run={run}
          backLabel={"Back to " + feature.title.toLowerCase()}
          back={() => {
            location.hash = link(target.id, feature.id);
          }}
        />
      </Suspense>
    ) : (
      <Alert>Terminal is unavailable for this target.</Alert>
    );
  }
  return null;
}
