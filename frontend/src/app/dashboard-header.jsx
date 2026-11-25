import { PageLoadStatus } from "./page-load-status";
import React from "react";
import { SessionControls } from "../features/auth/session-gate";

import { ChevronRight, RefreshCw } from "lucide-react";
import { Button } from "../components/ui/primitives";

export default function DashboardHeader({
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
  refreshable = false,
  feature,
  setRevision,
  item,
}) {
  return (
    <header className="topbar">
      <div id="breadcrumb">
        <span className="truncate">
          {environmentPageRoute
            ? environment?.label || "Environment"
            : globalPage
              ? environment?.label || "Home"
              : environment?.label || selected.label}
        </span>
        {!globalPage && environment && (
          <>
            <ChevronRight className="size-4 shrink-0" aria-hidden="true" />
            <span className="truncate">{selected.label}</span>
          </>
        )}
        <ChevronRight className="size-4 shrink-0" aria-hidden="true" />
        {integrationsPage ? (
          <strong>Add integration</strong>
        ) : customPageRoute ? (
          <strong>{customPage?.title || "Custom page"}</strong>
        ) : environmentsPage ? (
          <strong>{environment ? "Overview" : "Environments"}</strong>
        ) : targetsPage ? (
          <strong>Targets</strong>
        ) : batchPage ? (
          <strong>{batch?.title || "Batch"}</strong>
        ) : runsPage ? (
          <strong>Operations</strong>
        ) : checksPage ? (
          <strong>Checks</strong>
        ) : settingsPage ? (
          <strong>Settings</strong>
        ) : (
          feature && <strong>{feature.title}</strong>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <PageLoadStatus />
        {(refreshable ||
          (!settingsPage &&
            !batchPage &&
            item !== "~new" &&
            !item?.startsWith("~terminal:") &&
            (globalPage ||
              (feature &&
                (!feature.manual || item?.startsWith("~files:")))))) && (
          <Button
            variant="outline"
            onClick={() => setRevision((previous) => previous + 1)}
          >
            <RefreshCw aria-hidden="true" />
            Refresh
          </Button>
        )}
        <SessionControls />
      </div>
    </header>
  );
}
