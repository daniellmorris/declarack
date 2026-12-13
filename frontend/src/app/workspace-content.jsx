import React from "react";
import MCPPage, { AISetupGuide } from "../features/settings/mcp-page";
import RolesPage from "../features/settings/roles-page";
import UsersPage from "../features/auth/users-page";
import IntegrationSetup from "../features/settings/integration-setup";
import OperationRuns from "../features/operations/operation-runs";
import Environments from "../features/environments/target-cards";
import ConfiguredSetup from "../features/settings/configured-setup";
import Checks from "../features/checks/checks-page";
import BatchPage from "../features/operations/batch-page";
import CustomPage from "../features/dashboards/custom-page";
import { Alert, Button } from "../components/ui/primitives";

import { display, evaluate } from "../lib/view-values.mjs";
import { useWorkspaceLink } from "./workspace-navigation";
import NotificationsPage from "../features/settings/notifications-page";
import ConnectionSettings from "../features/settings/connection-settings";
import CredentialsPage from "../features/settings/credentials-page";
import EnvironmentEditor from "../features/settings/environment-editor";
import { SettingsOverview } from "../features/settings/settings-navigation";
import SettingsNavigation from "../features/settings/settings-navigation";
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
    settingsSections,
    capabilities,
    feature,
    featureId,
    targetPage,
    routeParts,
    selected,
    item,
    environments,
    targets,
    pages,
    settings,
    batches,
  } = view;
  const canManageConnections = Boolean(
    settings && (!capabilities || capabilities.administrator),
  );
  if (
    capabilities &&
    !capabilities.administrator &&
    (integrationsPage ||
      (checksPage && !capabilities["checks.read"]) ||
      runsPage ||
      batchPage)
  )
    return <Alert>Administrator access is required for this page.</Alert>;
  if (integrationsPage) return <IntegrationSetup api={api} reload={reload} />;
  if (customPageRoute)
    return customPage ? (
      <CustomPage
        key={JSON.stringify([environment?.id, customPage.id])}
        definition={customPage}
        routeBase={
          "#/environments/" +
          encodeURIComponent(environment?.id || "root") +
          "/pages/" +
          encodeURIComponent(customPage.id)
        }
        routeTail={routeParts.slice(routeParts[0] === "environments" ? 4 : 2)}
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
  if (checksPage && (featureId === "~new" || routeParts?.at(-1) === "~edit"))
    return capabilities && !capabilities.administrator ? (
      <Alert>Administrator access is required for check setup.</Alert>
    ) : (
      <ConfiguredSetup
        key={featureId}
        api={api}
        reload={reload}
        endpoint={
          "v1/settings/checks" +
          (featureId === "~new" ? "" : "?id=" + encodeURIComponent(featureId))
        }
        backHref="#/~checks"
      />
    );
  if (checksPage)
    return (
      <Checks
        key={featureId || "all"}
        {...{ api, revision }}
        checkId={featureId}
        readOnly={Boolean(capabilities && !capabilities.administrator)}
      />
    );
  if (
    (targetsPage || environmentsPage) &&
    targets.length === 0 &&
    settings &&
    (!capabilities || capabilities.administrator)
  )
    return <AISetupGuide />;
  if (targetsPage)
    return (
      <>
        {(!capabilities || capabilities.administrator) && settings && (
          <div className="mb-4">
            <Button asChild>
              <a href="#/~integrations">Connect a server or API</a>
            </Button>
          </div>
        )}
        <Environments
          {...{
            targets,
            api,
            evaluate,
            link,
            display,
            revision,
            canManageConnections,
          }}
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
          targetPage,
          routeParts,
          targets,
          canManageConnections,
          pages,
          api,
          evaluate,
          link,
          display,
          revision,
        }}
      />
    );
  if (settingsPage) {
    if (capabilities?.anonymous)
      return (
        <Alert>
          Sign in to open Settings. Use the Sign in button in the header.
        </Alert>
      );
    if (settings === false)
      return (
        <Alert>
          Your account does not have access to Settings.{" "}
          <a className="view-link" href="#/">
            Return to Home
          </a>
        </Alert>
      );
    const requestedSection = featureId?.startsWith("~")
      ? featureId.slice(1)
      : "configuration";
    const section =
      settingsSections &&
      ((!featureId && !settingsSections.includes("configuration")) ||
        (requestedSection === "overview" &&
          !settingsSections.includes("configuration")))
        ? settingsSections[0]
        : requestedSection;
    if (
      section !== "overview" &&
      settingsSections &&
      !settingsSections.includes(
        section === "connection" ? "configuration" : section,
      )
    )
      return <Alert>Permission denied for this settings section.</Alert>;
    return (
      <>
        <SettingsNavigation active={section} sections={settingsSections} />
        {section === "overview" ? (
          <SettingsOverview />
        ) : section === "mcp" ? (
          <MCPPage api={api} />
        ) : section === "users" ? (
          <UsersPage
            key={item || "list"}
            {...{ api, item, revision }}
            canManage={
              capabilities ? capabilities["system.users.manage"] : true
            }
          />
        ) : section === "roles" ? (
          <RolesPage api={api} revision={revision} onSaved={reload} />
        ) : section === "notifications" && item === "~new" ? (
          <ConfiguredSetup
            api={api}
            reload={reload}
            endpoint="v1/settings/notification-setup"
            backHref="#/settings/~notifications"
            backLabel="Back to notifications"
            introduction="Choose a service, enter its details, then review, save and activate. No additional Apprise server or account is required."
          />
        ) : section === "notifications" ? (
          <NotificationsPage api={api} saved={reload} revision={revision} />
        ) : section === "connection" && item ? (
          <ConnectionSettings
            key={item}
            api={api}
            target={item}
            reload={reload}
          />
        ) : section === "credentials" ? (
          <CredentialsPage api={api} saved={reload} />
        ) : section === "environments" ? (
          <EnvironmentEditor api={api} saved={reload} />
        ) : (
          <SettingsPage
            key={section === "history" ? "merged" : featureId || "merged"}
            initialPath={section === "history" ? undefined : featureId}
            historyOpen={section === "history"}
            api={api}
            saved={reload}
          />
        )}
      </>
    );
  }
  if (feature && targetPage)
    return (
      <CustomPage
        key={JSON.stringify([selected.id, targetPage.id])}
        definition={targetPage}
        routeBase={link(selected.id, targetPage.id)}
        routeTail={routeParts.slice(2)}
        {...{ targets, api, evaluate, display, link, revision }}
      />
    );
  return <Alert>No pages are enabled for this target.</Alert>;
}
