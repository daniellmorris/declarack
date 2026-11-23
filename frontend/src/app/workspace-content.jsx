import React from "react";
import UsersPage from "../features/auth/users-page";
import IntegrationSetup from "../features/settings/integration-setup";
import OperationRuns from "../features/operations/operation-runs";
import Environments from "../features/environments/target-cards";
import Checks from "../features/checks/checks-page";
import BatchPage from "../features/operations/batch-page";
import CustomPage from "../features/dashboards/custom-page";
import { Alert, Button } from "../components/ui/primitives";

import { display, evaluate } from "../lib/view-values.mjs";
import { useWorkspaceLink } from "./workspace-navigation";
import ResourcePage from "../features/resources/resource-page";
import CredentialsPage from "../features/settings/credentials-page";
import EnvironmentEditor from "../features/settings/environment-editor";
import SettingsPage from "../features/settings/settings-page";
import EnvironmentGroups from "../features/environments/environment-groups";

export default function WorkspaceContent({ view, api, revision, reload }) {
  const link = useWorkspaceLink();
  const {
    integrationsPage,
    customPageRoute,
    customPage,
    environment,
    batchPage,
    batch,
    runsPage,
    checksPage,
    targetsPage,
    environmentsPage,
    settingsPage,
    feature,
    featureId,
    selected,
    item,
    selectedValue,
    environments,
    targets,
    pages,
    settings,
    batches,
  } = view;
  if (integrationsPage) return <IntegrationSetup api={api} reload={reload} />;
  if (customPageRoute)
    return customPage ? (
      <CustomPage
        key={JSON.stringify([environment?.id, customPage.id])}
        definition={customPage}
        {...{ targets, api, evaluate, display, link, revision }}
      />
    ) : (
      <Alert variant="destructive">
        Custom page is unavailable in this scope.
      </Alert>
    );
  if (batchPage)
    return batch ? (
      <BatchPage
        key={JSON.stringify([environment?.id, batch.id, batch.targets])}
        definition={batch}
        {...{ targets, api, evaluate, display }}
      />
    ) : (
      <Alert>Batch page not found.</Alert>
    );
  if (runsPage)
    return (
      <OperationRuns
        key={featureId || "all"}
        {...{ api, revision }}
        runId={featureId}
      />
    );
  if (checksPage)
    return (
      <Checks
        key={featureId || "all"}
        {...{ api, revision }}
        checkId={featureId}
      />
    );
  if (targetsPage)
    return (
      <>
        {settings && (
          <div className="mb-4">
            <Button asChild>
              <a href="#/~integrations">Add integration</a>
            </Button>
          </div>
        )}
        <Environments
          {...{ targets, api, evaluate, link, display, revision }}
        />
      </>
    );
  if (environmentsPage)
    return (
      <EnvironmentGroups
        {...{
          environments,
          batches,
          environment,
          featureId,
          targets,
          pages,
          api,
          evaluate,
          link,
          display,
          revision,
        }}
      />
    );
  if (settingsPage && featureId === "~users") return <UsersPage api={api} />;
  if (settingsPage && featureId === "~credentials")
    return <CredentialsPage api={api} saved={reload} />;
  if (settingsPage && featureId === "~environments")
    return <EnvironmentEditor api={api} saved={reload} />;
  if (settingsPage)
    return (
      <SettingsPage
        key={featureId || "merged"}
        initialPath={featureId}
        api={api}
        saved={reload}
      />
    );
  if (feature)
    return (
      <ResourcePage
        key={JSON.stringify([selected.id, feature.id, item, selectedValue])}
        {...{ target: selected, feature, item, api, revision, selectedValue }}
      />
    );
  return <Alert>No features are enabled for this target.</Alert>;
}
