import DashboardHeader from "./dashboard-header";
import DashboardSidebar from "./dashboard-sidebar";
import React, { useEffect, useState } from "react";
import { resolvePage } from "../lib/page-placement.mjs";

import { route } from "../lib/workspace-route.mjs";

import WorkspaceContent from "./workspace-content";

export default function DashboardShell({
  targets,
  pages = [],
  environments = [],
  batches = [],
  api,
  settings,
  reload,
  legacyWorkspace,
}) {
  const [[targetId, featureId, item, selectedValue], setRoute] =
    useState(route);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const update = () => {
      setRoute(route());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const selected =
    targets.find((target) => target.id === (targetId || legacyWorkspace)) ||
    targets[0];
  const environmentsPage =
    targetId === "environments" || (!targetId && !featureId);
  const environment =
    targetId === "environments"
      ? environments.find((entry) => entry.id === featureId)
      : undefined;
  const environmentPageRoute = targetId === "environments" && item === "pages";
  const globalPages = pages.filter((page) => page.top_level !== false);
  const environmentPages = environment
    ? pages.filter((page) => environment.pages.includes(page.id))
    : [];
  const targetsPage = targetId === "~targets";
  const integrationsPage = targetId === "~integrations" && settings;
  const checksPage = targetId === "~checks";
  const runsPage = targetId === "~runs";
  const batchPage = targetId === "~batches";
  const batch = batches.find((entry) => entry.id === featureId);
  const customPageRoute = targetId === "~pages" || environmentPageRoute;
  const customPage = customPageRoute
    ? resolvePage(
        pages,
        environments,
        environmentPageRoute ? selectedValue : featureId,
        environmentPageRoute ? featureId : undefined,
      )
    : null;
  const settingsPage = targetId === "settings" && settings;
  const globalPage =
    environmentsPage ||
    customPageRoute ||
    settingsPage ||
    targetsPage ||
    checksPage ||
    batchPage ||
    runsPage ||
    integrationsPage;
  const feature =
    selected.features.find((feature) => feature.id === featureId) ||
    selected.features[0];
  const navigation = new Map();
  for (const entry of globalPage ? [] : selected.features) {
    const group = entry.group || "Workspace";
    if (!navigation.has(group)) navigation.set(group, []);
    navigation.get(group).push(entry);
  }
  if (settings && globalPage) {
    if (!navigation.has("Workspace")) navigation.set("Workspace", []);
    navigation
      .get("Workspace")
      .push({ id: "settings", title: "Settings", settings: true });
  }
  return (
    <>
      <DashboardSidebar
        {...{
          navigation,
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
          globalPages,
          customPage,
          environmentPages,
          settingsPage,
          feature,
        }}
      />
      <div className="workspace">
        <DashboardHeader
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
          }}
        />
        <main>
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
              environmentPages,
              globalPages,
              legacyWorkspace,
            }}
            {...{ api, revision, reload }}
          />
        </main>
      </div>
    </>
  );
}
