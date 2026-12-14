import { PageLoadStatusProvider } from "./page-load-status";
import DashboardHeader from "./dashboard-header";
import DashboardSidebar from "./dashboard-sidebar";
import React, { useEffect, useRef, useState } from "react";
import { resolvePage } from "../lib/page-placement.mjs";

import { WorkspaceNavigation } from "./workspace-navigation";
import { Alert } from "../components/ui/primitives";
import { workspaceRoute } from "../lib/workspace-route.mjs";

import { DraftNavigation, confirmDiscard } from "./draft-navigation";
import WorkspaceContent from "./workspace-content";

export default function DashboardShell({
  targets,
  settingsSections,
  capabilities,
  pages = [],
  environments = [],
  batches = [],
  api,
  settings,
  reload,
  reloadNotice,
}) {
  const [currentRoute, setRoute] = useState(workspaceRoute);
  const drafts = useRef(new Set()).current;
  const {
    environmentId,
    parts: [routeTarget, routeFeature, item, selectedValue],
  } = currentRoute;
  const targetId = routeTarget || "environments";
  const featureId = routeTarget ? routeFeature : "root";
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let currentHash = window.location.hash;
    const update = () => {
      const next = window.location.hash;
      const returningFromHistory =
        currentHash === "#/settings/~history" && next === "#/settings";
      if (!returningFromHistory && !confirmDiscard(drafts)) {
        window.history.replaceState(
          window.history.state,
          "",
          currentHash || location.pathname + location.search,
        );
        return;
      }
      currentHash = next;
      setRoute(workspaceRoute());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, [drafts]);
  useEffect(() => {
    if (
      capabilities?.anonymous &&
      routeTarget !== "settings" &&
      (pages.length || capabilities["checks.read"]) &&
      !(capabilities["checks.read"] && routeTarget === "~checks") &&
      !(
        routeTarget === "environments" &&
        routeFeature === "root" &&
        item === "pages" &&
        pages.some((page) => page.id === selectedValue)
      )
    ) {
      location.hash = pages.length
        ? "#/environments/root/pages/" + encodeURIComponent(pages[0].id)
        : "#/~checks";
    }
  }, [
    capabilities?.anonymous,
    capabilities?.["checks.read"],
    pages,
    routeTarget,
    routeFeature,
    item,
    selectedValue,
  ]);
  const selected = targets.find((target) => target.id === targetId) ||
    targets[0] || { id: "", label: "Installation", views: [] };
  const environmentsPage = targetId === "environments" && !item;
  const environmentPageRoute = targetId === "environments" && item === "pages";
  const environmentBatchRoute =
    targetId === "environments" && item === "batches";
  const environment = environments.find(
    (entry) =>
      entry.id ===
      (environmentId ||
        (targetId === "environments" && featureId ? featureId : "root")),
  );
  const rootEnvironment = environments.find((entry) => entry.id === "root");
  const targetsPage = targetId === "~targets";
  const integrationsPage = targetId === "~integrations" && settings;
  const checksPage = targetId === "~checks";
  const runsPage = targetId === "~runs";
  const batchPage = targetId === "~batches" || environmentBatchRoute;
  const batchDefinition = batches.find(
    (entry) =>
      entry.id === (environmentBatchRoute ? selectedValue : featureId) &&
      environment?.batches.includes(entry.id),
  );
  const batch = batchDefinition
    ? {
        ...batchDefinition,
        targets: batchDefinition.targets.filter((id) =>
          environment.targets.includes(id),
        ),
      }
    : null;
  const customPageRoute = targetId === "~pages" || environmentPageRoute;
  const customPage = customPageRoute
    ? resolvePage(
        pages,
        environments,
        environmentPageRoute ? selectedValue : featureId,
        environmentPageRoute ? featureId : "root",
      )
    : null;
  const settingsPage = targetId === "settings";
  const configurationEditor =
    settingsPage &&
    (!featureId || !featureId.startsWith("~") || featureId === "~history");
  const loadKey = configurationEditor
    ? "configuration-editor"
    : JSON.stringify(currentRoute);
  const globalPage =
    environmentsPage ||
    customPageRoute ||
    settingsPage ||
    targetsPage ||
    checksPage ||
    batchPage ||
    runsPage ||
    integrationsPage;
  const targetPage = featureId
    ? selected.pages?.find((page) => page.id === featureId)
    : selected.pages?.[0];
  const feature = targetPage;
  const invalidScope =
    environmentId &&
    routeTarget !== "environments" &&
    (!environment || !environment.targets.includes(routeTarget));
  return (
    <DraftNavigation.Provider value={drafts}>
      <PageLoadStatusProvider key={loadKey}>
        <WorkspaceNavigation environment={environment} targets={targets}>
          <DashboardSidebar
            {...{
              rootEnvironment,
              settings,
              pages,
              environmentPageRoute,
              environment,
              globalPage,
              selected,
              environments,
              targets,
              environmentsPage,
              targetsPage,
              checksPage,
              runsPage,
              batches,
              batch,
              customPage,
              settingsPage,
              feature,
            }}
          />
          <div className="workspace">
            <DashboardHeader
              refreshable={
                settingsPage &&
                (["~users", "~roles"].includes(featureId) ||
                  (!featureId && settingsSections?.[0] === "users")) &&
                item !== "~new"
              }
              {...{
                environmentPageRoute,
                environment,
                globalPage,
                selected,
                integrationsPage,
                customPageRoute,
                customPage,
                environmentsPage,
                targetsPage,
                batchPage,
                batch,
                runsPage,
                checksPage,
                settingsPage,
                feature,
                setRevision,
                item,
              }}
            />
            <main>
              {reloadNotice && <Alert className="mb-4">{reloadNotice}</Alert>}
              {invalidScope ? (
                <Alert variant="destructive">
                  Target or environment is unavailable in this scope.
                </Alert>
              ) : (
                <WorkspaceContent
                  view={{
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
                    routeParts: currentRoute.parts,
                    selected,
                    item,
                    selectedValue,
                    environments,
                    targets,
                    pages,
                    settings,
                    batches,
                  }}
                  {...{ api, revision, reload }}
                />
              )}
            </main>
          </div>
        </WorkspaceNavigation>
      </PageLoadStatusProvider>
    </DraftNavigation.Provider>
  );
}
