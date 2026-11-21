import React from "react";
import { pageLink } from "../lib/page-placement.mjs";
import {
  Activity,
  Box,
  LayoutDashboard,
  ListChecks,
  Server,
  TerminalSquare,
} from "lucide-react";
import { Select } from "../components/ui/primitives";
import { link } from "../lib/workspace-route.mjs";
import FeatureIcon from "../components/ui/feature-icon";

export default function DashboardSidebar({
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
}) {
  return (
    <aside className="sidebar">
      <a className="brand" href="#/environments">
        <span className="brand-mark">
          <Box className="size-4" aria-hidden="true" />
        </span>
        <span>
          Decla<span className="text-primary">rack</span>
        </span>
      </a>
      <div className="context">
        <Server className="size-4 shrink-0 text-primary" aria-hidden="true" />
        <div className="min-w-0">
          <strong>
            {environmentPageRoute
              ? environment?.label || "Environment"
              : globalPage
                ? "Workspace"
                : selected.label}
          </strong>
          <small>
            {globalPage
              ? environments.length +
                " environments · " +
                targets.length +
                " targets"
              : selected.provider.replaceAll("_", " ")}
          </small>
        </div>
      </div>
      {environments.length > 0 && (
        <label className="target-select">
          Environment{" "}
          <Select
            aria-label="Select environment"
            value={environmentsPage && environment ? environment.id : ""}
            onChange={(event) => {
              location.hash =
                "#/environments/" + encodeURIComponent(event.target.value);
            }}
          >
            <option value="" disabled>
              Select environment…
            </option>
            {environments.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.label}
              </option>
            ))}
          </Select>
        </label>
      )}
      <nav aria-label="Workspace">
        <a
          href="#/environments"
          aria-current={environmentsPage ? "page" : undefined}
        >
          <LayoutDashboard className="size-4" aria-hidden="true" />
          Environments
        </a>
        <a href="#/~targets" aria-current={targetsPage ? "page" : undefined}>
          <Server className="size-4" aria-hidden="true" />
          Targets
        </a>
        <a href="#/~checks" aria-current={checksPage ? "page" : undefined}>
          <Activity className="size-4" aria-hidden="true" />
          Checks
        </a>
        <a href="#/~runs" aria-current={runsPage ? "page" : undefined}>
          <ListChecks className="size-4" aria-hidden="true" />
          Operations
        </a>
        {batches.map((entry) => (
          <a
            key={entry.id}
            href={"#/~batches/" + encodeURIComponent(entry.id)}
            aria-current={batch?.id === entry.id ? "page" : undefined}
          >
            <TerminalSquare className="size-4" aria-hidden="true" />
            {entry.title}
          </a>
        ))}
        {globalPages.length > 0 && (
          <div className="nav-group">
            <div className="nav-label">Custom pages</div>
            {globalPages.map((page) => (
              <a
                key={page.id}
                href={pageLink(page.id)}
                aria-current={
                  !environmentPageRoute && customPage?.id === page.id
                    ? "page"
                    : undefined
                }
              >
                <LayoutDashboard className="size-4" aria-hidden="true" />
                {page.title}
              </a>
            ))}
          </div>
        )}
        {environmentPages.length > 0 && (
          <div className="nav-group">
            <div className="nav-label">{environment.label} pages</div>
            {environmentPages.map((page) => (
              <a
                key={page.id}
                href={pageLink(page.id, environment.id)}
                aria-current={
                  environmentPageRoute && customPage?.id === page.id
                    ? "page"
                    : undefined
                }
              >
                <LayoutDashboard className="size-4" aria-hidden="true" />
                {page.title}
              </a>
            ))}
          </div>
        )}
        {[...navigation].map(([group, entries]) => (
          <div className="nav-group" key={group}>
            <div className="nav-label">{group}</div>
            {entries.map((entry) => (
              <a
                key={entry.id}
                href={
                  entry.settings ? "#/settings" : link(selected.id, entry.id)
                }
                aria-current={
                  (
                    entry.settings
                      ? settingsPage
                      : !settingsPage && !globalPage && entry.id === feature?.id
                  )
                    ? "page"
                    : undefined
                }
              >
                <FeatureIcon
                  name={entry.icon || (entry.settings ? "settings" : undefined)}
                />
                {entry.title}
              </a>
            ))}
          </div>
        ))}
      </nav>
    </aside>
  );
}
